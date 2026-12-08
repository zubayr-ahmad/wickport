import logging
import sqlite3
import threading
from pathlib import Path

from persistqueue import Empty, SQLiteAckQueue
from persistqueue.serializers import json as json_serializer
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from gateway.errors import GatewayError
from gateway.repository import reconcile
from gateway.schemas import UsageEvent

logger = logging.getLogger(__name__)
BATCH_SIZE = 100


class UsageWorker:
    """Deliver durable usage events to SQLite in bounded batches."""

    def __init__(self, directory: Path, engine: Engine, max_pending: int) -> None:
        self.queue = SQLiteAckQueue(
            str(directory / "usage"),
            multithreading=True,
            serializer=json_serializer,
        )
        self.engine = engine
        self.max_pending = max_pending
        self.queue_lock = threading.Lock()
        self.delivery_lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="usage-writer", daemon=True)
        self.healthy = True

    def start(self) -> None:
        self.thread.start()

    def check_capacity(self) -> None:
        with self.queue_lock:
            pending = self.queue.qsize() + self.queue.unack_count()
        if not self.healthy or pending >= self.max_pending:
            raise GatewayError("accounting_unavailable", "Usage accounting is unavailable", 503)

    def put(self, event: UsageEvent) -> None:
        try:
            with self.queue_lock:
                self.queue.put(event.model_dump(mode="json"))
        except (sqlite3.Error, OSError) as error:
            self.healthy = False
            logger.error(f"usage_queue_write_failed request_id={event.request_id}")
            raise GatewayError(
                "accounting_unavailable", "Usage accounting is unavailable", 503
            ) from error

    def flush(self) -> int:
        with self.delivery_lock:
            return self._flush()

    def _flush(self) -> int:
        batch = []
        for _ in range(BATCH_SIZE):
            with self.queue_lock:
                try:
                    batch.append(self.queue.get(block=False, raw=True))
                except Empty:
                    break
        if not batch:
            return 0
        try:
            reconcile(self.engine, [UsageEvent.model_validate(item["data"]) for item in batch])
        except SQLAlchemyError, ValueError:
            with self.queue_lock:
                for item in batch:
                    self.queue.nack(id=item["pqid"])
            raise
        for item in batch:
            with self.queue_lock:
                self.queue.ack(id=item["pqid"])
        with self.queue_lock:
            self.queue.clear_acked_data(max_delete=BATCH_SIZE, keep_latest=0)
        return len(batch)

    def _run(self) -> None:
        delay = 0.25
        while not self.stopping.wait(delay):
            try:
                count = self.flush()
                delay = 0.01 if count == BATCH_SIZE else 0.25
            except SQLAlchemyError, ValueError:
                logger.warning("usage_database_retry")
                delay = min(delay * 2, 30)
            except sqlite3.Error, OSError:
                self.healthy = False
                logger.error("usage_queue_failed")
                return

    def close(self) -> None:
        self.stopping.set()
        if self.thread.ident is not None:
            self.thread.join(timeout=10)
        if self.thread.is_alive():
            logger.warning("usage_writer_still_stopping durable_queue_retained=true")
            return
        self.queue.close()
