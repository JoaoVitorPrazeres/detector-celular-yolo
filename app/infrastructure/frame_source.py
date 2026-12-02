from pathlib import Path
from urllib.parse import urlparse

import cv2

from app.domain.interfaces import FrameSource


class OpenCVFrameSource:
    """OpenCV-backed frame source shared by webcams, files, and RTSP."""

    def __init__(self, source: int | str) -> None:
        self._source = source
        self._capture: cv2.VideoCapture | None = None

    def open(self) -> None:
        if self.is_open():
            return

        capture = cv2.VideoCapture(self._source)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                f"Não foi possível abrir a fonte de vídeo: {self._source}"
            )
        self._capture = capture

    def read(self) -> tuple[bool, object]:
        if not self.is_open():
            return False, None
        return self._capture.read()

    def is_open(self) -> bool:
        return self._capture is not None and self._capture.isOpened()

    def release(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None


class WebcamFrameSource(OpenCVFrameSource):
    """Capture frames from a local camera index."""

    def __init__(self, camera_index: int) -> None:
        super().__init__(camera_index)


class VideoFileFrameSource(OpenCVFrameSource):
    """Capture frames from a local video file."""

    def __init__(self, video_path: str | Path) -> None:
        super().__init__(str(video_path))


class RTSPFrameSource(OpenCVFrameSource):
    """Capture frames from an RTSP URL."""

    def __init__(self, rtsp_url: str) -> None:
        super().__init__(rtsp_url)


def create_frame_source(source: str) -> FrameSource:
    """Select a video source adapter based on the configured value."""
    normalized_source = source.strip()
    if not normalized_source:
        raise ValueError("A fonte de vídeo não pode estar vazia.")

    if normalized_source.isdecimal():
        return WebcamFrameSource(int(normalized_source))

    if urlparse(normalized_source).scheme.lower() == "rtsp":
        return RTSPFrameSource(normalized_source)

    return VideoFileFrameSource(normalized_source)
