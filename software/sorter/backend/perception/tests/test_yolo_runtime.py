"""Selecting a CPU detector must not change the RKNN worker interface."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from perception.runtime import YoloRuntime


@pytest.mark.parametrize(
    "filename, runtime, mask, display",
    [
        ("best.onnx", "onnx", None, "CPU"),
        ("best.rknn", "rknn", "NPU_CORE_1", "NPU_CORE_1"),
    ],
)
def test_processor_selection_and_scores(monkeypatch, filename, runtime, mask, display):
    create = Mock()
    create.return_value.infer.return_value = [
        SimpleNamespace(bbox=(1, 2, 5, 6), score=0.73)
    ]
    monkeypatch.setattr("vision.ml.factory.create_processor", create)
    model = YoloRuntime(
        model_path=Path(filename), imgsz=320, core_mask_name="NPU_CORE_1",
        conf_threshold=0.10, iou_threshold=0.45,
    )
    create.assert_called_once_with(
        model_path=Path(filename), model_family="yolo", runtime=runtime,
        imgsz=320, conf_threshold=0.10, iou_threshold=0.45, rknn_core_mask_name=mask,
    )
    assert model.core_mask_name == display
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    assert model.inferWithScores(frame, conf_threshold=0.5) == [((1, 2, 5, 6), 0.73)]
    create.return_value.infer.assert_called_once_with(frame, conf_threshold=0.5)
