from pathlib import Path
from typing import Any

from app.domain.entities import Detection

_PHONE_CLASS_NAMES = {"cell phone", "cellphone", "mobile phone"}


class YoloDetector:
    """Run the Ultralytics YOLO model and return phone detections."""

    def __init__(
        self,
        model_path: Path,
        confidence: float,
        model: Any | None = None,
    ) -> None:
        if model is None:
            from ultralytics import YOLO

            model = YOLO(str(model_path))
        self._model = model
        self._confidence = confidence
        self._phone_class_ids = self._find_phone_class_ids(self._model.names)

    def detect(self, frame: object) -> list[Detection]:
        """Return phone detections for one frame."""
        results = self._model(
            frame,
            conf=self._confidence,
            verbose=False,
        )
        detections: list[Detection] = []

        for result in results:
            for box in result.boxes:
                class_id = int(box.cls[0].item())
                if class_id not in self._phone_class_ids:
                    continue

                confidence = float(box.conf[0].item())
                coordinates = box.xyxy[0]
                if hasattr(coordinates, "cpu"):
                    coordinates = coordinates.cpu()
                if hasattr(coordinates, "tolist"):
                    coordinates = coordinates.tolist()
                x1, y1, x2, y2 = (float(value) for value in coordinates)

                detections.append(
                    Detection(
                        class_id=class_id,
                        class_name=self._class_name(class_id),
                        confidence=confidence,
                        x1=x1,
                        y1=y1,
                        x2=x2,
                        y2=y2,
                    )
                )

        return detections

    def _find_phone_class_ids(self, names: Any) -> set[int]:
        if isinstance(names, dict):
            items = names.items()
        else:
            items = enumerate(names)

        matching_ids = {
            int(class_id)
            for class_id, name in items
            if str(name).strip().lower() in _PHONE_CLASS_NAMES
        }
        return matching_ids or {67}

    def _class_name(self, class_id: int) -> str:
        names = self._model.names
        if isinstance(names, dict):
            return str(names.get(class_id, "cell phone"))
        if 0 <= class_id < len(names):
            return str(names[class_id])
        return "cell phone"
