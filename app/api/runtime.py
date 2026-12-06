import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from logging import Logger
from pathlib import Path

from app.core.config import CameraConfig, Settings
from app.core.logging import configure_logging
from app.domain.interfaces import ImageRepository
from app.infrastructure.camera_config_repository import CameraConfigRepository
from app.infrastructure.frame_annotator import OpenCVFrameAnnotator
from app.infrastructure.frame_source import create_frame_source
from app.infrastructure.image_directory_repository import ImageDirectoryRepository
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


class CameraNotEditableError(PermissionError):
    """Raised when an environment-defined camera is managed through the UI."""


class CameraActiveError(RuntimeError):
    """Raised when editing or removing a camera that is still running."""


@dataclass(frozen=True)
class ApiRuntime:
    service: DetectionService
    image_repository: ImageRepository
    frame_publisher: FramePublisher
    camera_manager: CameraManager | None = None
    camera_factory: CameraFactory | None = None
    camera_config_repository: CameraConfigRepository | None = None
    image_directory_repository: ImageDirectoryRepository | None = None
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
            return self._add_camera_locked(config)

    def add_camera_with_generated_id(self, name: str, source: str) -> ManagedCamera:
        """Create a camera with the next available camera-N identifier."""
        if self.camera_manager is None or self.camera_factory is None:
            raise RuntimeError("O cadastro dinâmico de câmeras não está disponível.")

        with self._camera_add_lock:
            config = CameraConfig(
                id=self._next_camera_id(),
                name=name,
                source=source,
            )
            return self._add_camera_locked(config)

    def _add_camera_locked(self, config: CameraConfig) -> ManagedCamera:
        if self.camera_manager is None or self.camera_factory is None:
            raise RuntimeError("O cadastro dinâmico de câmeras não está disponível.")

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

    def _next_camera_id(self) -> str:
        """Allocate a numeric suffix after all environment and saved camera ids."""
        if self.camera_manager is None:
            raise RuntimeError("O gerenciamento de câmeras não está disponível.")

        used_ids = {
            camera.config.id for camera in self.camera_manager.list_cameras()
        }
        if self.camera_config_repository is not None:
            used_ids.update(
                camera.id for camera in self.camera_config_repository.load()
            )
        suffixes = (
            int(match.group(1))
            for camera_id in used_ids
            if (match := re.fullmatch(r"camera-(\d+)", camera_id))
        )
        return f"camera-{max(suffixes, default=0) + 1}"

    def update_camera(self, config: CameraConfig) -> ManagedCamera:
        """Update a dashboard camera's source without exposing it through the API."""
        if (
            self.camera_manager is None
            or self.camera_factory is None
            or self.camera_config_repository is None
        ):
            raise RuntimeError("A edição de câmeras não está disponível.")

        with self._camera_add_lock:
            existing = self.camera_manager.get_camera(config.id)
            if existing is None:
                raise KeyError(config.id)
            if not any(
                saved.id == config.id
                for saved in self.camera_config_repository.load()
            ):
                raise CameraNotEditableError(
                    "Somente câmeras cadastradas pela interface podem ser editadas."
                )
            if existing.service.status().running:
                raise CameraActiveError("Pare a câmera antes de editar sua conexão.")

            replacement = self.camera_factory(config)
            self.camera_config_repository.update(config)
            try:
                self.camera_manager.replace_camera(config.id, replacement)
            except (KeyError, RuntimeError, ValueError) as error:
                try:
                    self.camera_config_repository.update(existing.config)
                except (OSError, RuntimeError, ValueError) as rollback_error:
                    raise RuntimeError(
                        "Não foi possível reverter a configuração da câmera."
                    ) from rollback_error
                raise error
            return replacement

    def remove_camera(self, camera_id: str) -> ManagedCamera:
        """Remove a stopped dashboard camera from runtime and persistent config."""
        if self.camera_manager is None or self.camera_config_repository is None:
            raise RuntimeError("A remoção de câmeras não está disponível.")

        with self._camera_add_lock:
            existing = self.camera_manager.get_camera(camera_id)
            if existing is None:
                raise KeyError(camera_id)
            if not any(
                saved.id == camera_id
                for saved in self.camera_config_repository.load()
            ):
                raise CameraNotEditableError(
                    "Somente câmeras cadastradas pela interface podem ser removidas."
                )
            if existing.service.status().running:
                raise CameraActiveError("Pare a câmera antes de removê-la.")

            removed = self.camera_manager.remove_camera(camera_id)
            if removed is None:
                raise KeyError(camera_id)
            try:
                self.camera_config_repository.remove(camera_id)
            except (OSError, RuntimeError, ValueError) as error:
                try:
                    self.camera_manager.add_camera(removed)
                except DuplicateCameraError as rollback_error:
                    raise RuntimeError(
                        "Não foi possível reverter a remoção da câmera."
                    ) from rollback_error
                raise RuntimeError(
                    "Não foi possível remover a configuração da câmera."
                ) from error
            return removed

    def start_camera(self, camera_id: str) -> bool:
        """Start a camera under the same lock used by camera management."""
        with self._camera_add_lock:
            if self.camera_manager is None:
                raise RuntimeError("O gerenciamento de câmeras não está disponível.")
            return self.camera_manager.start_camera(camera_id)

    def stop_camera(self, camera_id: str) -> bool:
        """Stop a camera under the same lock used by camera management."""
        with self._camera_add_lock:
            if self.camera_manager is None:
                raise RuntimeError("O gerenciamento de câmeras não está disponível.")
            return self.camera_manager.stop_camera(camera_id)

    def image_directory(self) -> Path:
        return getattr(self.image_repository, "directory", Path())

    def set_image_directory(self, directory: Path) -> Path:
        with self._camera_add_lock:
            if self.camera_manager is not None:
                active = [
                    camera for camera in self.camera_manager.list_cameras()
                    if camera.service.status().running
                ]
                if active:
                    raise CameraActiveError(
                        "Pare todas as câmeras antes de alterar a pasta de imagens."
                    )
            resolved = directory.expanduser().resolve()
            try:
                resolved.mkdir(parents=True, exist_ok=True)
                if not resolved.is_dir():
                    raise ValueError("A pasta de imagens deve ser um diretório válido.")
                setter = getattr(self.image_repository, "set_directory", None)
                if setter is None:
                    raise RuntimeError("Este repositório não permite alterar a pasta.")
                setter(resolved)
                if self.image_directory_repository is not None:
                    self.image_directory_repository.save(resolved)
            except (OSError, PermissionError) as error:
                raise RuntimeError(
                    "Não foi possível acessar a pasta de imagens."
                ) from error
            return resolved

    def is_dashboard_camera(self, camera_id: str) -> bool:
        """Whether the camera is owned by the private dashboard configuration."""
        repository = self.camera_config_repository
        return repository is not None and any(
            saved.id == camera_id for saved in repository.load()
        )


def build_runtime(settings: Settings, logger: Logger | None = None) -> ApiRuntime:
    """Compose the production adapters and application service."""
    app_logger = logger or configure_logging(settings.log_level)
    image_directory_repository = ImageDirectoryRepository(settings.image_directory_config_path)
    persisted_directory = image_directory_repository.load()
    repository = FileSystemImageRepository(persisted_directory or settings.image_directory)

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
        image_directory_repository,
    )
