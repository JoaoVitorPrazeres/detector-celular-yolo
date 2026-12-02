import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    model_path: str = "models/yolo11n.pt"
    camera_index: int = 0
    frame_width: int = 640
    frame_height: int = 480
    fps: int = 30
    inference_size: int = 640
    confidence: float = 0.25
    capture_interval_seconds: float = 1.0
    samba_server: str = "192.168.1.101"
    samba_share_name: str = "SharedFolder"
    samba_username: Optional[str] = None
    samba_password: Optional[str] = None

    @property
    def samba_share_path(self) -> str:
        return f"\\\\{self.samba_server}\\{self.samba_share_name}"

    @classmethod
    def from_environment(cls) -> "Settings":
        load_dotenv()
        return cls(
            model_path=os.getenv("MODEL_PATH", cls.model_path),
            camera_index=int(os.getenv("CAMERA_INDEX", cls.camera_index)),
            frame_width=int(os.getenv("FRAME_WIDTH", cls.frame_width)),
            frame_height=int(os.getenv("FRAME_HEIGHT", cls.frame_height)),
            fps=int(os.getenv("CAMERA_FPS", cls.fps)),
            inference_size=int(os.getenv("INFERENCE_SIZE", cls.inference_size)),
            confidence=float(os.getenv("CONFIDENCE", cls.confidence)),
            capture_interval_seconds=float(
                os.getenv("CAPTURE_INTERVAL_SECONDS", cls.capture_interval_seconds)
            ),
            samba_server=os.getenv("SAMBA_SERVER", cls.samba_server),
            samba_share_name=os.getenv("SAMBA_SHARE_NAME", cls.samba_share_name),
            samba_username=os.getenv("SAMBA_USERNAME"),
            samba_password=os.getenv("SAMBA_PASSWORD"),
        )
