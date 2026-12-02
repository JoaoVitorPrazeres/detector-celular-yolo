import smbclient
from smbprotocol.exceptions import SMBOSError

from .config import Settings


class SambaUploader:
    def __init__(self, settings: Settings) -> None:
        if not settings.samba_username or not settings.samba_password:
            raise ValueError(
                "Defina SAMBA_USERNAME e SAMBA_PASSWORD no ambiente."
            )

        smbclient.ClientConfig(
            username=settings.samba_username,
            password=settings.samba_password,
        )

        self._share_path = settings.samba_share_path

    def upload(self, filename: str, image_data: bytes) -> str:
        remote_path = f"{self._share_path}\\{filename}"
        try:
            with smbclient.open_file(remote_path, mode="wb") as destination:
                destination.write(image_data)
        except SMBOSError as error:
            raise RuntimeError(
                f"Falha ao gravar no compartilhamento {self._share_path}. "
                "Confira SAMBA_SERVER e SAMBA_SHARE_NAME no .env e confirme "
                f"que o compartilhamento existe e está acessível. Erro SMB: {error}"
            ) from error
        return remote_path
