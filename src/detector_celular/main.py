from .config import Settings
from .detector import PhoneDetector


def main() -> int:
    settings = Settings.from_environment()

    try:
        PhoneDetector(settings).run()
    except (RuntimeError, ValueError) as error:
        print(f"Erro: {error}")
        return 1

    return 0
