import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from app.api.application import create_app
from app.api.runtime import ApiRuntime
from app.core.config import CameraConfig, Settings
from app.domain.entities import DetectionStatus
from app.infrastructure.camera_config_repository import CameraConfigRepository
from app.infrastructure.auth_session import (
    create_session_token,
    load_or_create_session_secret,
    read_session_token,
)
from app.domain.interfaces import ImageRepository
from app.infrastructure.image_repository import FileSystemImageRepository
from app.services.camera_manager import CameraManager, ManagedCamera
from app.services.detection_service import DetectionService
from app.services.frame_publisher import FramePublisher


class FakeDetectionService:
    def __init__(self) -> None:
        self.running = False
        self.error: str | None = None
        self.stop_calls = 0

    def start(self) -> bool:
        if self.running:
            return False
        self.running = True
        return True

    def stop(self) -> bool:
        self.stop_calls += 1
        was_running = self.running
        self.running = False
        return was_running

    def status(self) -> DetectionStatus:
        return DetectionStatus(
            running=self.running,
            fps=12.5,
            last_detection_at=datetime(2026, 1, 2, tzinfo=UTC),
            error=self.error,
        )


class FailingStartService(FakeDetectionService):
    def start(self) -> bool:
        raise RuntimeError("camera unavailable")


@pytest.fixture
def api_client(tmp_path: Path) -> Iterator[tuple[TestClient, FakeDetectionService]]:
    service = FakeDetectionService()
    publisher = FramePublisher()
    repository = FileSystemImageRepository(tmp_path)
    runtime = ApiRuntime(
        cast(DetectionService, service),
        cast(ImageRepository, repository),
        publisher,
    )
    app = create_app(
        Settings(
            auth_username="operator",
            auth_password="correct horse",
            image_directory=tmp_path,
        ),
        runtime_factory=lambda settings, logger: runtime,
    )
    with TestClient(app) as client:
        client.auth = ("operator", "correct horse")
        yield client, service


@pytest.fixture
def multi_camera_client(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, list[FakeDetectionService]]]:
    services = [FakeDetectionService(), FakeDetectionService()]
    publishers = [FramePublisher(), FramePublisher()]
    configs = [
        CameraConfig(id="front", name="Entrada frontal", source="0"),
        CameraConfig(id="side", name="Entrada lateral", source="rtsp://user:pass@camera"),
    ]
    cameras = [
        ManagedCamera(
            config,
            cast(DetectionService, service),
            publisher,
        )
        for config, service, publisher in zip(configs, services, publishers)
    ]
    manager = CameraManager(cameras)
    repository = FileSystemImageRepository(tmp_path)
    runtime = ApiRuntime(
        cast(DetectionService, services[0]),
        cast(ImageRepository, repository),
        publishers[0],
        manager,
    )
    app = create_app(
        Settings(
            auth_username="operator",
            auth_password="correct horse",
            cameras=configs,
            image_directory=tmp_path,
        ),
        runtime_factory=lambda settings, logger: runtime,
    )
    with TestClient(app) as client:
        client.auth = ("operator", "correct horse")
        yield client, services


@pytest.fixture
def camera_admin_client(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, ApiRuntime, CameraConfigRepository]]:
    config = CameraConfig(id="configured", name="Configured", source="0")
    service = FakeDetectionService()
    publisher = FramePublisher()
    managed_camera = ManagedCamera(
        config,
        cast(DetectionService, service),
        publisher,
    )
    manager = CameraManager([managed_camera])
    camera_repository = CameraConfigRepository(tmp_path / "cameras.json")

    def create_camera(camera_config: CameraConfig) -> ManagedCamera:
        return ManagedCamera(
            camera_config,
            cast(DetectionService, FakeDetectionService()),
            FramePublisher(),
        )

    runtime = ApiRuntime(
        cast(DetectionService, service),
        cast(ImageRepository, FileSystemImageRepository(tmp_path / "images")),
        publisher,
        manager,
        create_camera,
        camera_repository,
    )
    app = create_app(
        Settings(
            auth_username="operator",
            auth_password="correct horse",
            camera_config_path=tmp_path / "cameras.json",
        ),
        runtime_factory=lambda settings, logger: runtime,
    )
    with TestClient(app) as client:
        client.auth = ("operator", "correct horse")
        yield client, runtime, camera_repository


def test_image_directory_can_be_read_and_updated(camera_admin_client: tuple[TestClient, ApiRuntime, CameraConfigRepository], tmp_path: Path) -> None:
    client, runtime, _ = camera_admin_client

    initial = client.get("/api/settings/images")
    assert initial.status_code == 200

    target = tmp_path / "selected-captures"
    response = client.patch("/api/settings/images", json={"directory": str(target)})

    assert response.status_code == 200
    assert response.json() == {"directory": str(target.resolve())}
    assert runtime.image_directory() == target.resolve()
    assert target.is_dir()


def test_image_directory_cannot_change_while_camera_is_running(camera_admin_client: tuple[TestClient, ApiRuntime, CameraConfigRepository], tmp_path: Path) -> None:
    client, runtime, _ = camera_admin_client
    runtime.start_camera("configured")

    response = client.patch(
        "/api/settings/images",
        json={"directory": str(tmp_path / "other-captures")},
    )

    assert response.status_code == 409
    assert "Pare todas as câmeras" in response.json()["detail"]


def test_routes_require_basic_auth(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        response = client.get("/api/status")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Basic"


def test_dashboard_and_static_assets_are_served_with_authentication(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, _ = api_client

    dashboard = client.get("/")
    static_dashboard = client.get("/static/index.html")
    stylesheet = client.get("/static/app.css")
    script = client.get("/static/app.js")
    login_script = client.get("/static/login.js")
    unknown_asset = client.get("/static/unknown.js")

    assert dashboard.status_code == 200
    assert static_dashboard.status_code == 200
    assert 'id="camera-grid"' in static_dashboard.text
    assert "Sentinela" in dashboard.text
    assert 'id="camera-grid"' in dashboard.text
    assert 'id="filter-camera"' in dashboard.text
    assert stylesheet.status_code == 200
    assert "prefers-reduced-motion" in stylesheet.text
    assert script.status_code == 200
    assert login_script.status_code == 200
    assert "/api/auth/login" in login_script.text
    assert "/api/cameras" in script.text
    assert "refreshGallery" in script.text
    assert 'id="camera-form"' in dashboard.text
    assert 'id="logout-button"' in dashboard.text
    assert 'id="camera-source-type"' in dashboard.text
    assert 'id="camera-id"' not in dashboard.text
    assert (
        'elements.addCameraOpen.addEventListener("click", () => openCameraForm());'
        in script.text
    )
    assert "/api/cameras" in script.text
    assert unknown_asset.status_code == 404


def test_dashboard_requires_basic_auth(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        response = client.get("/")
        static_dashboard = client.get("/static/index.html")
        login_page = client.get("/login")

    assert response.status_code == 200
    assert 'id="login-form"' in response.text
    assert static_dashboard.status_code == 200
    assert 'id="login-form"' in static_dashboard.text
    assert login_page.status_code == 200
    assert 'id="login-form"' in login_page.text


def test_routes_reject_invalid_basic_auth(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, _ = api_client

    response = client.get("/api/status", auth=("operator", "wrong"))

    assert response.status_code == 401


def test_application_allows_first_run_account_setup(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(
            _env_file=None,
            auth_config_path=tmp_path / "auth.json",
        ),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        setup_page = client.get("/")
        setup_script = client.get("/static/setup.js")
        setup_status = client.get("/api/auth/setup-status")
        protected_status = client.get("/api/status")

    assert setup_page.status_code == 200
    assert setup_page.headers["cache-control"] == "no-store"
    assert 'id="setup-form"' in setup_page.text
    assert setup_script.status_code == 200
    assert "/api/auth/setup" in setup_script.text
    assert setup_status.json() == {"setup_required": True}
    assert protected_status.status_code == 401
    assert protected_status.headers["www-authenticate"] == "Basic"


def test_first_run_setup_persists_hashed_credentials_and_is_one_time(
    tmp_path: Path,
) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path / "images"),
        FramePublisher(),
    )
    auth_path = tmp_path / "auth.json"
    app = create_app(
        Settings(
            _env_file=None,
            auth_config_path=auth_path,
            image_directory=tmp_path / "images",
        ),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        created = client.post(
            "/api/auth/setup",
            json={
                "username": "  operator  ",
                "password": "a-strong-password",
            },
        )
        replay = client.post(
            "/api/auth/setup",
            json={"username": "another", "password": "another-strong-password"},
        )
        unauthenticated = client.get("/")
        authenticated = client.get(
            "/api/status",
            auth=("operator", "a-strong-password"),
        )

    stored = auth_path.read_text(encoding="utf-8")
    assert created.status_code == 201
    assert "httponly" in created.headers["set-cookie"].lower()
    assert "samesite=lax" in created.headers["set-cookie"].lower()
    assert replay.status_code == 409
    assert unauthenticated.status_code == 200
    assert 'id="camera-grid"' in unauthenticated.text
    assert authenticated.status_code == 200
    assert "a-strong-password" not in stored
    assert '"username": "operator"' in stored
    assert auth_path.stat().st_mode & 0o777 == 0o600

    restarted_app = create_app(
        Settings(
            _env_file=None,
            auth_config_path=auth_path,
            image_directory=tmp_path / "images",
        ),
        runtime_factory=lambda settings, logger: runtime,
    )
    with TestClient(restarted_app) as restarted_client:
        after_restart = restarted_client.get(
            "/api/status",
            auth=("operator", "a-strong-password"),
        )

    assert after_restart.status_code == 200


def test_login_creates_session_and_logout_clears_it(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path / "images"),
        FramePublisher(),
    )
    settings = Settings(
        _env_file=None,
        auth_username="operator",
        auth_password="correct horse",
        auth_config_path=tmp_path / "auth.json",
        auth_session_secret_path=tmp_path / "session-secret",
        image_directory=tmp_path / "images",
    )
    app = create_app(settings, runtime_factory=lambda config, logger: runtime)

    with TestClient(app) as client:
        login_page = client.get("/login")
        invalid_login = client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "wrong"},
        )
        login = client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "correct horse"},
        )
        dashboard = client.get("/static/index.html")
        protected_status = client.get("/api/status")
        session_cookie = client.cookies.get("sentinela_session")
        logout = client.post("/api/auth/logout")
        after_logout = client.get("/api/status")

    assert login_page.status_code == 200
    assert invalid_login.status_code == 401
    assert login.status_code == 204
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=lax" in login.headers["set-cookie"].lower()
    assert dashboard.status_code == 200
    assert protected_status.status_code == 200
    assert logout.status_code == 204
    assert after_logout.status_code == 401
    assert session_cookie is not None

    restarted_app = create_app(
        settings,
        runtime_factory=lambda config, logger: runtime,
    )
    with TestClient(restarted_app) as restarted_client:
        restarted_client.cookies.set("sentinela_session", session_cookie)
        after_restart = restarted_client.get("/api/status")

    assert after_restart.status_code == 200


def test_session_tokens_use_persistent_secret_and_reject_tampering(
    tmp_path: Path,
) -> None:
    secret_path = tmp_path / "session-secret"
    secret = load_or_create_session_secret(secret_path)
    token = create_session_token("operator", secret)
    altered_token = f"{token[:-1]}{'A' if token[-1] != 'A' else 'B'}"

    assert load_or_create_session_secret(secret_path) == secret
    assert secret_path.stat().st_mode & 0o777 == 0o600
    assert read_session_token(token, secret) == "operator"
    assert read_session_token(altered_token, secret) is None


def test_first_run_setup_rejects_weak_password(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(_env_file=None, auth_config_path=tmp_path / "auth.json"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/auth/setup",
            json={"username": "operator", "password": "too-short"},
        )

    assert response.status_code == 422


def test_generated_docs_are_disabled(tmp_path: Path) -> None:
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app, raise_server_exceptions=False) as client:
        client.auth = ("operator", "secret")
        response = client.get("/docs")

    assert response.status_code == 404


def test_status_endpoint_returns_detection_state(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, _ = api_client

    response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json() == {
        "running": False,
        "fps": 12.5,
        "last_detection_at": "2026-01-02T00:00:00Z",
        "error": None,
    }


def test_camera_list_returns_status_without_exposing_source_urls(
    multi_camera_client: tuple[TestClient, list[FakeDetectionService]],
) -> None:
    client, _ = multi_camera_client

    response = client.get("/api/cameras")

    assert response.status_code == 200
    cameras = response.json()
    assert [(camera["id"], camera["name"]) for camera in cameras] == [
        ("front", "Entrada frontal"),
        ("side", "Entrada lateral"),
    ]
    assert all(camera["running"] is False for camera in cameras)
    assert all(camera["editable"] is False for camera in cameras)
    assert "source" not in cameras[0]
    assert "user" not in repr(cameras)
    assert "pass" not in repr(cameras)


def test_camera_status_redacts_rtsp_credentials(
    multi_camera_client: tuple[TestClient, list[FakeDetectionService]],
) -> None:
    client, services = multi_camera_client
    services[0].error = "Failed at rtsp://operator:secret@camera.local/live"

    response = client.get("/api/cameras/front/status")

    assert response.status_code == 200
    assert "operator" not in response.text
    assert "secret" not in response.text
    assert "rtsp://[REDACTED]@camera.local/live" in response.text


def test_camera_controls_and_video_are_independent(
    multi_camera_client: tuple[TestClient, list[FakeDetectionService]],
) -> None:
    client, services = multi_camera_client
    runtime = client.app.state.runtime
    front_publisher = runtime.camera_manager.get_camera("front").frame_publisher
    front_publisher.publish(b"front-jpeg")

    started = client.post("/api/cameras/front/start")
    front_status = client.get("/api/cameras/front/status")
    side_status = client.get("/api/cameras/side/status")
    stopped = client.post("/api/cameras/front/stop")
    with client.stream("GET", "/api/cameras/front/video") as response:
        first_chunk = next(response.iter_raw())

    assert started.json() == {"running": True, "changed": True}
    assert front_status.json()["running"] is True
    assert side_status.json()["running"] is False
    assert stopped.json() == {"running": False, "changed": True}
    assert services[0].running is False
    assert services[1].running is False
    assert response.status_code == 200
    assert b"front-jpeg" in first_chunk


def test_unknown_camera_routes_return_404(
    multi_camera_client: tuple[TestClient, list[FakeDetectionService]],
) -> None:
    client, _ = multi_camera_client
    responses = [
        client.get("/api/cameras/missing/status"),
        client.post("/api/cameras/missing/start"),
        client.post("/api/cameras/missing/stop"),
        client.get("/api/cameras/missing/video"),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404, 404]


def test_camera_routes_require_basic_auth(
    multi_camera_client: tuple[TestClient, list[FakeDetectionService]],
) -> None:
    client, _ = multi_camera_client
    client.auth = None
    responses = [
        client.get("/api/cameras"),
        client.get("/api/cameras/front/status"),
        client.post("/api/cameras/front/start"),
        client.post("/api/cameras/front/stop"),
        client.get("/api/cameras/front/video"),
    ]

    assert [response.status_code for response in responses] == [
        401,
        401,
        401,
        401,
        401,
    ]


def test_add_camera_registers_and_persists_usb_camera(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": "usb-front",
            "name": "USB frontal",
            "source_type": "usb",
            "usb_index": 2,
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": "usb-front",
        "name": "USB frontal",
        "running": False,
        "fps": 12.5,
        "last_detection_at": "2026-01-02T00:00:00Z",
        "error": None,
        "editable": True,
    }
    assert runtime.camera_manager.get_camera("usb-front").config.source == "2"
    assert camera_repository.load() == (
        CameraConfig(id="usb-front", name="USB frontal", source="2"),
    )
    started = client.post("/api/cameras/usb-front/start")

    assert started.status_code == 200
    assert started.json() == {"running": True, "changed": True}


def test_add_camera_generates_unique_incremental_ids(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    legacy_manual_id = client.post(
        "/api/cameras",
        json={
            "id": "camera-1",
            "name": "Legacy camera",
            "source_type": "usb",
            "usb_index": 0,
        },
    )
    payload = {
        "name": "USB camera",
        "source_type": "usb",
        "usb_index": 0,
    }

    first = client.post("/api/cameras", json=payload)
    second = client.post("/api/cameras", json=payload)

    assert legacy_manual_id.status_code == 201
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == "camera-2"
    assert second.json()["id"] == "camera-3"
    assert [camera.id for camera in camera_repository.load()] == [
        "camera-1",
        "camera-2",
        "camera-3",
    ]
    assert [camera.config.id for camera in runtime.camera_manager.list_cameras()] == [
        "configured",
        "camera-1",
        "camera-2",
        "camera-3",
    ]


def test_add_camera_persists_rtsp_source_without_exposing_credentials(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": "network",
            "name": "Network camera",
            "source_type": "rtsp",
            "rtsp_url": "rtsp://operator:very-secret@camera.local:554/live",
        },
    )

    assert response.status_code == 201
    assert "operator" not in response.text
    assert "very-secret" not in response.text
    assert runtime.camera_manager.get_camera("network").config.source == (
        "rtsp://operator:very-secret@camera.local:554/live"
    )
    assert camera_repository.load()[0].source.startswith("rtsp://operator:")
    listed = client.get("/api/cameras")

    assert listed.status_code == 200
    assert "operator" not in listed.text
    assert "very-secret" not in listed.text


@pytest.mark.parametrize(
    ("source_type", "stream_url"),
    [
        ("http", "http://operator:very-secret@camera.local:8080/video"),
        ("https", "https://operator:very-secret@camera.local:8443/video"),
    ],
)
def test_add_camera_persists_http_stream_without_exposing_credentials(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
    source_type: str,
    stream_url: str,
) -> None:
    client, runtime, camera_repository = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": f"network-{source_type}",
            "name": f"{source_type.upper()} camera",
            "source_type": source_type,
            "stream_url": stream_url,
        },
    )

    assert response.status_code == 201
    assert "operator" not in response.text
    assert "very-secret" not in response.text
    assert (
        runtime.camera_manager.get_camera(f"network-{source_type}").config.source
        == stream_url
    )
    assert camera_repository.load()[0].source == stream_url


def test_add_camera_rejects_mismatched_http_scheme_without_echoing_credentials(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, camera_repository = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": "network-http",
            "name": "HTTP camera",
            "source_type": "http",
            "stream_url": "https://operator:very-secret@camera.local/video",
        },
    )

    assert response.status_code == 422
    assert "operator" not in response.text
    assert "very-secret" not in response.text
    assert camera_repository.load() == ()


def test_add_camera_rejects_duplicate_ids(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, camera_repository = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": "configured",
            "name": "Duplicate",
            "source_type": "usb",
            "usb_index": 0,
        },
    )

    assert response.status_code == 409
    assert camera_repository.load() == ()


def test_add_camera_validation_does_not_echo_rtsp_credentials(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, _ = camera_admin_client

    response = client.post(
        "/api/cameras",
        json={
            "id": "bad/id",
            "name": "Invalid source",
            "source_type": "rtsp",
            "rtsp_url": "http://operator:very-secret@camera.local/live",
        },
    )

    assert response.status_code == 422
    assert "operator" not in response.text
    assert "very-secret" not in response.text
    assert "input" not in response.text


def test_add_camera_requires_authentication(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, _ = camera_admin_client
    client.auth = None

    response = client.post(
        "/api/cameras",
        json={
            "id": "usb-front",
            "name": "USB frontal",
            "source_type": "usb",
            "usb_index": 0,
        },
    )

    assert response.status_code == 401


def test_update_camera_changes_rtsp_source_without_exposing_credentials(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    added = client.post(
        "/api/cameras",
        json={
            "id": "network",
            "name": "Network camera",
            "source_type": "usb",
            "usb_index": 1,
        },
    )

    response = client.patch(
        "/api/cameras/network",
        json={
            "name": "Warehouse",
            "source_type": "rtsp",
            "rtsp_url": "rtsp://operator:very-secret@camera.local/live",
        },
    )

    assert added.status_code == 201
    assert response.status_code == 200
    assert response.json()["name"] == "Warehouse"
    assert response.json()["editable"] is True
    assert "operator" not in response.text
    assert "very-secret" not in response.text
    assert (
        runtime.camera_manager.get_camera("network").config.source
        == "rtsp://operator:very-secret@camera.local/live"
    )
    assert camera_repository.load()[0].source == (
        "rtsp://operator:very-secret@camera.local/live"
    )


def test_update_camera_preserves_connection_when_source_is_omitted(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    client.post(
        "/api/cameras",
        json={
            "id": "network",
            "name": "Network camera",
            "source_type": "rtsp",
            "rtsp_url": "rtsp://operator:secret@camera.local/live",
        },
    )

    response = client.patch(
        "/api/cameras/network",
        json={"name": "Renamed camera"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed camera"
    assert "secret" not in response.text
    assert runtime.camera_manager.get_camera("network").config.source == (
        "rtsp://operator:secret@camera.local/live"
    )
    assert camera_repository.load()[0].name == "Renamed camera"


def test_update_camera_changes_usb_index(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    client.post(
        "/api/cameras",
        json={
            "id": "usb-front",
            "name": "USB frontal",
            "source_type": "usb",
            "usb_index": 0,
        },
    )

    response = client.patch(
        "/api/cameras/usb-front",
        json={"name": "USB frontal", "source_type": "usb", "usb_index": 2},
    )

    assert response.status_code == 200
    assert runtime.camera_manager.get_camera("usb-front").config.source == "2"
    assert camera_repository.load()[0].source == "2"


def test_update_and_remove_reject_environment_cameras(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client

    update = client.patch(
        "/api/cameras/configured",
        json={"name": "Changed"},
    )
    remove = client.delete("/api/cameras/configured")

    assert update.status_code == 409
    assert remove.status_code == 409
    assert runtime.camera_manager.get_camera("configured") is not None
    assert camera_repository.load() == ()


def test_update_and_remove_require_camera_to_be_stopped(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    client.post(
        "/api/cameras",
        json={
            "id": "usb-front",
            "name": "USB frontal",
            "source_type": "usb",
            "usb_index": 0,
        },
    )
    client.post("/api/cameras/usb-front/start")

    update = client.patch(
        "/api/cameras/usb-front",
        json={"name": "Updated"},
    )
    remove = client.delete("/api/cameras/usb-front")

    assert update.status_code == 409
    assert remove.status_code == 409
    assert runtime.camera_manager.get_camera("usb-front") is not None
    assert camera_repository.load()[0].name == "USB frontal"


def test_remove_camera_deletes_runtime_and_persistent_configuration(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, runtime, camera_repository = camera_admin_client
    client.post(
        "/api/cameras",
        json={
            "id": "usb-front",
            "name": "USB frontal",
            "source_type": "usb",
            "usb_index": 0,
        },
    )

    response = client.delete("/api/cameras/usb-front")

    assert response.status_code == 204
    assert runtime.camera_manager.get_camera("usb-front") is None
    assert camera_repository.load() == ()
    assert client.get("/api/cameras/usb-front/status").status_code == 404


def test_update_and_remove_unknown_camera_return_404(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, _ = camera_admin_client

    update = client.patch("/api/cameras/missing", json={"name": "Missing"})
    remove = client.delete("/api/cameras/missing")

    assert update.status_code == 404
    assert remove.status_code == 404


def test_update_and_remove_camera_require_authentication(
    camera_admin_client: tuple[
        TestClient, ApiRuntime, CameraConfigRepository
    ],
) -> None:
    client, _, _ = camera_admin_client
    client.auth = None

    update = client.patch("/api/cameras/configured", json={"name": "Changed"})
    remove = client.delete("/api/cameras/configured")

    assert update.status_code == 401
    assert remove.status_code == 401


def test_start_and_stop_endpoints_are_idempotent(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, service = api_client

    first_start = client.post("/api/iniciar")
    second_start = client.post("/api/iniciar")
    first_stop = client.post("/api/parar")
    second_stop = client.post("/api/parar")

    assert first_start.json() == {"running": True, "changed": True}
    assert second_start.json() == {"running": True, "changed": False}
    assert first_stop.json() == {"running": False, "changed": True}
    assert second_stop.json() == {"running": False, "changed": False}
    assert service.stop_calls == 2


def test_start_endpoint_reports_camera_failure(
    tmp_path: Path,
) -> None:
    service = FailingStartService()
    runtime = ApiRuntime(
        cast(DetectionService, service),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        response = client.post("/api/iniciar")

    assert response.status_code == 503
    assert response.json() == {"detail": "camera unavailable"}


def test_image_listing_and_serving(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)
    saved = repository.save(
        "capture.jpg", b"jpeg-bytes", datetime(2026, 1, 1, tzinfo=UTC)
    )
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        cast(ImageRepository, repository),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        listing = client.get("/api/imagens?offset=0&limit=5")
        image = client.get(f"/imagens/{saved.relative_path}")
        missing = client.get("/imagens/missing.jpg")

    assert listing.status_code == 200
    assert listing.json()["items"][0]["name"] == "capture.jpg"
    assert listing.json()["items"][0]["path"] == "2026/01/01/capture.jpg"
    assert listing.json()["items"][0]["size_bytes"] == 10
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content == b"jpeg-bytes"
    assert missing.status_code == 404


def test_image_endpoint_rejects_traversal(tmp_path: Path) -> None:
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"not for serving")
    repository = FileSystemImageRepository(tmp_path / "images")
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        repository,
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        response = client.get("/imagens/..", follow_redirects=False)
        encoded_response = client.get("/imagens/%2e%2e%2Fsecret.jpg")

    assert response.status_code in {200, 307, 400, 404}
    assert response.content != b"not for serving"
    assert encoded_response.status_code in {400, 404}


def test_gallery_rejects_invalid_pagination(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, _ = api_client

    response = client.get("/api/imagens?offset=-1")

    assert response.status_code == 422


def test_gallery_filters_by_datetime_range(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)
    selected = repository.save(
        "selected.jpg",
        b"selected",
        datetime(2026, 1, 2, 12, tzinfo=UTC),
    )
    excluded = repository.save(
        "excluded.jpg",
        b"excluded",
        datetime(2026, 1, 3, 12, tzinfo=UTC),
    )
    for image in (selected, excluded):
        timestamp = image.captured_at.timestamp()
        os.utime(tmp_path / image.relative_path, (timestamp, timestamp))

    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        cast(ImageRepository, repository),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        response = client.get(
            "/api/imagens",
            params={
                "start": "2026-01-02T00:00:00Z",
                "end": "2026-01-03T00:00:00Z",
            },
        )
        invalid_range = client.get(
            "/api/imagens",
            params={
                "start": "2026-01-03T00:00:00Z",
                "end": "2026-01-02T00:00:00Z",
            },
        )

    assert response.status_code == 200
    assert [image["name"] for image in response.json()["items"]] == ["selected.jpg"]
    assert invalid_range.status_code == 422


def test_gallery_filters_by_camera_id(tmp_path: Path) -> None:
    repository = FileSystemImageRepository(tmp_path)
    captured_at = datetime(2026, 1, 2, tzinfo=UTC)
    repository.save(
        "celular_detectado_front_capture.jpg",
        b"front",
        captured_at,
        camera_id="front",
    )
    repository.save(
        "celular_detectado_side_capture.jpg",
        b"side",
        captured_at,
        camera_id="side",
    )
    repository.save("legacy.jpg", b"legacy", captured_at)
    runtime = ApiRuntime(
        cast(DetectionService, FakeDetectionService()),
        cast(ImageRepository, repository),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        response = client.get("/api/imagens?camera_id=front")
        invalid_id = client.get("/api/imagens?camera_id=../front")

    assert response.status_code == 200
    assert [item["camera_id"] for item in response.json()["items"]] == ["front"]
    assert [
        item["name"] for item in response.json()["items"]
    ] == ["celular_detectado_front_capture.jpg"]
    image_path = response.json()["items"][0]["path"]
    assert image_path == (
        "front/2026/01/02/celular_detectado_front_capture.jpg"
    )
    served_image = client.get(f"/imagens/{image_path}")
    assert served_image.status_code == 200
    assert served_image.content == b"front"
    assert invalid_id.status_code == 422


def test_video_endpoint_streams_published_mjpeg_frame(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, _ = api_client
    runtime = client.app.state.runtime
    runtime.frame_publisher.publish(b"fake-jpeg")

    with client.stream("GET", "/video") as response:
        first_chunk = next(response.iter_raw())

    assert response.status_code == 200
    assert "multipart/x-mixed-replace" in response.headers["content-type"]
    assert b"--frame\r\n" in first_chunk
    assert b"Content-Type: image/jpeg" in first_chunk
    assert b"fake-jpeg" in first_chunk


def test_lifespan_stops_detection_service(tmp_path: Path) -> None:
    service = FakeDetectionService()
    runtime = ApiRuntime(
        cast(DetectionService, service),
        FileSystemImageRepository(tmp_path),
        FramePublisher(),
    )
    app = create_app(
        Settings(auth_username="operator", auth_password="secret"),
        runtime_factory=lambda settings, logger: runtime,
    )

    with TestClient(app) as client:
        client.auth = ("operator", "secret")
        assert service.stop_calls == 0

    assert service.stop_calls == 1


def test_status_includes_worker_error(
    api_client: tuple[TestClient, FakeDetectionService],
) -> None:
    client, service = api_client
    service.error = "inference failed"

    response = client.get("/api/status")

    assert response.json()["error"] == "inference failed"
