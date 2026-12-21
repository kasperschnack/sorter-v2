from types import SimpleNamespace

import numpy as np
import pytest

from perception.runtime import Mog2Runtime
from perception.arcs import attributeBboxes
from perception.channel import buildChannelDef
from perception.service import _DiskInputs, _gather_channel
from vision.mog2_channel_detector import BOOTSTRAP_FRAMES


@pytest.mark.parametrize("width", [320, 1280])
def test_cpu_detector_learns_empty_scene_and_keeps_stationary_piece(width):
    runtime = Mog2Runtime()
    empty = np.full((width * 9 // 16, width, 3), 220, dtype=np.uint8)
    for _ in range(BOOTSTRAP_FRAMES):
        assert runtime.infer(empty) == []
    assert runtime.infer(empty) == []

    piece = empty.copy()
    x, y = width // 3, empty.shape[0] // 3
    size = width // 8
    piece[y:y + size, x:x + size] = (20, 40, 180)
    for _ in range(40):
        detections = runtime.inferWithScores(piece)
        assert len(detections) == 1
        (x1, y1, x2, y2), score = detections[0]
        assert x1 <= x + size / 2 <= x2
        assert y1 <= y + size / 2 <= y2
        assert score == 1.0
    assert runtime.infer(empty) == []


def test_mog2_channels_do_not_require_model_files_or_npu():
    frame = SimpleNamespace(raw=np.zeros((100, 100, 3), dtype=np.uint8))
    capture = SimpleNamespace(latest_frame=frame)

    def no_model_lookup(_algorithm):
        pytest.fail("CPU foreground detection must not look up a neural model")

    ctx = SimpleNamespace(
        camera_service=SimpleNamespace(get_capture_thread_for_role=lambda _role: capture),
        model_path_lookup=no_model_lookup,
        resolved_conf={},
    )
    disk = _DiskInputs(
        saved_polygons={"second_channel": np.array([[10, 10], [90, 10], [90, 90]])},
        channel_angles={}, arc_params={}, algo_by_channel={2: "mog2"}, secondary_zones={},
    )
    gathered = _gather_channel(ctx, 2, disk)
    assert gathered is not None
    assert gathered.core_name == "CPU"
    assert gathered.model_path is None


def test_cpu_detection_marks_a_piece_in_the_saved_intake_zone():
    runtime = Mog2Runtime()
    empty = np.full((320, 320, 3), 220, dtype=np.uint8)
    for _ in range(BOOTSTRAP_FRAMES):
        runtime.infer(empty)
    piece = empty.copy()
    piece[140:180, 240:280] = (20, 40, 180)
    channel = buildChannelDef(
        channel_id=2,
        polygon=np.array([[0, 0], [319, 0], [319, 319], [0, 319]]),
        frame_shape=(320, 320), section_zero_angle=0,
        arc_center=(160, 160), drop_arc=(330, 30), exit_arc=(150, 210),
        precise_arc=None,
    )
    boxes = runtime.infer(piece)
    assert len(boxes) == 1
    in_drop, in_exit, *_ = attributeBboxes(boxes, channel)
    assert in_drop
    assert not in_exit
