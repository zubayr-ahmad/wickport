from alembic import context

from gateway.config import Settings
from gateway.database import create_database
from gateway.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations() -> None:
    settings = config.attributes.get("settings") or Settings()
    engine = create_database(settings)
    try:
        with engine.connect() as connection:
            # Put SQLite schema edits and the Alembic revision in one transaction.
            with connection.begin():
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    render_as_batch=True,
                    compare_type=True,
                    transactional_ddl=True,
                )
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
