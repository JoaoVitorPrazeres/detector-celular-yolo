from datetime import datetime

from pydantic import BaseModel


class ImageItem(BaseModel):
    name: str
    path: str
    captured_at: datetime
    size_bytes: int
    camera_id: str | None = None


class ImagePage(BaseModel):
    items: list[ImageItem]
    offset: int
    limit: int


class DetectionStatusResponse(BaseModel):
    running: bool
    fps: float
    last_detection_at: datetime | None
    error: str | None


class CameraStatusResponse(DetectionStatusResponse):
    id: str
    name: str


class DetectionActionResponse(BaseModel):
    running: bool
    changed: bool


class ErrorResponse(BaseModel):
    detail: str
