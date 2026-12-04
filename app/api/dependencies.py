import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.api.runtime import ApiRuntime
from app.infrastructure.auth_session import (
    SESSION_COOKIE_NAME,
    read_session_token,
)
from app.infrastructure.auth_repository import AuthCredentialRepository

basic_auth = HTTPBasic(auto_error=False)


def is_auth_configured(request: Request) -> bool:
    settings = request.app.state.settings
    if bool(settings.auth_username) != bool(settings.auth_password):
        raise RuntimeError(
            "Configure AUTH_USERNAME e AUTH_PASSWORD juntos, ou deixe ambos vazios."
        )
    if settings.auth_username and settings.auth_password:
        return True
    repository: AuthCredentialRepository = request.app.state.auth_repository
    return repository.load() is not None


def get_runtime(request: Request) -> ApiRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="A aplicação ainda não está pronta.",
        )
    return runtime


def authenticate(
    credentials: Annotated[HTTPBasicCredentials | None, Depends(basic_auth)],
    request: Request,
) -> str:
    session_username = read_session_token(
        request.cookies.get(SESSION_COOKIE_NAME),
        request.app.state.session_secret,
    )
    if session_username is not None:
        return session_username

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação necessária.",
            headers={"WWW-Authenticate": "Basic"},
        )

    if verify_credentials(credentials.username, credentials.password, request):
        return credentials.username

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas.",
        headers={"WWW-Authenticate": "Basic"},
    )


def verify_credentials(username: str, password: str, request: Request) -> bool:
    settings = request.app.state.settings
    if settings.auth_username and settings.auth_password:
        username_matches = secrets.compare_digest(
            username.encode("utf-8"),
            settings.auth_username.encode("utf-8"),
        )
        password_matches = secrets.compare_digest(
            password.encode("utf-8"),
            settings.auth_password.get_secret_value().encode("utf-8"),
        )
    else:
        repository: AuthCredentialRepository = request.app.state.auth_repository
        stored = repository.load()
        username_matches = (
            stored is not None
            and secrets.compare_digest(
                username.encode("utf-8"),
                stored.username.encode("utf-8"),
            )
        )
        password_matches = (
            stored is not None
            and repository.verify(stored, password)
        )
    return username_matches and password_matches


AuthenticatedUser = Annotated[str, Depends(authenticate)]
RuntimeDependency = Annotated[ApiRuntime, Depends(get_runtime)]
