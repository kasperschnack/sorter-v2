import json
from types import SimpleNamespace

from server.routers import detection


def test_debug_scores_keep_member_confidences_separate_from_merged_box(monkeypatch):
    a = (10, 10, 15, 20)
    b = (16, 10, 21, 20)
    merged = (10, 10, 21, 20)
    info = {
        "frame": SimpleNamespace(timestamp=12.5),
        "algorithm_id": "test-detector",
        "conf_threshold": 0.1,
        "score_by_bbox": {b: 0.7, a: 0.9},
        "pre_merge_bboxes": [a, b],
        "on_channel_bboxes": [merged],
    }
    monkeypatch.setattr(detection, "_perception_debug_info", lambda channel_id: info)

    record = json.loads(json.dumps(detection.perception_debug_scores(4)))
    assert record["frame_ts"] == 12.5
    assert record["detections"] == [
        {"bbox": list(a), "score": 0.9},
        {"bbox": list(b), "score": 0.7},
    ]
    assert record["on_channel_bboxes"] == [list(merged)]
