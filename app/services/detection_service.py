import logging
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import cv2

from app.core.config import Settings
from app.domain.entities import Detection, DetectionStatus
from app.domain.interfaces import (
    FrameAnnotator,
    FrameSource,
    ImageRepository,
    ObjectDetector,
)

from .frame_publisher import FramePublisher


class DetectionService:
    """Coordinate video capture, detection, streaming, and image storage."""

    def __init__(
        self,
        settings: Settings,
        frame_source: FrameSource,
        detector: ObjectDetector,
        annotator: FrameAnnotator,
        image_repository: ImageRepository,
        frame_publisher: FramePublisher,
        logger: logging.Logger | None = None,
        encoder: Callable[[object, list[int]], tuple[bool, object]] | None = None,
    ) -> None:
        self._settings = settings
        self._frame_source = frame_source
        self._detector = detector
        self._annotator = annotator
        self._image_repository = image_repository
        self._frame_publisher = frame_publisher
        self._logger = logger or logging.getLogger(__name__)
        self._encoder = encoder or cv2.imencode

        self._state_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._startup_event = threading.Event()
        self._running = False
        self._fps = 0.0
        self._last_detection_at: datetime | None = None
        self._last_error: str | None = None

    def start(self) -> bool:
        """Start the worker once; return False if it was already running."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return False

            self._stop_event.clear()
            self._startup_event.clear()
            self._last_error = None
            self._running = False
            self._thread = threading.Thread(
                target=self._run,
                name="phone-detection",
                daemon=True,
            )
            thread = self._thread
            thread.start()

        if not self._startup_event.wait(timeout=10):
            self.stop()
            raise RuntimeError("Tempo esgotado ao iniciar a fonte de vídeo.")

        with self._state_lock:
            startup_error = self._last_error
        if startup_error:
            raise RuntimeError(f"Falha ao iniciar a detecção: {startup_error}")
        return True

    def stop(self) -> bool:
        """Stop the worker and wait for its source to be released."""
        with self._state_lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                self._running = False
                return False
            self._stop_event.set()

        if thread is not threading.current_thread():
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError("A thread de detecção não encerrou no prazo.")
        return True

    def status(self) -> DetectionStatus:
        """Return a consistent snapshot of service state."""
        with self._state_lock:
            return DetectionStatus(
                running=self._running,
                fps=self._fps,
                last_detection_at=self._last_detection_at,
                error=self._last_error,
            )

    def _run(self) -> None:
        frame_count = 0
        last_fps_update = time.monotonic()
        last_saved_at = float("-inf")
        latest_detections: Sequence[Detection] = ()
        startup_signaled = False

        try:
            self._frame_source.open()
            with self._state_lock:
                self._running = True
            self._startup_event.set()
            startup_signaled = True

            while not self._stop_event.is_set():
                success, frame = self._frame_source.read()
                if not success:
                    break

                frame_count += 1
                should_process = (
                    frame_count % self._settings.process_every_n_frames == 0
                )
                if should_process:
                    latest_detections = self._detector.detect(frame)
                    if latest_detections:
                        with self._state_lock:
                            self._last_detection_at = datetime.now(UTC)

                annotated = self._annotator.annotate(frame, latest_detections)
                ok, encoded = self._encoder(
                    ".jpg",
                    annotated,
                    [cv2.IMWRITE_JPEG_QUALITY, self._settings.jpeg_quality],
                )
                if not ok:
                    raise RuntimeError("Não foi possível codificar o frame JPEG.")

                self._frame_publisher.publish(encoded.tobytes())
                now = time.monotonic()
                if (
                    latest_detections
                    and now - last_saved_at >= self._settings.capture_cooldown_seconds
                ):
                    captured_at = datetime.now(UTC)
                    filename = (
                        f"celular_detectado_{captured_at.strftime('%Y-%m-%d_%H-%M-%S_')}"
                        f"{captured_at.microsecond:06d}.jpg"
                    )
                    saved_image = self._image_repository.save(
                        filename, encoded.tobytes(), captured_at
                    )
                    last_saved_at = now
                    self._logger.info(
                        "Imagem de detecção salva",
                        extra={"image_path": saved_image.relative_path},
                    )

                elapsed = now - last_fps_update
                if elapsed >= 1.0:
                    with self._state_lock:
                        self._fps = frame_count / elapsed
                    frame_count = 0
                    last_fps_update = now

                if not should_process:
                    time.sleep(0.001)
        except Exception as error:
            with self._state_lock:
                self._last_error = str(error)
                self._running = False
            self._logger.exception("A thread de detecção falhou")
            if not startup_signaled:
                self._startup_event.set()
        finally:
            self._frame_source.release()
            with self._state_lock:
                self._running = False
            self._startup_event.set()
