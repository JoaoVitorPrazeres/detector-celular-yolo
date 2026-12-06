import re
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from app.domain.entities import StoredImage


class FileSystemImageRepository:
    """Store detection images in a local directory."""

    _ALLOWED_SUFFIXES: ClassVar[frozenset[str]] = frozenset({".jpg", ".jpeg", ".png"})
    _CAMERA_CAPTURE: ClassVar[re.Pattern[str]] = re.compile(
        r"^celular_detectado_([A-Za-z0-9_-]+)_"
    )

    def __init__(self, directory: Path) -> None:
        self.set_directory(directory)

    @property
    def directory(self) -> Path:
        return self._directory

    def set_directory(self, directory: Path) -> None:
        resolved = directory.expanduser().resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        if not resolved.is_dir():
            raise ValueError("A pasta de imagens deve ser um diretório válido.")
        self._directory = resolved

    def save(
        self,
        name: str,
        image_data: bytes,
        captured_at: datetime,
        camera_id: str | None = None,
    ) -> StoredImage:
        if camera_id is not None and re.fullmatch(r"[A-Za-z0-9_-]+", camera_id) is None:
            raise ValueError("ID de câmera inválido.")
        directory_parts = [camera_id] if camera_id is not None else []
        directory_parts.extend(captured_at.strftime("%Y/%m/%d").split("/"))
        relative_path = (Path(*directory_parts) / name).as_posix()
        path = self._image_path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise FileExistsError(f"A imagem já existe: {name}")

        path.write_bytes(image_data)
        return StoredImage(name, captured_at, len(image_data), relative_path, camera_id)

    def list_images(
        self,
        offset: int,
        limit: int,
        start: datetime | None = None,
        end: datetime | None = None,
        camera_id: str | None = None,
    ) -> list[StoredImage]:
        if offset < 0:
            raise ValueError("offset deve ser maior ou igual a zero.")
        if limit < 1:
            raise ValueError("limit deve ser maior que zero.")
        if start is not None and start.utcoffset() is None:
            raise ValueError("A data inicial precisa incluir o fuso horário.")
        if end is not None and end.utcoffset() is None:
            raise ValueError("A data final precisa incluir o fuso horário.")
        if start is not None and end is not None and start >= end:
            raise ValueError("A data inicial deve ser anterior à data final.")
        if camera_id is not None and re.fullmatch(r"[A-Za-z0-9_-]+", camera_id) is None:
            raise ValueError("ID de câmera inválido.")

        images = [
            self._metadata(path)
            for path in self._directory.rglob("*")
            if self._is_safe_image(path)
        ]
        images.sort(key=lambda image: image.captured_at, reverse=True)
        if start is not None:
            images = [image for image in images if image.captured_at >= start]
        if end is not None:
            images = [image for image in images if image.captured_at < end]
        if camera_id is not None:
            images = [image for image in images if image.camera_id == camera_id]
        return images[offset : offset + limit]

    def read(self, relative_path: str) -> bytes | None:
        path = self._image_path(relative_path)
        if not path.is_file():
            return None
        return path.read_bytes()

    def _image_path(self, relative_path: str) -> Path:
        if not relative_path or "\\" in relative_path:
            raise ValueError("Nome de imagem inválido.")

        parts = relative_path.split("/")
        if any(part in {"", ".", ".."} for part in parts) or len(parts) not in {
            1,
            4,
            5,
        }:
            raise ValueError("Nome de imagem inválido.")
        if (
            Path(parts[-1]).name != parts[-1]
            or Path(parts[-1]).suffix.lower() not in self._ALLOWED_SUFFIXES
        ):
            raise ValueError("Nome de imagem inválido.")

        date_parts: list[str] | None = None
        if len(parts) == 4:
            date_parts = parts[:3]
        elif len(parts) == 5:
            if re.fullmatch(r"[A-Za-z0-9_-]+", parts[0]) is None:
                raise ValueError("Caminho de câmera inválido.")
            date_parts = parts[1:4]

        if date_parts is not None:
            year, month, day = date_parts
            if (
                len(year) != 4
                or len(month) != 2
                or len(day) != 2
                or not year.isdecimal()
                or not month.isdecimal()
                or not day.isdecimal()
            ):
                raise ValueError("Caminho de imagem inválido.")
            try:
                datetime.strptime("/".join(date_parts), "%Y/%m/%d")
            except ValueError as error:
                raise ValueError("Caminho de imagem inválido.") from error

        path = self._directory.joinpath(*parts)
        if not path.resolve().is_relative_to(self._directory):
            raise ValueError("A imagem deve estar dentro do diretório configurado.")
        return path

    def _is_safe_image(self, path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            relative_path = path.relative_to(self._directory).as_posix()
            self._image_path(relative_path)
        except ValueError:
            return False
        return True

    def _metadata(self, path: Path) -> StoredImage:
        stat = path.stat()
        relative_path = path.relative_to(self._directory)
        relative_parts = relative_path.parts
        camera_id = (
            relative_parts[0]
            if len(relative_parts) == 5
            else self._camera_id(path.name)
        )
        return StoredImage(
            name=path.name,
            captured_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            size_bytes=stat.st_size,
            relative_path=relative_path.as_posix(),
            camera_id=camera_id,
        )

    def _camera_id(self, name: str) -> str | None:
        match = self._CAMERA_CAPTURE.match(name)
        return match.group(1) if match else None
