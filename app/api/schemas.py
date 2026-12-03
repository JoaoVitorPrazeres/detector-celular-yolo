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
    source_type: Literal["usb", "rtsp"]
    usb_index: StrictInt | None = Field(default=None, ge=0)
    rtsp_url: str | None = Field(default=None, min_length=1, max_length=2048)

    @model_validator(mode="after")
    def validate_source_fields(self) -> "CameraConnectionRequest":
        if not self.name.strip():
            raise ValueError("Informe o nome da câmera.")
        if self.source_type == "usb":
            if self.usb_index is None or self.rtsp_url is not None:
                raise ValueError("Informe somente o índice da câmera USB.")
        else:
            if self.usb_index is not None or self.rtsp_url is None:
                raise ValueError("Informe somente a URL da câmera RTSP.")
            self.rtsp_url = self.rtsp_url.strip()
            if any(character.isspace() for character in self.rtsp_url):
                raise ValueError("Informe uma URL RTSP válida.")
            try:
                parsed = urlsplit(self.rtsp_url)
                hostname = parsed.hostname
                parsed.port
            except ValueError:
                raise ValueError("Informe uma URL RTSP válida.") from None
            if parsed.scheme.lower() != "rtsp" or not hostname or parsed.fragment:
                raise ValueError("Informe uma URL RTSP válida.")
        return self

    def source(self) -> str:
        if self.source_type == "usb":
            if self.usb_index is None:
                raise ValueError("Informe o índice da câmera USB.")
            return str(self.usb_index)
        if self.rtsp_url is None:
            raise ValueError("Informe a URL da câmera RTSP.")
        return self.rtsp_url


class AddCameraRequest(CameraConnectionRequest):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$", min_length=1, max_length=64)

    def to_camera_config(self) -> CameraConfig:
        return CameraConfig(id=self.id, name=self.name, source=self.source())


class UpdateCameraRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    source_type: Literal["usb", "rtsp"] | None = None
    usb_index: StrictInt | None = Field(default=None, ge=0)
    rtsp_url: str | None = Field(default=None, min_length=1, max_length=2048)

    @model_validator(mode="after")
    def validate_source_fields(self) -> "UpdateCameraRequest":
        if not self.name.strip():
            raise ValueError("Informe o nome da câmera.")
        if self.source_type is None:
            if self.usb_index is not None or self.rtsp_url is not None:
                raise ValueError("Informe o tipo de conexão ao alterar a fonte.")
            return self
        if self.source_type == "usb":
            if self.usb_index is None or self.rtsp_url is not None:
                raise ValueError("Informe somente o índice da câmera USB.")
        elif self.usb_index is not None or self.rtsp_url is None:
            raise ValueError("Informe somente a URL da câmera RTSP.")
        if self.rtsp_url is not None:
            self.rtsp_url = self.rtsp_url.strip()
            if any(character.isspace() for character in self.rtsp_url):
                raise ValueError("Informe uma URL RTSP válida.")
            try:
                parsed = urlsplit(self.rtsp_url)
                hostname = parsed.hostname
                parsed.port
            except ValueError:
                raise ValueError("Informe uma URL RTSP válida.") from None
            if parsed.scheme.lower() != "rtsp" or not hostname or parsed.fragment:
                raise ValueError("Informe uma URL RTSP válida.")
        return self

    def to_camera_config(self, camera_id: str, current: CameraConfig) -> CameraConfig:
        source = current.source
        if self.source_type == "usb":
            if self.usb_index is None:
                raise ValueError("Informe o índice da câmera USB.")
            source = str(self.usb_index)
        elif self.source_type == "rtsp":
            if self.rtsp_url is None:
                raise ValueError("Informe a URL da câmera RTSP.")
            source = self.rtsp_url
        return CameraConfig(id=camera_id, name=self.name, source=source)


class DetectionActionResponse(BaseModel):
    running: bool
    changed: bool


class ErrorResponse(BaseModel):
    detail: str
