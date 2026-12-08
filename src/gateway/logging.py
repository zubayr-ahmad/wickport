import json
import logging
import logging.handlers
import queue
from datetime import UTC, datetime
from pathlib import Path

MAX_LOG_BYTES = 5_000_000


class DailySizeHandler(logging.handlers.RotatingFileHandler):
    """Keep each day's files in creation order: date.log, date.1.log, date.2.log."""

    def __init__(self, directory: Path, max_bytes: int = MAX_LOG_BYTES) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory.resolve()
        self.day = datetime.now(UTC).date()
        self.sequence = 0
        existing = list(self.directory.glob(f"{self.day}.*.log"))
        if existing:
            self.sequence = max(int(path.stem.rsplit(".", 1)[1]) for path in existing)
        super().__init__(self._path(), maxBytes=max_bytes, encoding="utf-8")

    def _path(self) -> str:
        suffix = f".{self.sequence}" if self.sequence else ""
        return str(self.directory / f"{self.day}{suffix}.log")

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        if datetime.now(UTC).date() != self.day:
            return True
        self.stream.seek(0, 2)
        return self.stream.tell() + len(f"{self.format(record)}\n".encode()) > self.maxBytes

    def doRollover(self) -> None:
        if self.stream:
            self.stream.close()
        today = datetime.now(UTC).date()
        self.sequence = self.sequence + 1 if today == self.day else 0
        self.day = today
        self.baseFilename = self._path()
        self.stream = self._open()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
            }
        )


class LogListener(logging.handlers.QueueListener):
    def __init__(self, messages, handler) -> None:
        super().__init__(messages, handler, respect_handler_level=True)
        self.previous_handlers = logging.getLogger().handlers[:]
        self.previous_level = logging.getLogger().level

    def stop(self) -> None:
        super().stop()
        for handler in self.handlers:
            handler.close()
        logging.getLogger().handlers = self.previous_handlers
        logging.getLogger().setLevel(self.previous_level)


def configure_logging(directory: Path, level: str) -> LogListener:
    """Move file I/O off request threads and avoid logging request payloads or secrets."""
    handler = DailySizeHandler(directory)
    handler.setFormatter(JsonFormatter())
    messages = queue.SimpleQueue()
    root = logging.getLogger()
    listener = LogListener(messages, handler)
    root.handlers = [logging.handlers.QueueHandler(messages)]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        log = logging.getLogger(name)
        log.handlers = []
        log.propagate = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    listener.start()
    return listener
