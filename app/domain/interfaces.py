from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .entities import Detection, StoredImage


class FrameSource(Protocol):
    """Source of frames, such as a webcam, video file, or RTSP stream."""

    is_live: bool

    def open(self) -> None:
        """Open the configured frame source."""

    def read(self) -> tuple[bool, object]:
        """Return whether a frame was read and the frame value."""

    def is_open(self) -> bool:
        """Return whether the source is available for reading."""

    def release(self) -> None:
        """Release resources held by the source."""


class ObjectDetector(Protocol):
    """Strategy for finding objects in a frame."""

    def detect(self, frame: object) -> Sequence[Detection]:
        """Return detections found in a frame."""


class FrameAnnotator(Protocol):
    """Draw detections onto a frame."""

    def annotate(self, frame: object, detections: Sequence[Detection]) -> object:
        """Return a frame annotated with the supplied detections."""


class ImageRepository(Protocol):
    """Persist and retrieve detection images."""

    def save(
        self,
        name: str,
        image_data: bytes,
        captured_at: datetime,
        camera_id: str | None = None,
    ) -> StoredImage:
        """Store image bytes and return their metadata."""

    def list_images(
        self,
        offset: int,
        limit: int,
        start: datetime | None = None,
        end: datetime | None = None,
        camera_id: str | None = None,
    ) -> Sequence[StoredImage]:
        """Return image metadata, newest first, for a page."""

    def read(self, relative_path: str) -> bytes | None:
        """Return image bytes, or None when the image does not exist."""

    @property
    def directory(self) -> Path:
        """Return the configured storage directory."""

    def set_directory(self, directory: Path) -> None:
        """Replace the storage directory."""
