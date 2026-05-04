import numpy as np

from tennisbotcv_minimal.detectors import DetectorSpec, build_detector
from tennisbotcv_minimal.types import FrameSample


def _sample(frame_id: int, pixels: np.ndarray) -> FrameSample:
    return FrameSample(
        frame_id=frame_id,
        timestamp=frame_id * 0.04,
        ball_x=None,
        ball_y=None,
        pixels=pixels,
    )


def _detector(**kwargs):
    params = {
        "kind": "motion_hsv",
        "confidence_threshold": 0.2,
        "hue_min": 22,
        "hue_max": 55,
        "saturation_min": 30,
        "value_min": 100,
        "motion_threshold": 12,
        "motion_blur_kernel": 1,
        "min_area_px": 2,
        "max_area_px": 300,
        "min_box_size_px": 2,
        "max_box_size_px": 40,
        "max_aspect_ratio": 3.0,
        "roi_padding_px": 4,
        "temporal_max_distance_px": 80.0,
        "temporal_score_weight": 0.35,
    }
    params.update(kwargs)
    return build_detector(DetectorSpec(**params))


def test_motion_hsv_first_frame_returns_no_detection():
    detector = _detector()
    frame = np.zeros((64, 64, 3), dtype=np.uint8)

    assert detector.detect_all(_sample(0, frame)) == []


def test_motion_hsv_detects_small_moving_bright_blob():
    detector = _detector()
    first = np.zeros((64, 64, 3), dtype=np.uint8)
    second = first.copy()
    second[20:26, 30:36] = (0, 255, 255)

    detector.detect_all(_sample(0, first))
    detections = detector.detect_all(_sample(1, second))

    assert len(detections) == 1
    detection = detections[0]
    assert detection.source == "motion_hsv"
    assert 30 <= detection.x <= 36
    assert 20 <= detection.y <= 26


def test_motion_hsv_rejects_large_motion_block():
    detector = _detector(max_area_px=50, max_box_size_px=20)
    first = np.zeros((80, 80, 3), dtype=np.uint8)
    second = first.copy()
    second[10:60, 10:60] = (0, 255, 255)

    detector.detect_all(_sample(0, first))

    assert detector.detect_all(_sample(1, second)) == []


def test_motion_hsv_static_roi_excludes_outside_candidates():
    detector = _detector(
        roi_x_min=0,
        roi_y_min=0,
        roi_x_max=32,
        roi_y_max=64,
    )
    first = np.zeros((64, 64, 3), dtype=np.uint8)
    second = first.copy()
    second[20:26, 45:51] = (0, 255, 255)

    detector.detect_all(_sample(0, first))

    assert detector.detect_all(_sample(1, second)) == []


def test_motion_hsv_temporal_score_prefers_near_previous_detection():
    detector = _detector(
        confidence_threshold=0.05,
        temporal_max_distance_px=30.0,
        temporal_score_weight=0.7,
    )
    first = np.zeros((96, 96, 3), dtype=np.uint8)
    second = first.copy()
    second[20:26, 20:26] = (0, 255, 255)
    third = np.zeros((96, 96, 3), dtype=np.uint8)
    third[24:30, 26:32] = (0, 255, 255)
    third[70:76, 70:76] = (0, 255, 255)

    detector.detect_all(_sample(0, first))
    detector.detect_all(_sample(1, second))
    detections = detector.detect_all(_sample(2, third))

    assert len(detections) == 2
    assert detections[0].x < 40
    assert detections[0].y < 40
