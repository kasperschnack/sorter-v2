"""Minimal inference-runtime abstraction for the perception package.

Wraps the existing RKNN runtime in ``vision/ml/rknn.py`` so the
``InferenceWorker`` holds a direct, immutable runtime reference assigned
at construction time. No role-string dispatch, no shared dict, no first-
call build race.

Concrete runtimes:
- ``RknnYoloRuntime`` — production path on RK3588. Wraps
  ``vision.ml.rknn.RknnYoloProcessor`` with a fixed core mask passed in
  at construction. Each ``InferenceWorker`` owns one and only one of
  these.
- ``Mog2Runtime`` — CPU foreground detection for machines without a Rockchip
  NPU. Uses an empty-scene background, with no neural model or network calls.
- ``StubRuntime`` — test path on the Mac. Returns whatever bboxes the
  test handed in. Used by ``test_no_camera_crossover.py`` and any other
  unit test that wants to exercise the worker without hardware.

The ``InferenceRuntime`` protocol is what the ``InferenceWorker`` reads
through. Keeping it narrow (one method: ``infer(bgr) -> list[Bbox]``)
means the worker has no opinion on which runtime it holds, and there is
no API surface that takes a runtime by string name.
"""

from __future__ import annotations

from typing import Iterable, Optional, Protocol, Sequence, Tuple

import numpy as np


Bbox = Tuple[int, int, int, int]


ScoredBbox = Tuple[Bbox, float]


class InferenceRuntime(Protocol):
    def infer(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[Bbox]:
        ...

    def inferWithScores(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[ScoredBbox]:
        """Same detections as ``infer`` but each paired with its confidence
        score, for the tracker (ByteTrack uses scores for its two-stage
        association). ``infer`` stays bbox-only so existing callers are
        unaffected."""
        ...


class RknnYoloRuntime:
    """Thin adapter over ``vision.ml.rknn.RknnYoloProcessor``.

    The RKNN core mask is fixed at construction; this object will only
    ever run on that NPU core. There is no setter, no shared registry,
    no role lookup.
    """

    __slots__ = (
        "_processor", "_core_mask_name", "_model_path", "_imgsz",
        "_conf_threshold", "_iou_threshold",
    )

    def __init__(
        self,
        *,
        model_path,
        imgsz: int,
        core_mask_name: str,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
    ) -> None:
        # Imported lazily so the perception package is importable on a
        # Mac dev box where rknnlite is unavailable. Only the production
        # entry point (PerceptionService.build on the Pi) reaches this.
        from vision.ml.rknn import RknnYoloProcessor

        self._core_mask_name = core_mask_name
        # Stashed for introspection (the perception-debug overlay stamps these).
        self._model_path = model_path
        self._imgsz = int(imgsz)
        self._conf_threshold = float(conf_threshold)
        self._iou_threshold = float(iou_threshold)
        self._processor = RknnYoloProcessor(
            model_path=model_path,
            imgsz=imgsz,
            conf_threshold=conf_threshold,
            iou_threshold=iou_threshold,
            core_mask_name=core_mask_name,
        )

    @property
    def core_mask_name(self) -> str:
        return self._core_mask_name

    @property
    def model_path(self):
        return self._model_path

    @property
    def imgsz(self) -> int:
        return self._imgsz

    @property
    def conf_threshold(self) -> float:
        return self._conf_threshold

    @property
    def iou_threshold(self) -> float:
        return self._iou_threshold

    def infer(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[Bbox]:
        if conf_threshold is None:
            detections = self._processor.infer(bgr)
        else:
            detections = self._processor.infer(bgr, conf_threshold=conf_threshold)
        # ``Detection`` from vision.ml.base carries .bbox as a 4-tuple of ints.
        out: list[Bbox] = []
        for d in detections:
            b = d.bbox
            out.append((int(b[0]), int(b[1]), int(b[2]), int(b[3])))
        return out

    def inferWithScores(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[ScoredBbox]:
        if conf_threshold is None:
            detections = self._processor.infer(bgr)
        else:
            detections = self._processor.infer(bgr, conf_threshold=conf_threshold)
        # ``Detection`` carries .bbox (4-tuple) and .score (float).
        out: list[ScoredBbox] = []
        for d in detections:
            b = d.bbox
            out.append(
                ((int(b[0]), int(b[1]), int(b[2]), int(b[3])), float(d.score))
            )
        return out


class Mog2Runtime:
    """CPU foreground detection using the existing MOG2 channel detector.

    Learn the empty scene during bootstrap, then keep that background fixed so
    a stationary piece remains visible. Zone membership is applied by the
    inference worker, keeping saved-zone edits independent of the background.
    """

    def __init__(self) -> None:
        self._detector = None
        self._shape = None

    def infer(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[Bbox]:
        from vision.mog2_channel_detector import Mog2ChannelDetector

        h, w = bgr.shape[:2]
        if self._detector is None or self._shape != (h, w):
            key = "second_channel"
            polygon = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.int32)
            self._detector = Mog2ChannelDetector(
                channel_polygons={key: polygon},
                channel_masks={key: np.full((h, w), 255, dtype=np.uint8)},
                channel_angles={},
                channel_inner_polygons=None,
                channel_zone_sections=None,
                is_channel_rotating=lambda _key: False,
            )
            self._shape = (h, w)
        return [tuple(int(v) for v in d.bbox) for d in self._detector.detect(bgr)]

    def inferWithScores(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[ScoredBbox]:
        # MOG2 produces foreground regions, not model confidence probabilities.
        return [(bbox, 1.0) for bbox in self.infer(bgr)]


class StubRuntime:
    """Test runtime: returns a fixed list of bboxes for any input.

    Used by perception's own unit tests so they don't need RKNN. Not part
    of any production code path.
    """

    __slots__ = ("_bboxes", "calls")

    def __init__(self, bboxes: Iterable[Bbox] = ()) -> None:
        self._bboxes: tuple[Bbox, ...] = tuple(bboxes)
        self.calls: int = 0

    def set_bboxes(self, bboxes: Iterable[Bbox]) -> None:
        self._bboxes = tuple(bboxes)

    def infer(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[Bbox]:
        self.calls += 1
        return self._bboxes

    def inferWithScores(
        self, bgr: np.ndarray, *, conf_threshold: Optional[float] = None
    ) -> Sequence[ScoredBbox]:
        self.calls += 1
        return [(b, 1.0) for b in self._bboxes]
