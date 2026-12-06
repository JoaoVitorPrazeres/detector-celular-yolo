import logging
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import cv2

from app.core.config import Settings
from app.core.logging import redact_sensitive_urls
from app.domain.entities import Detection, DetectionStatus
from app.domain.interfaces import (
    FrameAnnotator,
    FrameSource,
    ImageRepository,
    ObjectDetector,
)

from .frame_publisher import FramePublisher

_RECONNECT_INITIAL_DELAY_SECONDS = 1.0
_RECONNECT_MAX_DELAY_SECONDS = 30.0
_RECONNECT_STABLE_SECONDS = 30.0


def _next_reconnect_delay(delay: float) -> float:
    return min(delay * 2, _RECONNECT_MAX_DELAY_SECONDS)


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
        camera_id: str = "camera-1",
    ) -> None:
        self._settings = settings
        self._frame_source = frame_source
        self._detector = detector
        self._annotator = annotator
        self._image_repository = image_repository
        self._frame_publisher = frame_publisher
        self._logger = logger or logging.getLogger(__name__)
        self._encoder = encoder or cv2.imencode
        self._camera_id = camera_id

        self._state_lock = threading.Lock()
        self._frame_condition = threading.Condition()
        self._thread: threading.Thread | None = None
        self._capture_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._startup_event = threading.Event()
        self._running = False
        self._fps = 0.0
        self._last_detection_at: datetime | None = None
        self._last_error: str | None = None
        self._latest_frame: object | None = None
        self._frame_version = 0
        self._capture_finished = False

    def start(self) -> bool:
        """Start the worker once; return False if it was already running."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return False

            self._stop_event.clear()
            self._startup_event.clear()
            self._last_error = None
            self._running = False
            with self._frame_condition:
                self._latest_frame = None
                self._frame_version = 0
                self._capture_finished = False
            self._thread = threading.Thread(
                target=self._run,
                name=f"phone-detection-{self._camera_id}",
                daemon=True,
            )
            thread = self._thread
            thread.start()

        if getattr(self._frame_source, "is_live", False):
            return True

        if not self._startup_event.wait(timeout=10):
            with self._state_lock:
                startup_error = self._last_error
            self.stop()
            if startup_error and getattr(self._frame_source, "is_live", False):
                raise RuntimeError(f"Falha ao iniciar a detecção: {startup_error}")
            raise RuntimeError("Tempo esgotado ao iniciar a fonte de vídeo.")

        with self._state_lock:
            startup_error = self._last_error
            is_running = self._running
        if startup_error and not (
            getattr(self._frame_source, "is_live", False) and is_running
        ):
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
            with self._frame_condition:
                self._frame_condition.notify_all()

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
        startup_signaled = False
        error_message: str | None = None
        try:
            if getattr(self._frame_source, "is_live", False):
                startup_signaled = True
                self._startup_event.set()
                self._run_live_source()
            else:
                self._frame_source.open()
                with self._state_lock:
                    self._running = True
                self._startup_event.set()
                startup_signaled = True
                self._run_file_source()
        except Exception as error:
            self._stop_event.set()
            error_message = redact_sensitive_urls(str(error))
            self._logger.exception(
                "A thread de detecção falhou",
                extra={"camera_id": self._camera_id},
            )
            if not startup_signaled:
                self._startup_event.set()
        finally:
            with self._frame_condition:
                self._capture_finished = True
                self._frame_condition.notify_all()
            capture_thread = self._capture_thread
            if capture_thread is not None and capture_thread is not threading.current_thread():
                capture_thread.join(timeout=10)
            self._frame_source.release()
            with self._state_lock:
                if error_message is not None:
                    self._last_error = error_message
                self._running = False
            self._startup_event.set()

    def _run_live_source(self) -> None:
        self._capture_thread = threading.Thread(
            target=self._capture_live_frames,
            name=f"camera-capture-{self._camera_id}",
            daemon=True,
        )
        self._capture_thread.start()

        last_version = 0
        latest_detections: Sequence[Detection] = ()
        processed_frame_count = 0
        frame_count = 0
        last_fps_update = time.monotonic()
        last_saved_at = float("-inf")

        while not self._stop_event.is_set():
            with self._frame_condition:
                self._frame_condition.wait_for(
                    lambda: self._frame_version > last_version
                    or self._capture_finished
                    or self._stop_event.is_set(),
                    timeout=0.5,
                )
                if self._stop_event.is_set():
                    break
                if self._frame_version <= last_version:
                    if self._capture_finished:
                        break
                    continue
                last_version = self._frame_version
                frame = self._latest_frame

            if frame is None:
                continue
            processed_frame_count += 1
            should_detect = (
                processed_frame_count % self._settings.process_every_n_frames == 0
            )
            latest_detections, last_saved_at = self._process_frame(
                frame,
                latest_detections,
                should_detect,
                last_saved_at,
            )
            frame_count += 1
            last_fps_update = self._update_fps(frame_count, last_fps_update)
            if last_fps_update == 0:
                frame_count = 0
                last_fps_update = time.monotonic()

    def _capture_live_frames(self) -> None:
        retry_delay = _RECONNECT_INITIAL_DELAY_SECONDS
        try:
            while not self._stop_event.is_set():
                try:
                    self._frame_source.open()
                except Exception as error:
                    self._set_reconnecting(error, retry_delay)
                    self._frame_source.release()
                    if self._stop_event.wait(retry_delay):
                        break
                    retry_delay = _next_reconnect_delay(retry_delay)
                    continue

                with self._state_lock:
                    self._last_error = None
                    self._running = True
                self._startup_event.set()
                connected_at = time.monotonic()
                while not self._stop_event.is_set():
                    try:
                        success, frame = self._frame_source.read()
                    except Exception as error:
                        self._set_reconnecting(error, retry_delay)
                        break
                    if not success:
                        self._set_reconnecting(None, retry_delay)
                        break
                    with self._frame_condition:
                        self._frame_version += 1
                        self._latest_frame = frame
                        self._frame_condition.notify()

                if self._stop_event.is_set():
                    break
                self._frame_source.release()
                if time.monotonic() - connected_at >= _RECONNECT_STABLE_SECONDS:
                    retry_delay = _RECONNECT_INITIAL_DELAY_SECONDS
                if self._stop_event.wait(retry_delay):
                    break
                retry_delay = _next_reconnect_delay(retry_delay)
        finally:
            self._frame_source.release()
            with self._frame_condition:
                self._capture_finished = True
                self._frame_condition.notify_all()

    def _set_reconnecting(
        self,
        error: Exception | None,
        retry_delay: float,
    ) -> None:
        with self._state_lock:
            self._last_error = "Conexão perdida; tentando reconectar."
        self._logger.warning(
            "Conexão da câmera indisponível; tentando reconectar.",
            extra={
                "camera_id": self._camera_id,
                "error_type": type(error).__name__ if error else "FrameReadFailed",
                "retry_seconds": retry_delay,
            },
        )

    def _run_file_source(self) -> None:
        frame_count = 0
        last_fps_update = time.monotonic()
        last_saved_at = float("-inf")
        latest_detections: Sequence[Detection] = ()

        while not self._stop_event.is_set():
            success, frame = self._frame_source.read()
            if not success:
                break

            frame_count += 1
            should_detect = (
                frame_count % self._settings.process_every_n_frames == 0
            )
            latest_detections, last_saved_at = self._process_frame(
                frame,
                latest_detections,
                should_detect,
                last_saved_at,
            )

            now = time.monotonic()
            elapsed = now - last_fps_update
            if elapsed >= 1.0:
                with self._state_lock:
                    self._fps = frame_count / elapsed
                frame_count = 0
                last_fps_update = now
            elif not should_detect:
                time.sleep(0.001)

    def _process_frame(
        self,
        frame: object,
        latest_detections: Sequence[Detection],
        should_detect: bool,
        last_saved_at: float,
    ) -> tuple[Sequence[Detection], float]:
        if should_detect:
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

        image_data = encoded.tobytes()
        self._frame_publisher.publish(image_data)
        now = time.monotonic()
        if (
            should_detect
            and latest_detections
            and now - last_saved_at >= self._settings.capture_cooldown_seconds
        ):
            captured_at = datetime.now(UTC)
            filename = (
                f"celular_detectado_{self._camera_id}_"
                f"{captured_at.strftime('%Y-%m-%d_%H-%M-%S_')}"
                f"{captured_at.microsecond:06d}.jpg"
            )
            saved_image = self._image_repository.save(
                filename,
                image_data,
                captured_at,
                camera_id=self._camera_id,
            )
            self._logger.info(
                "Imagem de detecção salva",
                extra={
                    "camera_id": self._camera_id,
                    "image_path": saved_image.relative_path,
                },
            )
            last_saved_at = now
        return latest_detections, last_saved_at

    def _update_fps(self, frame_count: int, last_fps_update: float) -> float:
        now = time.monotonic()
        elapsed = now - last_fps_update
        if elapsed >= 1.0:
            with self._state_lock:
                self._fps = frame_count / elapsed
            return 0
        return last_fps_update
