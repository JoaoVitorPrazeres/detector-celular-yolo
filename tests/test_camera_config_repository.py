import json
import stat
from pathlib import Path

import pytest

from app.core.config import CameraConfig
from app.infrastructure.camera_config_repository import CameraConfigRepository


def test_repository_persists_camera_configs_with_private_permissions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "private" / "cameras.json"
    repository = CameraConfigRepository(path)
    camera = CameraConfig(
        id="network",
        name="Network camera",
        source="rtsp://operator:secret@camera.local/live",
    )

    repository.add(camera)

    assert repository.load() == (camera,)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "secret" in path.read_text(encoding="utf-8")


def test_repository_returns_empty_list_when_config_file_is_missing(
    tmp_path: Path,
) -> None:
    repository = CameraConfigRepository(tmp_path / "missing.json")

    assert repository.load() == ()


def test_repository_rejects_malformed_config_without_echoing_contents(
    tmp_path: Path,
) -> None:
    path = tmp_path / "cameras.json"
    path.write_text(
        json.dumps(
            [{"id": "bad/id", "name": "Camera", "source": "rtsp://secret@host"}]
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError) as error:
        CameraConfigRepository(path).load()

    assert "secret" not in str(error.value)
    assert "inválido" in str(error.value)


def test_repository_rejects_symbolic_link_config_path(tmp_path: Path) -> None:
    config = tmp_path / "cameras.json"
    config.write_text("[]", encoding="utf-8")
    linked_config = tmp_path / "linked-cameras.json"
    linked_config.symlink_to(config)

    with pytest.raises(RuntimeError, match="link simbólico"):
        CameraConfigRepository(linked_config).load()


def test_repository_removes_camera_entry(tmp_path: Path) -> None:
    repository = CameraConfigRepository(tmp_path / "cameras.json")
    repository.add(CameraConfig(id="front", name="Front", source="0"))
    repository.add(CameraConfig(id="side", name="Side", source="1"))

    repository.remove("front")

    assert [camera.id for camera in repository.load()] == ["side"]


def test_repository_updates_camera_connection_without_changing_its_id(
    tmp_path: Path,
) -> None:
    repository = CameraConfigRepository(tmp_path / "cameras.json")
    repository.add(CameraConfig(id="front", name="Front", source="0"))

    updated = CameraConfig(
        id="front",
        name="Front entrance",
        source="rtsp://operator:secret@camera.local/live",
    )
    repository.update(updated)

    assert repository.load() == (updated,)


def test_repository_rejects_update_for_unmanaged_camera(tmp_path: Path) -> None:
    repository = CameraConfigRepository(tmp_path / "cameras.json")

    with pytest.raises(ValueError, match="interface"):
        repository.update(CameraConfig(id="env", name="Environment", source="0"))
