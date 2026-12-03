from dataclasses import dataclass
from logging import Logger

from app.core.config import Settings
from app.core.logging import configure_logging
from app.domain.interfaces import ImageRepository
from app.infrastructure.frame_annotator import OpenCVFrameAnnotator
from app.infrastructure.frame_source import create_frame_source
from app.infrastructure.image_repository import FileSystemImageRepository
from app.infrastructure.yolo_detector import YoloDetector
from app.services.camera_manager import CameraManager, ManagedCamera
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


@dataclass(frozen=True)
class ApiRuntime:
    service: DetectionService
    image_repository: ImageRepository
    frame_publisher: FramePublisher
    camera_manager: CameraManager | None = None


def build_runtime(settings: Settings, logger: Logger | None = None) -> ApiRuntime:
    """Compose the production adapters and application service."""
    app_logger = logger or configure_logging(settings.log_level)
    repository = FileSystemImageRepository(settings.image_directory)
    cameras = []
    for camera_config in settings.configured_cameras:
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
        cameras.append(ManagedCamera(camera_config, service, publisher))

    manager = CameraManager(cameras, logger=app_logger)
    primary = manager.list_cameras()[0]
    return ApiRuntime(primary.service, repository, primary.frame_publisher, manager)
