import base64
import hashlib
import hmac
import json
import os
import secrets
import stat
import tempfile
import time
from pathlib import Path


SESSION_COOKIE_NAME = "sentinela_session"
SESSION_MAX_AGE_SECONDS = 12 * 60 * 60
_SESSION_SECRET_SIZE = 32


def load_or_create_session_secret(path: Path) -> bytes:
    secret_path = path.expanduser()
    if secret_path.is_symlink():
        raise RuntimeError("O arquivo da chave de sessão não pode ser um link simbólico.")

    secret_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=secret_path.parent,
        prefix=f".{secret_path.name}.",
        suffix=".tmp",
    )
    temporary_path = Path(temporary_name)
    secret = secrets.token_bytes(_SESSION_SECRET_SIZE)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(secret)
            file.flush()
            os.fsync(file.fileno())
        try:
            os.link(temporary_path, secret_path)
        except FileExistsError:
            secret = _read_session_secret(secret_path)
    finally:
        temporary_path.unlink(missing_ok=True)

    if len(secret) != _SESSION_SECRET_SIZE:
        raise RuntimeError("O arquivo da chave de sessão é inválido.")
    return secret


def _read_session_secret(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise RuntimeError("O arquivo da chave de sessão é inválido.")
        os.fchmod(file.fileno(), 0o600)
        return file.read()


def create_session_token(username: str, secret: bytes) -> str:
    payload = json.dumps(
        [username, int(time.time()) + SESSION_MAX_AGE_SECONDS],
        separators=(",", ":"),
    ).encode("utf-8")
    encoded_payload = _encode(payload)
    signature = hmac.new(secret, encoded_payload.encode("ascii"), hashlib.sha256)
    return f"{encoded_payload}.{_encode(signature.digest())}"


def read_session_token(token: str | None, secret: bytes) -> str | None:
    if token is None or len(token) > 1024:
        return None
    try:
        encoded_payload, encoded_signature = token.split(".", maxsplit=1)
        signature = _decode(encoded_signature)
        expected = hmac.new(
            secret,
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_decode(encoded_payload))
        if (
            not isinstance(payload, list)
            or len(payload) != 2
            or not isinstance(payload[0], str)
            or not isinstance(payload[1], int)
            or payload[1] <= int(time.time())
        ):
            return None
        return payload[0]
    except (UnicodeDecodeError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.b64decode(value + padding, altchars=b"-_", validate=True)
