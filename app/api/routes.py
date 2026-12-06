import asyncio
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.security import HTTPBasicCredentials

from app.api.dependencies import (
    AuthenticatedUser,
    RuntimeDependency,
    authenticate,
    basic_auth,
    is_auth_configured,
    verify_credentials,
)
from app.api.runtime import (
    ApiRuntime,
    CameraActiveError,
    CameraNotEditableError,
)
from app.api.schemas import (
    AddCameraRequest,
    AuthLoginRequest,
    AuthSetupRequest,
    AuthSetupStatusResponse,
    CameraStatusResponse,
    DetectionActionResponse,
    DetectionStatusResponse,
    ErrorResponse,
    ImageDirectoryResponse,
    ImageItem,
    ImagePage,
    UpdateCameraRequest,
    UpdateImageDirectoryRequest,
)
from app.core.config import CameraConfig
from app.core.logging import redact_sensitive_urls
from app.domain.entities import DetectionStatus
from app.infrastructure.auth_repository import AuthCredentialRepository
from app.infrastructure.auth_session import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_token,
    read_session_token,
)
from app.services.camera_manager import DuplicateCameraError, ManagedCamera
from app.services.frame_publisher import FramePublisher

router = APIRouter()
_STATIC_DIRECTORY = Path(__file__).resolve().parents[1] / "static"


def _configured_cameras(
    runtime: ApiRuntime,
    request: Request,
) -> Sequence[ManagedCamera]:
    if runtime.camera_manager is not None:
        return runtime.camera_manager.list_cameras()
    camera_config = request.app.state.settings.configured_cameras[0]
    return (
        ManagedCamera(
            camera_config,
            runtime.service,
            runtime.frame_publisher,
        ),
    )


def _get_camera(
    runtime: ApiRuntime,
    request: Request,
    camera_id: str,
) -> ManagedCamera | None:
    if runtime.camera_manager is not None:
        return runtime.camera_manager.get_camera(camera_id)
    camera_config: CameraConfig = request.app.state.settings.configured_cameras[0]
    if camera_id != camera_config.id:
        return None
    return ManagedCamera(camera_config, runtime.service, runtime.frame_publisher)


def _require_camera(
    runtime: ApiRuntime,
    request: Request,
    camera_id: str,
) -> ManagedCamera:
    camera = _get_camera(runtime, request, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Câmera não encontrada.",
        )
    return camera


def _status_response(
    camera: ManagedCamera,
    runtime: ApiRuntime,
) -> CameraStatusResponse:
    current: DetectionStatus = camera.service.status()
    return CameraStatusResponse(
        id=camera.config.id,
        name=camera.config.name,
        running=current.running,
        fps=current.fps,
        last_detection_at=current.last_detection_at,
        error=redact_sensitive_urls(current.error),
        editable=runtime.is_dashboard_camera(camera.config.id),
    )


def _default_camera(runtime: ApiRuntime, request: Request) -> ManagedCamera:
    default_id = request.app.state.settings.configured_cameras[0].id
    return _require_camera(runtime, request, default_id)


@router.get("/", include_in_schema=False)
def home(
    request: Request,
    credentials: Annotated[
        HTTPBasicCredentials | None, Depends(basic_auth)
    ],
) -> Response:
    if not is_auth_configured(request):
        return FileResponse(
            _STATIC_DIRECTORY / "setup.html",
            headers={"Cache-Control": "no-store"},
        )
    if _has_session(request):
        return FileResponse(_STATIC_DIRECTORY / "index.html")
    if credentials is not None:
        authenticate(credentials, request)
        return FileResponse(_STATIC_DIRECTORY / "index.html")
    return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/login", include_in_schema=False)
def login_page(request: Request) -> Response:
    if not is_auth_configured(request):
        return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    if _has_session(request):
        return RedirectResponse(
            "/static/index.html",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return FileResponse(
        _STATIC_DIRECTORY / "login.html",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/static/{filename}", include_in_schema=False)
def static_asset(
    filename: str,
    request: Request,
    credentials: Annotated[
        HTTPBasicCredentials | None, Depends(basic_auth)
    ],
) -> Response:
    if filename == "index.html":
        if not is_auth_configured(request):
            return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
        if not _has_session(request):
            if credentials is None:
                return RedirectResponse(
                    "/login",
                    status_code=status.HTTP_303_SEE_OTHER,
                )
            authenticate(credentials, request)
        return FileResponse(_STATIC_DIRECTORY / filename)
    if filename == "login.html":
        return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
    if filename not in {"app.css", "app.js", "login.js", "setup.js"}:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Arquivo estático não encontrado.",
        )
    return FileResponse(_STATIC_DIRECTORY / filename)


def _has_session(request: Request) -> bool:
    return read_session_token(
        request.cookies.get(SESSION_COOKIE_NAME),
        request.app.state.session_secret,
    ) is not None


def _set_session_cookie(response: Response, request: Request, username: str) -> None:
    token = create_session_token(username, request.app.state.session_secret)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/",
    )


@router.post("/api/auth/login", status_code=status.HTTP_204_NO_CONTENT)
def login(
    login_request: AuthLoginRequest,
    request: Request,
) -> Response:
    if not is_auth_configured(request):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Crie as credenciais iniciais antes de entrar.",
        )
    if not verify_credentials(
        login_request.username,
        login_request.password,
        request,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha incorretos.",
        )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _set_session_cookie(response, request, login_request.username)
    return response


@router.post(
    "/api/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}},
)
def logout(request: Request, _user: AuthenticatedUser) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/",
    )
    return response


@router.get(
    "/api/auth/setup-status",
    response_model=AuthSetupStatusResponse,
)
def auth_setup_status(request: Request) -> AuthSetupStatusResponse:
    return AuthSetupStatusResponse(setup_required=not is_auth_configured(request))


@router.post(
    "/api/auth/setup",
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def setup_authentication(
    setup: AuthSetupRequest,
    request: Request,
) -> Response:
    if is_auth_configured(request):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O usuário inicial já foi configurado.",
        )
    repository: AuthCredentialRepository = request.app.state.auth_repository
    if not repository.create(setup.username, setup.password):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O usuário inicial já foi configurado.",
        )
    response = Response(status_code=status.HTTP_201_CREATED)
    _set_session_cookie(response, request, setup.username)
    return response


@router.get(
    "/api/cameras",
    response_model=list[CameraStatusResponse],
    responses={401: {"model": ErrorResponse}},
)
def list_cameras(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> list[CameraStatusResponse]:
    return [
        _status_response(camera, runtime)
        for camera in _configured_cameras(runtime, request)
    ]


@router.post(
    "/api/cameras",
    response_model=CameraStatusResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def add_camera(
    camera_request: AddCameraRequest,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> CameraStatusResponse:
    try:
        camera = (
            runtime.add_camera(camera_request.to_camera_config())
            if camera_request.id is not None
            else runtime.add_camera_with_generated_id(
                camera_request.name,
                camera_request.source(),
            )
        )
    except DuplicateCameraError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    return _status_response(camera, runtime)


@router.patch(
    "/api/cameras/{camera_id}",
    response_model=CameraStatusResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def update_camera(
    camera_id: str,
    camera_request: UpdateCameraRequest,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> CameraStatusResponse:
    current = _require_camera(runtime, request, camera_id)
    try:
        updated = runtime.update_camera(
            camera_request.to_camera_config(camera_id, current.config)
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Câmera não encontrada.",
        ) from error
    except CameraNotEditableError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except CameraActiveError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return _status_response(updated, runtime)


@router.delete(
    "/api/cameras/{camera_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def remove_camera(
    camera_id: str,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> Response:
    _require_camera(runtime, request, camera_id)
    try:
        runtime.remove_camera(camera_id)
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Câmera não encontrada.",
        ) from error
    except CameraNotEditableError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except CameraActiveError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/api/cameras/{camera_id}/start",
    response_model=DetectionActionResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def start_camera(
    camera_id: str,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> DetectionActionResponse:
    camera = _require_camera(runtime, request, camera_id)
    try:
        changed = (
            runtime.start_camera(camera_id)
            if runtime.camera_manager is not None
            else camera.service.start()
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Câmera não encontrada.",
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return DetectionActionResponse(running=True, changed=changed)


@router.post(
    "/api/cameras/{camera_id}/stop",
    response_model=DetectionActionResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def stop_camera(
    camera_id: str,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> DetectionActionResponse:
    camera = _require_camera(runtime, request, camera_id)
    try:
        changed = (
            runtime.stop_camera(camera_id)
            if runtime.camera_manager is not None
            else camera.service.stop()
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Câmera não encontrada.",
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return DetectionActionResponse(running=False, changed=changed)


@router.get(
    "/api/cameras/{camera_id}/status",
    response_model=CameraStatusResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def get_camera_status(
    camera_id: str,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> CameraStatusResponse:
    return _status_response(
        _require_camera(runtime, request, camera_id),
        runtime,
    )


@router.get(
    "/api/cameras/{camera_id}/video",
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def camera_video_stream(
    camera_id: str,
    request: Request,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> StreamingResponse:
    camera = _require_camera(runtime, request, camera_id)
    return _video_response(request, camera.frame_publisher)


@router.get(
    "/api/status",
    response_model=DetectionStatusResponse,
    responses={401: {"model": ErrorResponse}},
)
def get_status(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> DetectionStatusResponse:
    current = _default_camera(runtime, request).service.status()
    return DetectionStatusResponse(
        running=current.running,
        fps=current.fps,
        last_detection_at=current.last_detection_at,
        error=redact_sensitive_urls(current.error),
    )


@router.post(
    "/api/iniciar",
    response_model=DetectionActionResponse,
    responses={
        401: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def start_detection(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> DetectionActionResponse:
    camera = _default_camera(runtime, request)
    try:
        changed = camera.service.start()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return DetectionActionResponse(running=True, changed=changed)


@router.post(
    "/api/parar",
    response_model=DetectionActionResponse,
    responses={
        401: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def stop_detection(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    request: Request,
) -> DetectionActionResponse:
    camera = _default_camera(runtime, request)
    try:
        changed = camera.service.stop()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=redact_sensitive_urls(str(error)),
        ) from error
    return DetectionActionResponse(running=False, changed=changed)


@router.get(
    "/api/settings/images",
    response_model=ImageDirectoryResponse,
    responses={401: {"model": ErrorResponse}},
)
def get_image_directory(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> ImageDirectoryResponse:
    return ImageDirectoryResponse(directory=str(runtime.image_directory()))


@router.patch(
    "/api/settings/images",
    response_model=ImageDirectoryResponse,
    responses={
        401: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def update_image_directory(
    settings_request: UpdateImageDirectoryRequest,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> ImageDirectoryResponse:
    try:
        directory = runtime.set_image_directory(Path(settings_request.directory))
    except CameraActiveError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except (OSError, RuntimeError, ValueError) as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    return ImageDirectoryResponse(directory=str(directory))


@router.get(
    "/api/imagens",
    response_model=ImagePage,
    responses={401: {"model": ErrorResponse}},
)
def list_images(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=24, ge=1, le=100),
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    camera_id: Annotated[
        str | None,
        Query(min_length=1, pattern=r"^[A-Za-z0-9_-]+$"),
    ] = None,
) -> ImagePage:
    if start is not None and start.utcoffset() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A data inicial deve incluir o fuso horário.",
        )
    if end is not None and end.utcoffset() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A data final deve incluir o fuso horário.",
        )
    if start is not None and end is not None and start >= end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A data inicial deve ser anterior à data final.",
        )

    images = runtime.image_repository.list_images(
        offset,
        limit,
        start,
        end,
        camera_id=camera_id,
    )
    return ImagePage(
        items=[
            ImageItem(
                name=image.name,
                path=image.relative_path,
                captured_at=image.captured_at,
                size_bytes=image.size_bytes,
                camera_id=image.camera_id,
            )
            for image in images
        ],
        offset=offset,
        limit=limit,
    )


@router.get(
    "/imagens/{nome:path}",
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def get_image(
    nome: str,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> Response:
    try:
        image_data = runtime.image_repository.read(nome)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    if image_data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Imagem não encontrada.",
        )

    suffix = Path(nome).suffix.lower()
    media_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }[suffix]
    return Response(content=image_data, media_type=media_type)


async def _mjpeg_stream(
    request: Request,
    frame_publisher: FramePublisher,
) -> AsyncIterator[bytes]:
    version = 0
    while not await request.is_disconnected():
        published = await asyncio.to_thread(
            frame_publisher.wait_for_frame,
            after_version=version,
            timeout=0.5,
        )
        if published is None:
            continue

        version, frame = published
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
            + frame
            + b"\r\n"
        )


def _video_response(
    request: Request,
    frame_publisher: FramePublisher,
) -> StreamingResponse:
    return StreamingResponse(
        _mjpeg_stream(request, frame_publisher),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/video",
    responses={401: {"model": ErrorResponse}},
)
def video_stream(
    request: Request,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> StreamingResponse:
    camera = _default_camera(runtime, request)
    return _video_response(request, camera.frame_publisher)
