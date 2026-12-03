import json
import os
import tempfile
import threading
from pathlib import Path

from pydantic import ValidationError

from app.core.config import CameraConfig


class CameraConfigRepository:
    """Persist cameras added through the dashboard in a private JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path.expanduser()
        self._lock = threading.RLock()

    def load(self) -> tuple[CameraConfig, ...]:
        """Load persisted cameras, or return an empty collection if absent."""
        with self._lock:
            if self._path.is_symlink():
                raise RuntimeError(
                    "O arquivo local de configuração de câmeras não pode "
                    "ser um link simbólico."
                )
            if not self._path.exists():
                return ()
            self._path.chmod(0o600)
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(data, list):
                    raise ValueError
                cameras = tuple(CameraConfig.model_validate(item) for item in data)
            except (json.JSONDecodeError, ValidationError, ValueError):
                raise RuntimeError(
                    "O arquivo local de configuração de câmeras é inválido."
                ) from None

            ids = [camera.id for camera in cameras]
            if len(ids) != len(set(ids)):
                raise RuntimeError(
                    "O arquivo local contém ids de câmeras duplicados."
                )
            return cameras

    def add(self, camera: CameraConfig) -> None:
        """Append a camera and atomically replace the private configuration file."""
        with self._lock:
            cameras = list(self.load())
            if any(existing.id == camera.id for existing in cameras):
                raise ValueError("Uma câmera com esse id já está cadastrada.")
            self._write([*cameras, camera])

    def update(self, camera: CameraConfig) -> None:
        """Replace an existing camera configuration atomically."""
        with self._lock:
            cameras = list(self.load())
            for index, existing in enumerate(cameras):
                if existing.id == camera.id:
                    cameras[index] = camera
                    self._write(cameras)
                    return
            raise ValueError("A câmera não está cadastrada pela interface.")

    def remove(self, camera_id: str) -> None:
        """Remove a camera entry, used to roll back a failed registration."""
        with self._lock:
            cameras = list(self.load())
            retained = [camera for camera in cameras if camera.id != camera_id]
            if len(retained) != len(cameras):
                self._write(retained)

    def _write(self, cameras: list[CameraConfig]) -> None:
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=parent,
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(
                    [camera.model_dump(mode="json") for camera in cameras],
                    file,
                    ensure_ascii=False,
                    indent=2,
                )
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_path, self._path)
        finally:
            temporary_path.unlink(missing_ok=True)
