"""Read-only connectivity and transaction check using the configured database."""

from sqlalchemy import bindparam, select
from sqlalchemy.exc import SQLAlchemyError

from gateway.config import Settings
from gateway.database import create_database
from gateway.models import UTCDateTime, utcnow


def main() -> None:
    engine = create_database(Settings())
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            version = connection.exec_driver_sql("SELECT sqlite_version()").scalar_one()
            timestamp = utcnow()
            echoed = connection.execute(
                select(
                    bindparam(
                        "timestamp",
                        timestamp,
                        type_=UTCDateTime(),
                    )
                )
            ).scalar_one()
            assert echoed == timestamp
            connection.rollback()
        print(f"SQLite {version} connectivity and transaction check passed.")
    except SQLAlchemyError:
        raise SystemExit(
            "Database check failed; verify the SQLite path and file permissions."
        ) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
