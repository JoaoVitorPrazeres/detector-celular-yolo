import re
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class CameraConfig(BaseModel):
    """Configuration for one video source."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1)
    source: str = Field(min_length=1)

    @field_validator("source", mode="before")
    @classmethod
    def normalize_webcam_index(cls, value: object) -> object:
        if isinstance(value, int) and not isinstance(value, bool):
            if value < 0:
                raise ValueError("O índice da webcam não pode ser negativo.")
            return str(value)
        return value

    @field_validator("name", "source")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("O valor não pode estar vazio.")
        return normalized


class Settings(BaseSettings):
    """Application settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    camera_source: str = "0"
    cameras: list[CameraConfig] | None = None
    camera_config_path: Path = Path(".camera-config.json")
    auth_config_path: Path = Path(".auth-config.json")
    auth_session_secret_path: Path = Path(".auth-session-secret")
    image_directory_config_path: Path = Path(".image-directory.json")
    model_path: Path = Path("models/yolo11n.pt")
    image_directory: Path = Path("/srv/compartilhada")
    confidence: float = Field(default=0.25, ge=0.0, le=1.0)
    process_every_n_frames: int = Field(default=4, ge=1)
    jpeg_quality: int = Field(default=80, ge=1, le=100)
    capture_cooldown_seconds: float = Field(default=1.0, ge=0.0)
    auth_username: str | None = None
    auth_password: SecretStr | None = None
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @model_validator(mode="after")
    def validate_camera_ids(self) -> Self:
        if self.cameras is None:
            return self
        if not self.cameras:
            raise ValueError("Configure ao menos uma câmera.")
        ids = [camera.id for camera in self.cameras]
        if len(ids) != len(set(ids)):
            raise ValueError("Os ids das câmeras precisam ser únicos.")
        return self

    @property
    def configured_cameras(self) -> list[CameraConfig]:
        """Return configured cameras or a backward-compatible single camera."""
        if self.cameras is not None:
            return self.cameras
        return [
            CameraConfig(
                id="camera-1",
                name="Câmera 1",
                source=self.camera_source,
            )
        ]
