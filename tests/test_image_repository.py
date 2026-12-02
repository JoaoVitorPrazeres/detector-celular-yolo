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
    assert newer.captured_at == newer_time
    assert repository.read("newer.png") == b"newer"
    assert [image.name for image in repository.list_images(0, 1)] == ["newer.png"]
    assert repository.list_images(1, 1)[0].name == "older.jpg"


@pytest.mark.parametrize(
    "name",
    [
        "../outside.jpg",
        "..\\outside.jpg",
        "/tmp/outside.jpg",
        "nested/image.jpg",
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
