from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from app.domain.entities import Detection
from app.infrastructure.frame_annotator import OpenCVFrameAnnotator
from app.infrastructure.yolo_detector import YoloDetector


def _box(class_id: int, confidence: float, coordinates: list[float]) -> object:
    return SimpleNamespace(
        cls=np.array([class_id]),
        conf=np.array([confidence]),
        xyxy=np.array([coordinates]),
    )


def test_yolo_detector_filters_phone_class_and_maps_results() -> None:
    phone_box = _box(67, 0.91, [10, 20, 110, 220])
    other_box = _box(0, 0.88, [1, 2, 3, 4])
    model = Mock()
    model.names = {0: "person", 67: "cell phone"}
    model.return_value = [SimpleNamespace(boxes=[phone_box, other_box])]
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    detector = YoloDetector(Path("model.pt"), 0.4, model=model)

    detections = detector.detect(frame)

    assert detections == [Detection(67, "cell phone", 0.91, 10, 20, 110, 220)]
    model.assert_called_once_with(frame, conf=0.4, verbose=False)


def test_yolo_detector_accepts_list_class_names() -> None:
    model = Mock()
    model.names = ["person", "mobile phone"]
    model.return_value = [SimpleNamespace(boxes=[_box(1, 0.75, [0, 1, 2, 3])])]
    detector = YoloDetector(Path("model.pt"), 0.25, model=model)

    detections = detector.detect(object())

    assert len(detections) == 1
    assert detections[0].class_name == "mobile phone"


def test_yolo_detector_uses_coco_phone_class_when_names_do_not_match() -> None:
    model = Mock()
    model.names = {0: "person", 67: "other"}
    model.return_value = [SimpleNamespace(boxes=[_box(67, 0.7, [1, 2, 3, 4])])]
    detector = YoloDetector(Path("model.pt"), 0.25, model=model)

    assert len(detector.detect(object())) == 1


def test_opencv_annotator_returns_annotated_copy() -> None:
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    detections = [Detection(67, "cell phone", 0.9, 10, 20, 60, 70)]
    annotator = OpenCVFrameAnnotator()

    annotated = annotator.annotate(frame, detections)

    assert annotated is not frame
    assert np.array_equal(frame, np.zeros((80, 120, 3), dtype=np.uint8))
    assert np.any(annotated != frame)


def test_opencv_annotator_handles_empty_detections() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)

    annotated = OpenCVFrameAnnotator().annotate(frame, [])

    assert annotated is not frame
    assert np.array_equal(annotated, frame)


@pytest.mark.parametrize("names", [{0: "person"}, ["person"]])
def test_yolo_detector_falls_back_to_coco_phone_id(names: object) -> None:
    model = Mock()
    model.names = names
    model.return_value = [SimpleNamespace(boxes=[])]
    detector = YoloDetector(Path("model.pt"), 0.25, model=model)

    assert detector.detect(object()) == []
