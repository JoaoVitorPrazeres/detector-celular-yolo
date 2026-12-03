import logging
import time
import threading
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest

from app.api import runtime as runtime_module
from app.api.runtime import build_runtime
from app.core.config import CameraConfig, Settings
from app.domain.entities import Detection, StoredImage
from app.domain.interfaces import FrameSource, ImageRepository
from app.infrastructure.camera_config_repository import CameraConfigRepository
from app.services.camera_manager import (
    CameraManager,
    DuplicateCameraError,
    ManagedCamera,
)
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


class FakeSource:
    is_live = False

    def __init__(self) -> None:
        self.opened = False
        self.released = False

    def open(self) -> None:
        self.opened = True

    def read(self) -> tuple[bool, object]:
        if not self.opened or self.released:
            return False, None
        time.sleep(0.001)
        return True, object()

    def is_open(self) -> bool:
        return self.opened and not self.released

    def release(self) -> None:
        self.released = True


class FakeDetector:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.called = threading.Event()

    def detect(self, frame: object) -> list[Detection]:
        self.called.set()
        if self.fail:
            raise RuntimeError("inference failed")
        return []


class FakeAnnotator:
    def annotate(self, frame: object, detections: object) -> object:
        return frame


class FakeRepository:
    def save(
        self,
        name: str,
        image_data: bytes,
        captured_at: datetime,
        camera_id: str | None = None,
    ) -> StoredImage:
        return StoredImage(name, captured_at, len(image_data), name, camera_id)

    def list_images(
        self,
        offset: int,
        limit: int,
        start: datetime | None = None,
        end: datetime | None = None,
        camera_id: str | None = None,
    ) -> list[StoredImage]:
        return []

    def read(self, relative_path: str) -> bytes | None:
        return None


def _encoder(
    extension: str, frame: object, parameters: list[int]
) -> tuple[bool, object]:
    return True, type("Encoded", (), {"tobytes": lambda self: b"frame"})()


def _make_camera(
    camera_id: str,
    detector: FakeDetector | None = None,
) -> tuple[ManagedCamera, FakeSource, FakeDetector]:
    source = FakeSource()
    object_detector = detector or FakeDetector()
    publisher = FramePublisher()
    service = DetectionService(
        Settings(
            image_directory=Path("/tmp"),
            process_every_n_frames=1,
        ),
        cast(FrameSource, source),
        object_detector,
        FakeAnnotator(),
        cast(ImageRepository, FakeRepository()),
        publisher,
        logger=logging.getLogger(f"test.{camera_id}"),
        encoder=_encoder,
        camera_id=camera_id,
    )
    config = CameraConfig(id=camera_id, name=f"Camera {camera_id}", source="0")
    return ManagedCamera(config, service, publisher), source, object_detector


def test_camera_config_validates_unique_ids_and_allowed_characters() -> None:
    with pytest.raises(ValueError):
        CameraConfig(id="bad/id", name="Invalid", source="0")

    with pytest.raises(ValueError, match="únicos"):
        Settings(
            cameras=[
                CameraConfig(id="front", name="Front", source="0"),
                CameraConfig(id="front", name="Duplicate", source="1"),
            ]
        )


def test_settings_preserve_single_camera_source_compatibility() -> None:
    settings = Settings(camera_source="rtsp://camera.local/live")

    assert [
        (camera.id, camera.name, camera.source)
        for camera in settings.configured_cameras
    ] == [("camera-1", "Câmera 1", "rtsp://camera.local/live")]


def test_camera_config_accepts_numeric_webcam_indices() -> None:
    camera = CameraConfig(id="webcam", name="Webcam", source=0)

    assert camera.source == "0"


def test_camera_manager_adds_and_removes_stopped_camera() -> None:
    first, _, _ = _make_camera("front")
    second, source, _ = _make_camera("side")
    manager = CameraManager([first])

    manager.add_camera(second)

    assert [camera.config.id for camera in manager.list_cameras()] == [
        "front",
        "side",
    ]
    with pytest.raises(DuplicateCameraError):
        manager.add_camera(second)
    assert manager.remove_camera("side") is second
    assert source.released is False
    assert manager.get_camera("side") is None


def test_camera_manager_replaces_only_a_stopped_camera() -> None:
    original, _, _ = _make_camera("front")
    replacement, _, _ = _make_camera("front")
    manager = CameraManager([original])

    assert manager.replace_camera("front", replacement) is original
    assert manager.get_camera("front") is replacement

    replacement.service.start()
    with pytest.raises(RuntimeError, match="Pare"):
        manager.replace_camera("front", original)
    manager.stop_all()


def test_two_camera_services_run_simultaneously() -> None:
    first, first_source, first_detector = _make_camera("front")
    second, second_source, second_detector = _make_camera("side")
    manager = CameraManager([first, second])

    assert first.service.start()
    assert second.service.start()
    assert first_detector.called.wait(timeout=1)
    assert second_detector.called.wait(timeout=1)
    assert first.service.status().running
    assert second.service.status().running

    manager.stop_all()

    assert first_source.released
    assert second_source.released
    assert not first.service.status().running
    assert not second.service.status().running


def test_failure_in_one_camera_does_not_stop_the_other() -> None:
    failing_detector = FakeDetector(fail=True)
    first, first_source, _ = _make_camera("front", failing_detector)
    second, second_source, second_detector = _make_camera("side")
    manager = CameraManager([first, second])

    first.service.start()
    second.service.start()
    assert second_detector.called.wait(timeout=1)
    deadline = time.monotonic() + 1
    while first.service.status().error is None and time.monotonic() < deadline:
        time.sleep(0.001)

    assert first.service.status().error == "inference failed"
    assert first_source.released
    assert second.service.status().running
    assert not second_source.released

    manager.stop_all()
    assert second_source.released


def test_runtime_creates_a_distinct_detector_and_publisher_per_camera(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    detectors: list[object] = []

    def detector_factory(model_path: Path, confidence: float) -> object:
        detector = FakeDetector()
        detectors.append(detector)
        return detector

    monkeypatch.setattr(runtime_module, "YoloDetector", detector_factory)
    monkeypatch.setattr(runtime_module, "create_frame_source", lambda source: FakeSource())
    settings = Settings(
        cameras=[
            CameraConfig(id="front", name="Front", source="0"),
            CameraConfig(id="side", name="Side", source="1"),
        ],
        image_directory=tmp_path,
        camera_config_path=tmp_path / "cameras.json",
    )

    runtime = build_runtime(settings)
    cameras = runtime.camera_manager.list_cameras()

    assert len(cameras) == 2
    assert len(detectors) == 2
    assert detectors[0] is not detectors[1]
    assert cameras[0].frame_publisher is not cameras[1].frame_publisher
    assert cameras[0].config.id == "front"
    assert cameras[1].config.id == "side"

    added = runtime.add_camera(
        CameraConfig(id="back", name="Back", source="2")
    )

    assert added.config.id == "back"
    assert len(runtime.camera_manager.list_cameras()) == 3
    assert CameraConfigRepository(settings.camera_config_path).load() == (
        CameraConfig(id="back", name="Back", source="2"),
    )
    reloaded_runtime = build_runtime(settings)

    assert [
        camera.config.id
        for camera in reloaded_runtime.camera_manager.list_cameras()
    ] == ["front", "side", "back"]
