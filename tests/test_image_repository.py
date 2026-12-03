import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.infrastructure.image_repository import FileSystemImageRepository


def test_save_read_and_list_images_newest_first(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)
    older_time = datetime(2026, 1, 1, tzinfo=UTC)
    newer_time = datetime(2026, 1, 2, tzinfo=UTC)

    older = repository.save("older.jpg", b"older", older_time)
    newer = repository.save("newer.png", b"newer", newer_time)

    assert older.size_bytes == 5
    assert older.relative_path == "2026/01/01/older.jpg"
    assert newer.captured_at == newer_time
    assert repository.read(newer.relative_path) == b"newer"
    assert [image.name for image in repository.list_images(0, 1)] == ["newer.png"]
    assert repository.list_images(0, 1)[0].relative_path == "2026/01/02/newer.png"
    assert repository.list_images(1, 1)[0].name == "older.jpg"


def test_saves_camera_capture_inside_camera_and_date_directories(
    tmp_path: Path,
) -> None:
    repository = FileSystemImageRepository(tmp_path)
    captured_at = datetime(2026, 1, 2, tzinfo=UTC)
    filename = "celular_detectado_front-door_capture.jpg"

    saved = repository.save(
        filename,
        b"camera-frame",
        captured_at,
        camera_id="front-door",
    )
    listed = repository.list_images(0, 10)

    assert saved.relative_path == (
        "front-door/2026/01/02/celular_detectado_front-door_capture.jpg"
    )
    assert repository.read(saved.relative_path) == b"camera-frame"
    assert listed[0].relative_path == saved.relative_path
    assert listed[0].camera_id == "front-door"


def test_camera_capture_rejects_invalid_camera_folder_id(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)

    with pytest.raises(ValueError, match="ID de câmera"):
        repository.save(
            "capture.jpg",
            b"data",
            datetime.now(UTC),
            camera_id="../outside",
        )


@pytest.mark.parametrize(
    "name",
    [
        "../outside.jpg",
        "..\\outside.jpg",
        "/tmp/outside.jpg",
        "nested/image.jpg",
        "2026/02/30/image.jpg",
        "2026/2/03/image.jpg",
        "",
        ".",
        "..",
        "notes.txt",
    ],
)
def test_rejects_path_traversal_and_unsupported_names(
    tmp_path: Path, name: str
) -> None:
    repository = FileSystemImageRepository(tmp_path)

    with pytest.raises(ValueError):
        repository.read(name)

    with pytest.raises(ValueError):
        repository.save(name, b"data", datetime.now(UTC))


def test_rejects_symlink_that_resolves_outside_repository(tmp_path: Path) -> None:
    image_directory = tmp_path / "images"
    image_directory.mkdir()
    outside_image = tmp_path / "outside.jpg"
    outside_image.write_bytes(b"private")
    (image_directory / "linked.jpg").symlink_to(outside_image)
    repository = FileSystemImageRepository(image_directory)

    with pytest.raises(ValueError):
        repository.read("linked.jpg")

    assert repository.list_images(0, 10) == []


@pytest.mark.parametrize(
    ("offset", "limit"),
    [(-1, 1), (0, 0), (0, -1)],
)
def test_rejects_invalid_pagination(tmp_path: Path, offset: int, limit: int) -> None:
    repository = FileSystemImageRepository(tmp_path)

    with pytest.raises(ValueError):
        repository.list_images(offset, limit)


def test_read_returns_none_for_missing_image(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)

    assert repository.read("missing.jpg") is None


def test_list_images_filters_by_inclusive_start_and_exclusive_end(
    tmp_path: Path,
) -> None:
    repository = FileSystemImageRepository(tmp_path)
    images = [
        repository.save(
            f"{day}.jpg",
            b"image",
            datetime(2026, 12, day, 12, tzinfo=UTC),
        )
        for day in (1, 2, 3)
    ]
    for image in images:
        timestamp = image.captured_at.timestamp()
        os.utime(tmp_path / image.relative_path, (timestamp, timestamp))

    matching = repository.list_images(
        0,
        10,
        start=datetime(2026, 12, 2, tzinfo=UTC),
        end=datetime(2026, 12, 3, tzinfo=UTC),
    )

    assert [image.name for image in matching] == ["2.jpg"]


def test_lists_existing_flat_images_and_new_date_folders(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)
    (tmp_path / "legacy.jpg").write_bytes(b"legacy")
    saved = repository.save(
        "new.jpg",
        b"new",
        datetime(2026, 12, 2, tzinfo=UTC),
    )

    images = repository.list_images(0, 10)

    assert {image.relative_path for image in images} == {
        "legacy.jpg",
        "2026/12/02/new.jpg",
    }
    assert repository.read("legacy.jpg") == b"legacy"
    assert repository.read(saved.relative_path) == b"new"


def test_lists_images_filtered_by_camera_without_hiding_legacy_images(
    tmp_path: Path,
) -> None:
    repository = FileSystemImageRepository(tmp_path)
    captured_at = datetime(2026, 12, 2, tzinfo=UTC)
    for camera_id in ("front", "side"):
        repository.save(
            f"celular_detectado_{camera_id}_capture.jpg",
            camera_id.encode(),
            captured_at,
            camera_id=camera_id,
        )
    repository.save("legacy.jpg", b"legacy", captured_at)

    all_images = repository.list_images(0, 10)
    filtered = repository.list_images(0, 10, camera_id="front")

    assert {image.camera_id for image in all_images} == {None, "front", "side"}
    assert [image.name for image in filtered] == [
        "celular_detectado_front_capture.jpg"
    ]


def test_camera_filter_rejects_invalid_id(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)

    with pytest.raises(ValueError, match="ID de câmera"):
        repository.list_images(0, 10, camera_id="../outside")
