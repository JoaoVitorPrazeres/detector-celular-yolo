from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from app.domain.entities import StoredImage


class FileSystemImageRepository:
    """Store detection images in a local directory."""

    _ALLOWED_SUFFIXES: ClassVar[frozenset[str]] = frozenset({".jpg", ".jpeg", ".png"})

    def __init__(self, directory: Path) -> None:
        self._directory = directory.expanduser().resolve()
        self._directory.mkdir(parents=True, exist_ok=True)

    def save(self, name: str, image_data: bytes, captured_at: datetime) -> StoredImage:
        path = self._image_path(name)
        if path.exists():
            raise FileExistsError(f"A imagem já existe: {name}")

        path.write_bytes(image_data)
        return StoredImage(name, captured_at, len(image_data))

    def list_images(self, offset: int, limit: int) -> list[StoredImage]:
        if offset < 0:
            raise ValueError("offset deve ser maior ou igual a zero.")
        if limit < 1:
            raise ValueError("limit deve ser maior que zero.")

        images = [
            self._metadata(path)
            for path in self._directory.iterdir()
            if self._is_safe_image(path)
        ]
        images.sort(key=lambda image: image.captured_at, reverse=True)
        return images[offset : offset + limit]

    def read(self, name: str) -> bytes | None:
        path = self._image_path(name)
        if not path.is_file():
            return None
        return path.read_bytes()

    def _image_path(self, name: str) -> Path:
        if (
            not name
            or name in {".", ".."}
            or "/" in name
            or "\\" in name
            or Path(name).name != name
            or Path(name).suffix.lower() not in self._ALLOWED_SUFFIXES
        ):
            raise ValueError("Nome de imagem inválido.")

        path = self._directory / name
        if path.resolve().parent != self._directory:
            raise ValueError("A imagem deve estar dentro do diretório configurado.")
        return path

    def _is_safe_image(self, path: Path) -> bool:
        return (
            path.suffix.lower() in self._ALLOWED_SUFFIXES
            and path.is_file()
            and path.resolve().parent == self._directory
        )

    def _metadata(self, path: Path) -> StoredImage:
        stat = path.stat()
        return StoredImage(
            name=path.name,
            captured_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            size_bytes=stat.st_size,
        )
