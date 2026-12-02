import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse

from app.api.dependencies import AuthenticatedUser, RuntimeDependency
from app.api.runtime import ApiRuntime
from app.api.schemas import (
    DetectionActionResponse,
    DetectionStatusResponse,
    ErrorResponse,
    ImageItem,
    ImagePage,
)

router = APIRouter()
_STATIC_DIRECTORY = Path(__file__).resolve().parents[1] / "static"


@router.get("/", include_in_schema=False)
def home(_user: AuthenticatedUser) -> FileResponse:
    return FileResponse(_STATIC_DIRECTORY / "index.html")


@router.get("/static/{filename}", include_in_schema=False)
def static_asset(filename: str, _user: AuthenticatedUser) -> FileResponse:
    if filename not in {"app.css", "app.js"}:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Arquivo estático não encontrado.",
        )
    return FileResponse(_STATIC_DIRECTORY / filename)


@router.get(
    "/api/status",
    response_model=DetectionStatusResponse,
    responses={401: {"model": ErrorResponse}},
)
def get_status(
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> DetectionStatusResponse:
    current = runtime.service.status()
    return DetectionStatusResponse(
        running=current.running,
        fps=current.fps,
        last_detection_at=current.last_detection_at,
        error=current.error,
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
) -> DetectionActionResponse:
    try:
        changed = runtime.service.start()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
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
) -> DetectionActionResponse:
    try:
        changed = runtime.service.stop()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    return DetectionActionResponse(running=False, changed=changed)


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

    images = runtime.image_repository.list_images(offset, limit, start, end)
    return ImagePage(
        items=[
            ImageItem(
                name=image.name,
                path=image.relative_path,
                captured_at=image.captured_at,
                size_bytes=image.size_bytes,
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


async def _mjpeg_stream(request: Request, runtime: ApiRuntime) -> AsyncIterator[bytes]:
    version = 0
    while not await request.is_disconnected():
        published = await asyncio.to_thread(
            runtime.frame_publisher.wait_for_frame,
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


@router.get(
    "/video",
    responses={401: {"model": ErrorResponse}},
)
def video_stream(
    request: Request,
    _user: AuthenticatedUser,
    runtime: RuntimeDependency,
) -> StreamingResponse:
    return StreamingResponse(
        _mjpeg_stream(request, runtime),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
