import logging
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.core.logging import JsonLogFormatter
from app.infrastructure.frame_source import (
    HTTPFrameSource,
    RTSPFrameSource,
    VideoFileFrameSource,
    WebcamFrameSource,
    create_frame_source,
)


@pytest.mark.parametrize(
    ("value", "expected_type"),
    [
        ("0", WebcamFrameSource),
        ("2", WebcamFrameSource),
        ("./videos/sample.mp4", VideoFileFrameSource),
        ("rtsp://camera.local/live", RTSPFrameSource),
        ("http://camera.local:8080/video", HTTPFrameSource),
        ("https://camera.local:8443/video", HTTPFrameSource),
    ],
)
def test_factory_selects_source(value: str, expected_type: type) -> None:
    assert isinstance(create_frame_source(value), expected_type)


def test_factory_rejects_empty_source() -> None:
    with pytest.raises(ValueError):
        create_frame_source("  ")


def test_factory_preserves_video_file_path() -> None:
    path = Path("videos/sample.mp4")

    source = create_frame_source(str(path))

    assert isinstance(source, VideoFileFrameSource)


def test_opencv_source_opens_reads_and_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.infrastructure import frame_source

    capture = Mock()
    capture.isOpened.return_value = True
    capture.read.return_value = (True, object())
    video_capture = Mock(return_value=capture)
    monkeypatch.setattr(frame_source.cv2, "VideoCapture", video_capture)
    source = WebcamFrameSource(1)

    assert not source.is_open()
    source.open()
    assert source.is_open()
    success, frame = source.read()
    assert success
    assert frame is not None
    source.release()
    capture.release.assert_called_once()
    assert not source.is_open()


def test_opencv_source_releases_capture_when_open_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.infrastructure import frame_source

    capture = Mock()
    capture.isOpened.return_value = False
    monkeypatch.setattr(frame_source.cv2, "VideoCapture", Mock(return_value=capture))
    source = VideoFileFrameSource("missing.mp4")

    with pytest.raises(RuntimeError, match="Não foi possível abrir"):
        source.open()

    capture.release.assert_called_once()


def test_rtsp_open_failure_does_not_expose_url_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.infrastructure import frame_source

    capture = Mock()
    capture.isOpened.return_value = False
    monkeypatch.setattr(frame_source.cv2, "VideoCapture", Mock(return_value=capture))
    source = RTSPFrameSource("rtsp://operator:secret@camera.local/live")

    with pytest.raises(RuntimeError) as error:
        source.open()

    assert "secret" not in str(error.value)
    assert "operator" not in str(error.value)


def test_json_logs_redact_rtsp_user_information() -> None:
    record = logging.LogRecord(
        "test",
        logging.ERROR,
        __file__,
        1,
        "Could not open rtsp://operator:secret@camera.local/live",
        (),
        None,
    )
    record.camera_url = "rtsp://operator:secret@camera.local/live"

    formatted = JsonLogFormatter().format(record)

    assert "secret" not in formatted
    assert "operator" not in formatted
    assert "rtsp://[REDACTED]@camera.local/live" in formatted


@pytest.mark.parametrize(
    "url",
    [
        "http://operator:secret@camera.local/video",
        "https://operator:secret@camera.local/video",
    ],
)
def test_json_logs_redact_http_url_user_information(url: str) -> None:
    record = logging.LogRecord(
        "test",
        logging.ERROR,
        __file__,
        1,
        f"Could not open {url}",
        (),
        None,
    )
    record.camera_url = url

    formatted = JsonLogFormatter().format(record)

    assert "secret" not in formatted
    assert "operator" not in formatted
    assert "[REDACTED]@camera.local" in formatted
