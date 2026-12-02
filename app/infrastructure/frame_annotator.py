from collections.abc import Sequence

import cv2

from app.domain.entities import Detection


class OpenCVFrameAnnotator:
    """Draw phone bounding boxes and confidence labels on a frame."""

    def annotate(self, frame: object, detections: Sequence[Detection]) -> object:
        """Return a copied frame with detection overlays."""
        annotated = frame.copy()
        for detection in detections:
            start = (int(detection.x1), int(detection.y1))
            end = (int(detection.x2), int(detection.y2))
            color = (0, 255, 0)
            label = f"Celular: {detection.confidence * 100:.2f}%"
            cv2.rectangle(annotated, start, end, color, 2)
            cv2.putText(
                annotated,
                label,
                (start[0], max(20, start[1] - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
            )
        return annotated
