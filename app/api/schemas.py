from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, StrictInt, model_validator

from app.core.config import CameraConfig


class ImageItem(BaseModel):
    name: str
    path: str
    captured_at: datetime
    size_bytes: int
    camera_id: str | None = None


class ImagePage(BaseModel):
    items: list[ImageItem]
    offset: int
    limit: int


class ImageDirectoryResponse(BaseModel):
    directory: str


class UpdateImageDirectoryRequest(BaseModel):
    directory: str = Field(min_length=1, max_length=4096)

    @model_validator(mode="after")
    def validate_directory(self) -> "UpdateImageDirectoryRequest":
        if not self.directory.strip():
            raise ValueError("Informe uma pasta válida.")
        if "\x00" in self.directory:
            raise ValueError("Informe uma pasta válida.")
        return self


class DetectionStatusResponse(BaseModel):
    running: bool
    fps: float
    last_detection_at: datetime | None
    error: str | None


class CameraStatusResponse(DetectionStatusResponse):
    id: str
    name: str
    editable: bool = False


class CameraConnectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    source_type: Literal["usb", "rtsp", "http", "https"]
    usb_index: StrictInt | None = Field(default=None, ge=0)
    rtsp_url: str | None = Field(default=None, min_length=1, max_length=2048)
    stream_url: str | None = Field(default=None, min_length=1, max_length=2048)

    @model_validator(mode="after")
    def validate_source_fields(self) -> "CameraConnectionRequest":
        if not self.name.strip():
            raise ValueError("Informe o nome da câmera.")
        if self.rtsp_url is not None and self.stream_url is not None:
            raise ValueError("Informe somente uma URL de conexão.")
        if self.source_type == "usb":
            if (
                self.usb_index is None
                or self.rtsp_url is not None
                or self.stream_url is not None
            ):
                raise ValueError("Informe somente o índice da câmera USB.")
        else:
            if self.usb_index is not None:
                raise ValueError("Informe somente a URL da câmera.")
            value = self.stream_url or self.rtsp_url
            if value is None:
                raise ValueError("Informe a URL da câmera.")
            expected_scheme = self.source_type
            normalized = _validate_stream_url(value, expected_scheme)
            if self.stream_url is not None:
                self.stream_url = normalized
            else:
                self.rtsp_url = normalized
        return self

    def source(self) -> str:
        if self.source_type == "usb":
            if self.usb_index is None:
                raise ValueError("Informe o índice da câmera USB.")
            return str(self.usb_index)
        stream_url = self.stream_url or self.rtsp_url
        if stream_url is None:
            raise ValueError("Informe a URL da câmera.")
        return stream_url


class AddCameraRequest(CameraConnectionRequest):
    id: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9_-]+$",
        min_length=1,
        max_length=64,
    )

    def to_camera_config(self, camera_id: str | None = None) -> CameraConfig:
        resolved_id = camera_id or self.id
        if resolved_id is None:
            raise ValueError("O id da câmera deve ser definido pelo runtime.")
        return CameraConfig(
            id=resolved_id,
            name=self.name,
            source=self.source(),
        )


class UpdateCameraRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    source_type: Literal["usb", "rtsp", "http", "https"] | None = None
    usb_index: StrictInt | None = Field(default=None, ge=0)
    rtsp_url: str | None = Field(default=None, min_length=1, max_length=2048)
    stream_url: str | None = Field(default=None, min_length=1, max_length=2048)

    @model_validator(mode="after")
    def validate_source_fields(self) -> "UpdateCameraRequest":
        if not self.name.strip():
            raise ValueError("Informe o nome da câmera.")
        if self.rtsp_url is not None and self.stream_url is not None:
            raise ValueError("Informe somente uma URL de conexão.")
        if self.source_type is None:
            if (
                self.usb_index is not None
                or self.rtsp_url is not None
                or self.stream_url is not None
            ):
                raise ValueError("Informe o tipo de conexão ao alterar a fonte.")
            return self
        if self.source_type == "usb":
            if (
                self.usb_index is None
                or self.rtsp_url is not None
                or self.stream_url is not None
            ):
                raise ValueError("Informe somente o índice da câmera USB.")
        else:
            if self.usb_index is not None:
                raise ValueError("Informe somente a URL da câmera.")
            value = self.stream_url or self.rtsp_url
            if value is None:
                raise ValueError("Informe a URL da câmera.")
            normalized = _validate_stream_url(value, self.source_type)
            if self.stream_url is not None:
                self.stream_url = normalized
            else:
                self.rtsp_url = normalized
        return self

    def to_camera_config(self, camera_id: str, current: CameraConfig) -> CameraConfig:
        source = current.source
        if self.source_type == "usb":
            if self.usb_index is None:
                raise ValueError("Informe o índice da câmera USB.")
            source = str(self.usb_index)
        elif self.source_type in {"rtsp", "http", "https"}:
            stream_url = self.stream_url or self.rtsp_url
            if stream_url is None:
                raise ValueError("Informe a URL da câmera.")
            source = stream_url
        return CameraConfig(id=camera_id, name=self.name, source=source)


def _validate_stream_url(value: str, expected_scheme: str) -> str:
    normalized = value.strip()
    if any(character.isspace() for character in normalized):
        raise ValueError("Informe uma URL de câmera válida.")
    try:
        parsed = urlsplit(normalized)
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        raise ValueError("Informe uma URL de câmera válida.") from None
    if (
        parsed.scheme.lower() != expected_scheme
        or not hostname
        or parsed.fragment
    ):
        raise ValueError("Informe uma URL de câmera válida.")
    return normalized


class DetectionActionResponse(BaseModel):
    running: bool
    changed: bool


class ErrorResponse(BaseModel):
    detail: str


class AuthSetupRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=12, max_length=1024)

    @model_validator(mode="after")
    def validate_username(self) -> "AuthSetupRequest":
        self.username = self.username.strip()
        if not self.username:
            raise ValueError("Informe um nome de usuário.")
        return self


class AuthLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)

    @model_validator(mode="after")
    def validate_username(self) -> "AuthLoginRequest":
        self.username = self.username.strip()
        if not self.username:
            raise ValueError("Informe um nome de usuário.")
        return self


class AuthSetupStatusResponse(BaseModel):
    setup_required: bool
