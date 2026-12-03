from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Detection:
    """A detected object's class, confidence, and bounding box."""

    class_id: int
    class_name: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float


@dataclass(frozen=True)
class StoredImage:
    """Metadata for an image stored by the application."""

    name: str
    captured_at: datetime
    size_bytes: int
    relative_path: str
    camera_id: str | None = None


@dataclass(frozen=True)
class DetectionStatus:
    """Observable state of the detection service."""

    running: bool
    fps: float
    last_detection_at: datetime | None
    error: str | None = None
