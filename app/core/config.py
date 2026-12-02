from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    model_path: Path = Path("models/yolo11n.pt")
    image_directory: Path = Path("/srv/compartilhada")
    confidence: float = Field(default=0.25, ge=0.0, le=1.0)
    process_every_n_frames: int = Field(default=4, ge=1)
    jpeg_quality: int = Field(default=80, ge=1, le=100)
    capture_cooldown_seconds: float = Field(default=1.0, ge=0.0)
    auth_username: str | None = None
    auth_password: SecretStr | None = None
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
