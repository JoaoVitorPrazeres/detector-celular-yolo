import logging
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.services import detection_service as detection_service_module
from app.core.config import Settings
from app.domain.entities import Detection, DetectionStatus, StoredImage
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


class FakeFrameSource:
    def __init__(self, fail_on_open: bool = False) -> None:
        self.fail_on_open = fail_on_open
        self.is_live = False
        self.opened = False
        self.released = False
        self._counter = 0

    def open(self) -> None:
        if self.fail_on_open:
            raise RuntimeError("source unavailable")
        self.opened = True

    def read(self) -> tuple[bool, object]:
        if not self.opened:
            return False, None
        self._counter += 1
        time.sleep(0.001)
        return True, self._counter

    def is_open(self) -> bool:
        return self.opened and not self.released

    def release(self) -> None:
        self.released = True


class FakeDetector:
    def __init__(self, detections: list[Detection] | None = None) -> None:
        self.detections = detections or []
        self.calls = 0
        self.called = threading.Event()

    def detect(self, frame: object) -> list[Detection]:
        self.calls += 1
        self.called.set()
        return self.detections


class FakeAnnotator:
    def __init__(self) -> None:
        self.calls: list[tuple[object, Any]] = []

    def annotate(self, frame: object, detections: Any) -> object:
        self.calls.append((frame, detections))
        return frame


class FakeImageRepository:
    def __init__(self) -> None:
        self.saved: list[tuple[str, bytes, datetime, str | None]] = []

    def save(
        self,
        name: str,
        image_data: bytes,
        captured_at: datetime,
        camera_id: str | None = None,
    ) -> StoredImage:
        self.saved.append((name, image_data, captured_at, camera_id))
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

    def read(self, name: str) -> bytes | None:
        return None


def fake_encoder(
    extension: str, frame: object, parameters: list[int]
) -> tuple[bool, object]:
    assert extension == ".jpg"
    assert parameters[0] == 1
    return True, type("Encoded", (), {"tobytes": lambda self: b"jpeg-data"})()


def make_service(
    source: FakeFrameSource | None = None,
    detector: FakeDetector | None = None,
    repository: FakeImageRepository | None = None,
    process_every_n_frames: int = 1,
    cooldown: float = 30,
) -> tuple[
    DetectionService,
    FakeFrameSource,
    FakeDetector,
    FakeAnnotator,
    FakeImageRepository,
    FramePublisher,
]:
    frame_source = source or FakeFrameSource()
    object_detector = detector or FakeDetector()
    annotator = FakeAnnotator()
    image_repository = repository or FakeImageRepository()
    publisher = FramePublisher()
    settings = Settings(
        model_path=Path("unused.pt"),
        image_directory=Path("/tmp"),
        process_every_n_frames=process_every_n_frames,
        capture_cooldown_seconds=cooldown,
    )
    service = DetectionService(
        settings,
        frame_source,
        object_detector,
        annotator,
        image_repository,
        publisher,
        logger=logging.getLogger("test.detector"),
        encoder=fake_encoder,
    )
    return (
        service,
        frame_source,
        object_detector,
        annotator,
        image_repository,
        publisher,
    )


def test_live_source_reports_open_failure_instead_of_running() -> None:
    source = FakeFrameSource(fail_on_open=True)
    source.is_live = True
    service, _, _, _, _, _ = make_service(source=source)

    assert service.start() is True
    assert source.opened is False

    deadline = time.monotonic() + 1
    while service.status().error is None and time.monotonic() < deadline:
        time.sleep(0.01)

    assert not service.status().running
    assert service.status().error is not None
    service.stop()


def test_start_is_idempotent_and_stop_releases_source() -> None:
    service, source, detector, _, _, _ = make_service()

    assert service.start() is True
    assert detector.called.wait(timeout=1)
    assert service.start() is False
    assert service.status().running
    assert service.stop() is True
    assert service.stop() is False
    assert source.released
    assert not service.status().running


def test_service_processes_every_nth_frame_and_publishes_jpeg() -> None:
    service, source, detector, annotator, _, publisher = make_service(
        process_every_n_frames=3
    )

    service.start()
    assert detector.called.wait(timeout=1)
    service.stop()

    assert detector.calls >= 1
    assert detector.calls < len(annotator.calls)
    assert publisher.latest() is not None
    assert publisher.latest()[1] == b"jpeg-data"
    assert source.released


def test_service_saves_detection_images_with_cooldown() -> None:
    detection = Detection(67, "cell phone", 0.9, 1, 2, 3, 4)
    detector = FakeDetector([detection])
    service, _, _, _, repository, _ = make_service(
        detector=detector,
        process_every_n_frames=1,
        cooldown=30,
    )

    service.start()
    assert detector.called.wait(timeout=1)
    time.sleep(0.02)
    service.stop()

    assert len(repository.saved) == 1
    name, image_data, captured_at, camera_id = repository.saved[0]
    assert name.startswith("celular_detectado_camera-1_")
    assert name.endswith(".jpg")
    assert image_data == b"jpeg-data"
    assert captured_at.tzinfo == UTC
    assert camera_id == "camera-1"
    assert service.status().last_detection_at is not None


def test_start_reports_source_open_failure() -> None:
    service, source, _, _, _, _ = make_service(
        source=FakeFrameSource(fail_on_open=True)
    )

    with pytest.raises(RuntimeError, match="source unavailable"):
        service.start()

    assert source.released
    status: DetectionStatus = service.status()
    assert not status.running
    assert status.error == "source unavailable"


def test_service_records_detection_errors_and_releases_source() -> None:
    class BrokenDetector(FakeDetector):
        def detect(self, frame: object) -> list[Detection]:
            raise RuntimeError("inference failed")

    service, source, _, _, _, _ = make_service(detector=BrokenDetector())

    service.start()
    deadline = time.monotonic() + 1
    while service.status().error is None and time.monotonic() < deadline:
        time.sleep(0.001)

    assert service.status().error == "inference failed"
    assert not service.status().running
    assert source.released


def test_live_source_detection_uses_latest_frame_without_queueing_old_frames() -> None:
    class FastLiveSource(FakeFrameSource):
        def __init__(self) -> None:
            super().__init__()
            self.is_live = True
            self.frames_read = 0

        def read(self) -> tuple[bool, object]:
            if self.frames_read < 80:
                self.frames_read += 1
            time.sleep(0.001)
            return True, self.frames_read

    class SlowDetector(FakeDetector):
        def __init__(self) -> None:
            super().__init__()
            self.frames: list[object] = []
            self.saw_latest = threading.Event()

        def detect(self, frame: object) -> list[Detection]:
            self.frames.append(frame)
            if frame == 80:
                self.saw_latest.set()
            time.sleep(0.005)
            return []

    source = FastLiveSource()
    detector = SlowDetector()
    service, _, _, annotator, _, _ = make_service(
        source=source,
        detector=detector,
        process_every_n_frames=4,
    )

    service.start()
    assert detector.saw_latest.wait(timeout=2)
    time.sleep(0.02)
    assert service.status().running
    service.stop()

    assert source.frames_read == 80
    assert detector.frames[-1] == 80
    assert len(annotator.calls) < source.frames_read
    assert source.released


def test_live_source_reconnects_with_progressive_backoff_and_hides_credentials(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class ReconnectingSource(FakeFrameSource):
        def __init__(self) -> None:
            super().__init__()
            self.is_live = True
            self.open_attempts = 0
            self.read_attempts = 0

        def open(self) -> None:
            self.open_attempts += 1
            if self.open_attempts <= 2:
                raise RuntimeError(
                    "failed rtsp://operator:secret@camera.local/live"
                )
            self.opened = True
            self.released = False

        def read(self) -> tuple[bool, object]:
            self.read_attempts += 1
            if self.read_attempts == 1:
                return False, None
            time.sleep(0.001)
            return True, self.read_attempts

    monkeypatch.setattr(
        detection_service_module, "_RECONNECT_INITIAL_DELAY_SECONDS", 0.005
    )
    monkeypatch.setattr(
        detection_service_module, "_RECONNECT_MAX_DELAY_SECONDS", 0.01
    )
    source = ReconnectingSource()
    service, _, detector, _, _, _ = make_service(source=source)

    service.start()
    assert detector.called.wait(timeout=1)

    assert source.open_attempts >= 4
    assert service.status().error is None
    assert "secret" not in caplog.text
    assert service.stop()


def test_stop_interrupts_reconnection_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class UnavailableLiveSource(FakeFrameSource):
        def __init__(self) -> None:
            super().__init__()
            self.is_live = True
            self.open_attempts = 0
            self.attempted_open = threading.Event()

        def open(self) -> None:
            self.open_attempts += 1
            self.attempted_open.set()
            raise RuntimeError("rtsp://operator:secret@camera.local/live")

    monkeypatch.setattr(
        detection_service_module, "_RECONNECT_INITIAL_DELAY_SECONDS", 5
    )
    monkeypatch.setattr(
        detection_service_module, "_RECONNECT_MAX_DELAY_SECONDS", 5
    )
    source = UnavailableLiveSource()
    service, _, _, _, _, _ = make_service(source=source)

    service.start()
    assert source.attempted_open.wait(timeout=1)
    started_at = time.monotonic()

    assert service.stop()

    assert time.monotonic() - started_at < 1
    assert source.open_attempts == 1
    assert source.released


def test_reconnection_delay_doubles_until_maximum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        detection_service_module, "_RECONNECT_MAX_DELAY_SECONDS", 3
    )

    delays = [1.0]
    for _ in range(4):
        delays.append(detection_service_module._next_reconnect_delay(delays[-1]))

    assert delays == [1.0, 2.0, 3.0, 3.0, 3.0]
