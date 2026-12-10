"""Настройка структурного логирования с цветовой подсветкой уровней.

Ключевые идеи:
* request_id живёт в ContextVar и автоматически попадает в каждую запись;
* формат — JSON (для прода) или текст (для локальной разработки);
* цвета включаются только если есть TTY, и их можно отключить через
  NO_COLOR=1 или LOG_COLOR=never (важно: ANSI-коды ломают jq и grep).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from contextvars import ContextVar
from typing import Literal

# request_id живёт в контексте корутины -> безопасно при конкурентных запросах
request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

ColorMode = Literal["auto", "always", "never"]

_RESERVED = {
    "args", "asctime", "created", "exc_info", "exc_text", "filename", "funcName",
    "levelname", "levelno", "lineno", "module", "msecs", "message", "msg", "name",
    "pathname", "process", "processName", "relativeCreated", "stack_info",
    "thread", "threadName", "taskName",
}


# ─── ANSI ────────────────────────────────────────────────────────────────────
class Btn:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    GREY = "\033[90m"
    ON_RED = "\033[41m\033[97m"


# Уровень -> код. DEBUG приглушён, CRITICAL инвертирован, чтобы бросаться в глаза.
LEVEL_COLORS: dict[int, str] = {
    logging.DEBUG: Btn.GREY,
    logging.INFO: Btn.GREEN,
    logging.WARNING: Btn.YELLOW,
    logging.ERROR: Btn.RED,
    logging.CRITICAL: Btn.BOLD + Btn.ON_RED,
}
# Цвет по имени — на случай логов от сторонних библиотек (WARN, NOTSET и т.п.)
LEVEL_NAME_COLORS: dict[str, str] = {
    "DEBUG": Btn.GREY,
    "INFO": Btn.GREEN,
    "WARNING": Btn.YELLOW,
    "WARN": Btn.YELLOW,
    "ERROR": Btn.RED,
    "CRITICAL": Btn.BOLD + Btn.ON_RED,
}
LEVEL_LABELS = {
    logging.DEBUG: "DEBUG  ",
    logging.INFO: "INFO   ",
    logging.WARNING: "WARNING",
    logging.ERROR: "ERROR  ",
    logging.CRITICAL: "CRITICAL",
}


def color_for_level(levelno: int, levelname: str) -> str:
    return LEVEL_COLORS.get(levelno) or LEVEL_NAME_COLORS.get(levelname.upper(), "")


def _env_flag(name: str) -> bool | None:
    """True/False для установленных переменных, None — если переменная не задана."""
    raw = os.getenv(name)
    if raw is None:
        return None
    return raw.strip().lower() not in {"0", "false", "no", "off", ""}


def supports_color(stream, mode: ColorMode = "auto") -> bool:
    """Решает, красить ли вывод.

    Приоритет: LOG_COLOR (always/never) -> NO_COLOR/FORCE_COLOR -> isatty().
    """
    if mode == "always":
        return True
    if mode == "never":
        return False

    no_color = _env_flag("NO_COLOR")          # стандарт no-color.org
    if no_color:
        return False
    force = _env_flag("FORCE_COLOR")
    if force:
        return True
    if os.getenv("TERM", "").lower() == "dumb":
        return False
    # Windows: современный терминал (Windows Terminal, VSCode, PyCharm) включает
    # VT-последовательности сам; в старом conhost они покажутся как «←[32m».
    try:
        return bool(stream.isatty())
    except Exception:
        return False


# ─── Фильтры ─────────────────────────────────────────────────────────────────
class RequestIdFilter(logging.Filter):
    """Добавляет request_id во все записи лога."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get() or "-"
        return True


# ─── Форматтеры ──────────────────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    """JSON-строка на запись. Цвет — вокруг всей строки, чтобы JSON остался валидным.

    Красим не значение поля "level" (это сломало бы парсинг), а всю строку целиком:
    `jq` всё равно увидит чистый JSON, если цвета выключены (а в пайпе они выключены).
    """

    def __init__(self, *, color: bool = False) -> None:
        super().__init__()
        self.color = color

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        # любые extra={"key": value} попадают в лог как отдельные поля
        for key, value in record.__dict__.items():
            if key not in _RESERVED and key != "request_id" and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        line = json.dumps(payload, ensure_ascii=False, default=str)
        if self.color:
            code = color_for_level(record.levelno, record.levelname)
            if code:
                return f"{code}{line}{Btn.RESET}"
        return line


class ColoredTextFormatter(logging.Formatter):
    """Человекочитаемый формат: подсвечен уровень, request_id — приглушённый циан."""

    def __init__(self, *, color: bool = True) -> None:
        super().__init__(
            "%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        self.color = color

    def format(self, record: logging.LogRecord) -> str:
        # Не полагаемся на RequestIdFilter: форматтер должен работать и сам по себе
        if not hasattr(record, "request_id"):
            record.request_id = request_id_ctx.get() or "-"
        if not self.color:
            return super().format(record)

        code = color_for_level(record.levelno, record.levelname)
        label = LEVEL_LABELS.get(record.levelno, record.levelname)
        ts = self.formatTime(record, self.datefmt or "%H:%M:%S")

        parts = [
            f"{Btn.DIM}{ts}{Btn.RESET}",
            f"{code}{label}{Btn.RESET}",
            f"{Btn.CYAN}[{getattr(record, 'request_id', '-')}]{Btn.RESET}",
            f"{record.name}: {record.getMessage()}",
        ]

        # extra={"k": v} — выводим компактно в конце, приглушённым цветом
        extras = {
            k: v
            for k, v in record.__dict__.items()
            if k not in _RESERVED and k != "request_id" and not k.startswith("_")
        }
        if extras:
            rendered = " ".join(f"{k}={v}" for k, v in extras.items())
            parts.append(f"{Btn.DIM}{rendered}{Btn.RESET}")

        line = " ".join(parts)
        if record.exc_info:
            line += "\n" + f"{Btn.RED}{self.formatException(record.exc_info)}{Btn.RESET}"
        return line


class SafeStreamHandler(logging.StreamHandler):
    """StreamHandler, который не падает, если поток закрылся.

    Без этого `uvicorn ... | head` печатает десятки «--- Logging error ---»
    с BrokenPipeError. Мы просто отключаем дальнейший вывод в мёртвый поток.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except (BrokenPipeError, ValueError, OSError):
            # поток закрылся (например, `| head`) — молча отключаем вывод
            self.stream = None  # type: ignore[assignment]

    def flush(self) -> None:
        try:
            if self.stream is not None:
                super().flush()
        except (BrokenPipeError, ValueError, OSError):
            pass


# ─── Публичный API ───────────────────────────────────────────────────────────
def setup_logging(
    level: str = "INFO",
    json_logs: bool = True,
    color: ColorMode = "auto",
) -> None:
    """Идемпотентная настройка root-логгера."""
    stream = sys.stdout
    use_color = supports_color(stream, color)

    handler = SafeStreamHandler(stream)
    handler.addFilter(RequestIdFilter())

    if json_logs:
        handler.setFormatter(JsonFormatter(color=use_color))
    else:
        handler.setFormatter(ColoredTextFormatter(color=use_color))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # uvicorn.access дублирует наш middleware-лог — приглушаем
    logging.getLogger("uvicorn.access").disabled = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
