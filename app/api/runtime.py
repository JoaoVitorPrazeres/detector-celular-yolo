import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from logging import Logger

from app.core.config import CameraConfig, Settings
from app.core.logging import configure_logging
from app.domain.interfaces import ImageRepository
from app.infrastructure.camera_config_repository import CameraConfigRepository
from app.infrastructure.frame_annotator import OpenCVFrameAnnotator
from app.infrastructure.frame_source import create_frame_source
from app.infrastructure.image_repository import FileSystemImageRepository
from app.infrastructure.yolo_detector import YoloDetector
from app.services.camera_manager import (
    CameraManager,
    DuplicateCameraError,
    ManagedCamera,
)
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


CameraFactory = Callable[[CameraConfig], ManagedCamera]


@dataclass(frozen=True)
class ApiRuntime:
    service: DetectionService
    image_repository: ImageRepository
    frame_publisher: FramePublisher
    camera_manager: CameraManager | None = None
    camera_factory: CameraFactory | None = None
    camera_config_repository: CameraConfigRepository | None = None
    _camera_add_lock: threading.Lock = field(
        default_factory=threading.Lock,
        init=False,
        repr=False,
    )

    def add_camera(self, config: CameraConfig) -> ManagedCamera:
        """Create, persist, and register one stopped camera atomically."""
        if self.camera_manager is None or self.camera_factory is None:
            raise RuntimeError("O cadastro dinâmico de câmeras não está disponível.")

        with self._camera_add_lock:
            if self.camera_manager.get_camera(config.id) is not None:
                raise DuplicateCameraError(
                    "Uma câmera com esse id já está cadastrada."
                )

            camera = self.camera_factory(config)
            repository = self.camera_config_repository
            if repository is not None:
                try:
                    repository.add(config)
                except ValueError as error:
                    raise DuplicateCameraError(
                        "Uma câmera com esse id já está cadastrada."
                    ) from error

            try:
                self.camera_manager.add_camera(camera)
            except DuplicateCameraError:
                if repository is not None:
                    try:
                        repository.remove(config.id)
                    except (OSError, RuntimeError) as rollback_error:
                        raise RuntimeError(
                            "Não foi possível reverter a configuração da câmera."
                        ) from rollback_error
                raise
            return camera


def build_runtime(settings: Settings, logger: Logger | None = None) -> ApiRuntime:
    """Compose the production adapters and application service."""
    app_logger = logger or configure_logging(settings.log_level)
    repository = FileSystemImageRepository(settings.image_directory)

    camera_config_repository = CameraConfigRepository(settings.camera_config_path)
    camera_configs = [
        *settings.configured_cameras,
        *camera_config_repository.load(),
    ]

    def create_camera(camera_config: CameraConfig) -> ManagedCamera:
        publisher = FramePublisher()
        service = DetectionService(
            settings=settings,
            frame_source=create_frame_source(camera_config.source),
            detector=YoloDetector(settings.model_path, settings.confidence),
            annotator=OpenCVFrameAnnotator(),
            image_repository=repository,
            frame_publisher=publisher,
            logger=app_logger,
            camera_id=camera_config.id,
        )
        return ManagedCamera(camera_config, service, publisher)

    cameras = [create_camera(config) for config in camera_configs]
    manager = CameraManager(cameras, logger=app_logger)
    primary = manager.list_cameras()[0]
    return ApiRuntime(
        primary.service,
        repository,
        primary.frame_publisher,
        manager,
        create_camera,
        camera_config_repository,
    )
