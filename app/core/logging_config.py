"""Structured JSON logging and optional Sentry initialization."""
import json
import logging
import os
from datetime import datetime, timezone


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for log aggregation (Railway/CloudWatch/Datadog)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)

    fmt_mode = os.getenv("LOG_FORMAT", "text").lower()
    handler = logging.StreamHandler()
    if fmt_mode == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    root.handlers.clear()
    root.addHandler(handler)


def init_sentry_if_configured() -> bool:
    """Best-effort Sentry init when SENTRY_DSN is set and sentry-sdk is installed."""
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk  # type: ignore

        sentry_sdk.init(
            dsn=dsn,
            traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
            environment=os.getenv("ENV", "production"),
            send_default_pii=False,
        )
        logging.getLogger(__name__).info("Sentry error tracking initialized.")
        return True
    except ImportError:
        logging.getLogger(__name__).warning("SENTRY_DSN is set, but sentry-sdk is not installed.")
        return False
    except Exception as exc:
        logging.getLogger(__name__).warning(f"Sentry initialization failed: {exc}")
        return False
