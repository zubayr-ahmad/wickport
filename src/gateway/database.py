from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from gateway.config import Settings


def create_database(settings: Settings) -> Engine:
    """Create a SQLite engine with WAL and foreign-key enforcement."""
    database_url = make_url(settings.database_url)
    Path(database_url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False, "timeout": settings.database_timeout},
        pool_size=4,
        max_overflow=0,
        pool_timeout=settings.database_timeout,
        hide_parameters=True,
    )

    @event.listens_for(engine, "first_connect")
    def enable_wal(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    @event.listens_for(engine, "connect")
    def configure_connection(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine
