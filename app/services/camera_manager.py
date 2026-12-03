import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.config import CameraConfig
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


@dataclass(frozen=True)
class ManagedCamera:
    """A camera's independent detection service and video publisher."""

    config: CameraConfig
    service: DetectionService
    frame_publisher: FramePublisher


class DuplicateCameraError(ValueError):
    """Raised when a camera id is already registered."""


class CameraManager:
    """Own and coordinate the independently running camera services."""

    def __init__(
        self,
        cameras: Sequence[ManagedCamera],
        logger: logging.Logger | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger(__name__)
        self._cameras: dict[str, ManagedCamera] = {}
        self._lock = threading.RLock()
        for camera in cameras:
            camera_id = camera.config.id
            if camera_id in self._cameras:
                raise DuplicateCameraError(
                    "Os ids das câmeras precisam ser únicos."
                )
            self._cameras[camera_id] = camera

    def list_cameras(self) -> tuple[ManagedCamera, ...]:
        """Return cameras in their configured order."""
        with self._lock:
            return tuple(self._cameras.values())

    def get_camera(self, camera_id: str) -> ManagedCamera | None:
        """Return a managed camera by id, if it exists."""
        with self._lock:
            return self._cameras.get(camera_id)

    def add_camera(self, camera: ManagedCamera) -> None:
        """Register a camera without starting its detection service."""
        with self._lock:
            if camera.config.id in self._cameras:
                raise DuplicateCameraError(
                    "Uma câmera com esse id já está cadastrada."
                )
            self._cameras[camera.config.id] = camera

    def remove_camera(self, camera_id: str) -> ManagedCamera | None:
        """Remove a camera that has not been started."""
        with self._lock:
            camera = self._cameras.get(camera_id)
            if camera is None:
                return None
            if camera.service.status().running:
                raise RuntimeError("Não é possível remover uma câmera ativa.")
            return self._cameras.pop(camera_id)

    def stop_all(self) -> None:
        """Stop every service, reporting failures after attempting all stops."""
        errors: list[Exception] = []
        for camera in self.list_cameras():
            try:
                camera.service.stop()
            except Exception as error:
                errors.append(error)
                self._logger.exception(
                    "Não foi possível parar a câmera.",
                    extra={"camera_id": camera.config.id},
                )
        if errors:
            raise RuntimeError(
                f"Não foi possível parar {len(errors)} serviço(s) de câmera."
            ) from errors[0]
