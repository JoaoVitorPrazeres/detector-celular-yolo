import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_STANDARD_LOG_RECORD_ATTRIBUTES = set(logging.makeLogRecord({}).__dict__.keys())
_URL_CREDENTIALS = re.compile(r"(?i)((?:rtsp|https?)://)[^\s/@?#]+@")


def redact_sensitive_urls(value: Any) -> Any:
    """Redact network URL user information from log and response values."""
    if isinstance(value, str):
        return _URL_CREDENTIALS.sub(r"\1[REDACTED]@", value)
    if isinstance(value, dict):
        return {
            redact_sensitive_urls(key): redact_sensitive_urls(item)
            for key, item in value.items()
        }
    if isinstance(value, tuple):
        return tuple(redact_sensitive_urls(item) for item in value)
    if isinstance(value, list):
        return [redact_sensitive_urls(item) for item in value]
    return value


class JsonLogFormatter(logging.Formatter):
    """Format log records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_urls(record.getMessage()),
        }

        payload.update(
            {
                key: redact_sensitive_urls(value)
                for key, value in record.__dict__.items()
                if key not in _STANDARD_LOG_RECORD_ATTRIBUTES
                and not key.startswith("_")
            }
        )

        if record.exc_info:
            payload["exception"] = redact_sensitive_urls(
                self.formatException(record.exc_info)
            )

        return json.dumps(
            payload,
            ensure_ascii=False,
            default=lambda value: redact_sensitive_urls(str(value)),
        )


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure the application logger with structured console output."""
    logger = logging.getLogger("detector_celular")
    logger.setLevel(level.upper())
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)

    return logger
