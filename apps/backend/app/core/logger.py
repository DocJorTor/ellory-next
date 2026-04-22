# apps/backend/app/core/logger.py
import json
import sys
from pathlib import Path

from loguru import logger
from rich.traceback import install

from app.core.settings import get_settings

install(show_locals=True)  # Beautiful tracebacks

_settings = get_settings()
_LOG_LEVEL = _settings.log_level.upper()
_LOG_DIR: Path = _settings.log_dir
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG_DIR.chmod(0o700)

logger.remove()

logger.add(
    sys.stdout,
    level=_LOG_LEVEL,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> | {message}",
    colorize=True,
)


def _jsonl_sink(message):
    # loguru passes a Message object whose .record is the raw dict
    record = message.record
    thread_id = record["extra"].get("thread_id", "global")
    payload = {
        "time": record["time"].isoformat(),
        "level": record["level"].name,
        "name": record["name"],
        "function": record["function"],
        "line": record["line"],
        "message": record["message"],
        "extra": {k: _json_safe(v) for k, v in record["extra"].items()},
    }
    if record["exception"] is not None:
        payload["exception"] = repr(record["exception"])
    with open(_LOG_DIR / f"ellory-{thread_id}.jsonl", "a") as f:
        f.write(json.dumps(payload) + "\n")


def _json_safe(value):
    try:
        json.dumps(value)
        return value
    except TypeError:
        return repr(value)


logger.add(_jsonl_sink, level=_LOG_LEVEL)


def log_node_start(node_name: str, thread_id: str, **extra):
    logger.bind(node=node_name, thread_id=thread_id, **extra).info(
        f"🚀 NODE START: {node_name}"
    )


def log_node_end(node_name: str, thread_id: str, duration: float | None = None, **extra):
    logger.bind(node=node_name, thread_id=thread_id, duration=duration, **extra).success(
        f"✅ NODE END: {node_name}"
    )


__all__ = ["logger", "log_node_start", "log_node_end"]
