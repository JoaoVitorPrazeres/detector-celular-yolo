import base64
import hashlib
import hmac
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


_SALT_SIZE = 16
_HASH_SIZE = 64
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


@dataclass(frozen=True)
class AuthCredentials:
    username: str
    salt: bytes
    password_hash: bytes


class AuthCredentialRepository:
    """Persist the first dashboard account without storing its password."""

    def __init__(self, path: Path) -> None:
        self._path = path.expanduser()

    def load(self) -> AuthCredentials | None:
        if self._path.is_symlink():
            raise RuntimeError(
                "O arquivo local de autenticação não pode ser um link simbólico."
            )
        if not self._path.exists():
            return None

        self._path.chmod(0o600)
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("algorithm") != "scrypt":
                raise ValueError
            username = data["username"]
            salt = base64.b64decode(data["salt"], validate=True)
            password_hash = base64.b64decode(data["password_hash"], validate=True)
            if (
                not isinstance(username, str)
                or not username.strip()
                or len(username) > 64
                or len(salt) != _SALT_SIZE
                or len(password_hash) != _HASH_SIZE
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise RuntimeError(
                "O arquivo local de autenticação é inválido."
            ) from None

        return AuthCredentials(username, salt, password_hash)

    def create(self, username: str, password: str) -> bool:
        salt = os.urandom(_SALT_SIZE)
        password_hash = _hash_password(password, salt)
        data = {
            "algorithm": "scrypt",
            "username": username,
            "salt": base64.b64encode(salt).decode("ascii"),
            "password_hash": base64.b64encode(password_hash).decode("ascii"),
        }

        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=parent,
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            try:
                os.link(temporary_path, self._path)
            except FileExistsError:
                return False
            return True
        finally:
            temporary_path.unlink(missing_ok=True)

    @staticmethod
    def verify(credentials: AuthCredentials, password: str) -> bool:
        return hmac.compare_digest(
            credentials.password_hash,
            _hash_password(password, credentials.salt),
        )


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_HASH_SIZE,
    )
