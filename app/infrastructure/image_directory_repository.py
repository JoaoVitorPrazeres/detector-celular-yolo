import json
import os
import tempfile
import threading
from pathlib import Path


class ImageDirectoryRepository:
    """Persist the detection image directory in a private JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path.expanduser()
        self._lock = threading.RLock()

    def load(self) -> Path | None:
        with self._lock:
            if self._path.is_symlink():
                raise RuntimeError(
                    "O arquivo local de configuração da pasta de imagens "
                    "não pode ser um link simbólico."
                )
            if not self._path.exists():
                return None
            self._path.chmod(0o600)
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("directory"), str):
                    raise ValueError
                return Path(data["directory"]).expanduser()
            except (json.JSONDecodeError, ValueError, OSError):
                raise RuntimeError(
                    "O arquivo local de configuração da pasta de imagens é inválido."
                ) from None

    def save(self, directory: Path) -> None:
        with self._lock:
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
                    json.dump({"directory": str(directory)}, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temporary_path, self._path)
            finally:
                temporary_path.unlink(missing_ok=True)
