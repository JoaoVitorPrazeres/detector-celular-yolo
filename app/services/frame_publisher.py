from threading import Condition


class FramePublisher:
    """Thread-safe latest-frame publisher for concurrent stream clients."""

    def __init__(self) -> None:
        self._condition = Condition()
        self._version = 0
        self._frame: bytes | None = None

    def publish(self, frame: bytes) -> int:
        """Publish the latest encoded frame and return its sequence number."""
        with self._condition:
            self._version += 1
            self._frame = frame
            self._condition.notify_all()
            return self._version

    def latest(self) -> tuple[int, bytes] | None:
        """Return the latest published frame, if available."""
        with self._condition:
            if self._frame is None:
                return None
            return self._version, self._frame

    def wait_for_frame(
        self, after_version: int = 0, timeout: float | None = None
    ) -> tuple[int, bytes] | None:
        """Wait for a newer frame, returning None when the wait times out."""
        with self._condition:
            available = self._condition.wait_for(
                lambda: self._frame is not None and self._version > after_version,
                timeout=timeout,
            )
            if not available or self._frame is None:
                return None
            return self._version, self._frame
