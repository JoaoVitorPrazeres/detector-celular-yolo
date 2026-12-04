import asyncio
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.api.runtime import ApiRuntime, build_runtime
from app.core.config import Settings
from app.core.logging import configure_logging
from app.infrastructure.auth_repository import AuthCredentialRepository
from app.infrastructure.auth_session import load_or_create_session_secret

RuntimeFactory = Callable[[Settings, logging.Logger], ApiRuntime]


def create_app(
    settings: Settings | None = None,
    runtime_factory: RuntimeFactory | None = None,
) -> FastAPI:
    """Create the API application, deferring model/camera setup until startup."""
    app_settings = settings or Settings()
    factory = runtime_factory or build_runtime
    logger = configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if bool(app_settings.auth_username) != bool(app_settings.auth_password):
            raise RuntimeError(
                "Configure AUTH_USERNAME e AUTH_PASSWORD juntos, ou deixe ambos vazios."
            )
        application.state.runtime = await asyncio.to_thread(
            factory, app_settings, logger
        )
        logger.info("API iniciada", extra={"host": app_settings.host})
        try:
            yield
        finally:
            runtime = getattr(application.state, "runtime", None)
            if runtime is not None:
                if runtime.camera_manager is not None:
                    runtime.camera_manager.stop_all()
                else:
                    runtime.service.stop()
                logger.info("API encerrada")

    application = FastAPI(
        title="Detector de celulares",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.session_secret = load_or_create_session_secret(
        app_settings.auth_session_secret_path
    )
    application.state.auth_repository = AuthCredentialRepository(
        app_settings.auth_config_path
    )
    application.include_router(router)

    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        _request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        details = [
            {
                "loc": list(item["loc"]),
                "msg": item["msg"],
                "type": item["type"],
            }
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": details})

    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, error: Exception
    ) -> JSONResponse:
        logger.exception("Erro não tratado na API", extra={"path": request.url.path})
        return JSONResponse(status_code=500, content={"detail": "Erro interno."})

    return application
