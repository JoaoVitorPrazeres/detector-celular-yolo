from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.api.runtime import ApiRuntime

basic_auth = HTTPBasic(auto_error=False)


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
    settings = request.app.state.settings
    if (
        credentials is None
        or settings.auth_username is None
        or settings.auth_password is None
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação necessária.",
            headers={"WWW-Authenticate": "Basic"},
        )

    import secrets

    username_matches = secrets.compare_digest(
        credentials.username.encode("utf-8"),
        settings.auth_username.encode("utf-8"),
    )
    password_matches = secrets.compare_digest(
        credentials.password.encode("utf-8"),
        settings.auth_password.get_secret_value().encode("utf-8"),
    )
    if not (username_matches and password_matches):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciais inválidas.",
            headers={"WWW-Authenticate": "Basic"},
        )

    return credentials.username


AuthenticatedUser = Annotated[str, Depends(authenticate)]
RuntimeDependency = Annotated[ApiRuntime, Depends(get_runtime)]
