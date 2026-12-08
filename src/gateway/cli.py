import json
import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import datetime
from typing import Annotated

import click
import typer
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from gateway import admin
from gateway.config import Settings
from gateway.database import create_database
from gateway.logging import configure_logging
from gateway.models import User, utcnow
from gateway.quotas import DEFAULT_DAILY_TOKENS
from gateway.schemas import ApiKeyCreate, KeyLimits, ModelConfiguration, RequestStatus, UserCreate

app = typer.Typer(
    no_args_is_help=True, help="Local administrator tools. Run from the repository root."
)
logger = logging.getLogger(__name__)
Name = Annotated[str, typer.Argument(min=1, max=120)]
PageLimit = Annotated[int, typer.Option(min=1, max=1000)]
Offset = Annotated[int, typer.Option(min=0)]
Budget = Annotated[int | None, typer.Option(min=0)]


@contextmanager
def admin_database() -> Iterator[Engine]:
    settings = Settings()
    with ExitStack() as resources:
        listener = configure_logging(settings.log_dir / "admin", settings.log_level)
        resources.callback(listener.stop)
        try:
            database = create_database(settings)
            resources.callback(database.dispose)
            yield database
        except ValueError, ValidationError:
            typer.echo("Invalid values or missing record; check your arguments.", err=True)
            raise typer.Exit(1) from None
        except SQLAlchemyError:
            typer.echo(
                "Database operation failed; check connectivity, constraints, and migrations.",
                err=True,
            )
            raise typer.Exit(1) from None


def print_json(value: object) -> None:
    typer.echo(json.dumps(value, default=str, indent=2))


@app.command()
def onboard() -> None:
    """Interactively create a user and named key with daily budgets; Enter accepts defaults."""
    typer.echo("Daily budgets reset at 00:00 UTC. Zero blocks usage. RPM is a rolling minute.")
    user = UserCreate(
        name=typer.prompt("User name"),
        email=typer.prompt("Email (optional)", default="") or None,
    )
    key = ApiKeyCreate(name=typer.prompt("API key name", default="Default project"))
    limits = KeyLimits(
        requests_per_minute=typer.prompt("Requests per minute", default=10, type=click.IntRange(1)),
        input_token_limit=typer.prompt(
            "Daily input tokens", default=DEFAULT_DAILY_TOKENS, type=click.IntRange(0)
        ),
        output_token_limit=typer.prompt(
            "Daily output tokens", default=DEFAULT_DAILY_TOKENS, type=click.IntRange(0)
        ),
    )
    with admin_database() as engine:
        result = admin.enroll_user(engine, User(**user.model_dump()), key.name, limits)
        logger.info(f"admin_user_enrolled user_id={result['user_id']} key_id={result['key_id']}")
        print_json(result)


@app.command()
def user_add(name: Name, email: str | None = None) -> None:
    """Create a user or service account for API access."""
    with admin_database() as engine:
        values = UserCreate(name=name, email=email)
        user_id = admin.add_user(engine, values.name, values.email)
        logger.info(f"admin_user_created user_id={user_id}")
        print_json({"user_id": user_id})


@app.command()
def user_status(user_id: str, active: bool = True) -> None:
    """Enable or disable all access for a user."""
    with admin_database() as engine:
        admin.change_user(engine, user_id, active)
        logger.info(f"admin_user_status user_id={user_id} active={active}")


@app.command()
def user_list(limit: PageLimit = 100, offset: Offset = 0) -> None:
    """List users and service accounts."""
    with admin_database() as engine:
        print_json(admin.users(engine, limit, offset))


@app.command()
def key_create(
    user_id: str,
    name: Name,
    rpm: Annotated[int, typer.Option(min=1)] = 10,
    input_budget: Budget = DEFAULT_DAILY_TOKENS,
    output_budget: Budget = DEFAULT_DAILY_TOKENS,
    total_budget: Budget = None,
    expires_at: str | None = None,
) -> None:
    """Issue a named key. The raw key appears only in this command's output."""
    with admin_database() as engine:
        expiration = datetime.fromisoformat(expires_at) if expires_at else None
        values = ApiKeyCreate(name=name, expires_at=expiration)
        if expiration and (expiration.tzinfo is None or expiration <= utcnow()):
            raise ValueError("Expiry must be a future ISO timestamp with timezone")
        limits = KeyLimits(
            requests_per_minute=rpm,
            input_token_limit=input_budget,
            output_token_limit=output_budget,
            total_token_limit=total_budget,
        )
        key_id, raw_key = admin.issue_key(engine, user_id, values.name, limits, values.expires_at)
        logger.info(f"admin_key_created key_id={key_id} user_id={user_id}")
        print_json({"key_id": key_id, "name": values.name, "api_key": raw_key})


@app.command()
def key_update(
    key_id: str,
    name: str | None = None,
    rpm: int | None = None,
    input_budget: int | None = None,
    output_budget: int | None = None,
    total_budget: int | None = None,
) -> None:
    """Change limits; use -1 to remove a token cap. Omitted values stay unchanged."""
    values = {}
    for field, value in (
        ("input_token_limit", input_budget),
        ("output_token_limit", output_budget),
        ("total_token_limit", total_budget),
    ):
        if value is not None:
            values[field] = None if value == -1 else value
    if rpm is not None:
        values["requests_per_minute"] = rpm
    if name is not None:
        if not 1 <= len(name) <= 120:
            raise typer.BadParameter("Name must contain 1–120 characters")
        values["name"] = name
    with admin_database() as engine:
        admin.change_key(engine, key_id, values)
        logger.info(f"admin_key_updated key_id={key_id} fields={','.join(values)}")


@app.command()
def key_revoke(key_id: str) -> None:
    """Revoke a key so it cannot admit new requests."""
    with admin_database() as engine:
        admin.change_key(engine, key_id, {"revoked_at": utcnow()})
        logger.info(f"admin_key_revoked key_id={key_id}")


@app.command()
def key_list(user_id: str | None = None, limit: PageLimit = 100, offset: Offset = 0) -> None:
    """List key metadata and limits, optionally filtered by user."""
    with admin_database() as engine:
        print_json(admin.keys(engine, user_id, limit, offset))


@app.command()
def model_set(
    alias: str,
    tag: Annotated[str | None, typer.Argument()] = None,
    context: int = 2048,
    output_tokens: int = 512,
    temperature: float = 0.7,
    active: bool = True,
    default_context: int = 2048,
    default_output: int = 512,
) -> None:
    """Register or update a model; this does not download it into Ollama."""
    with admin_database() as engine:
        configuration = ModelConfiguration(
            alias=alias,
            ollama_tag=tag or alias,
            max_context_tokens=context,
            max_output_tokens=output_tokens,
            default_temperature=temperature,
            default_context_tokens=default_context,
            default_output_tokens=default_output,
        )
        admin.save_model(engine, configuration, active)
        logger.info(f"admin_model_updated alias={configuration.alias} active={active}")


@app.command()
def usage(
    key_id: str | None = None,
    limit: PageLimit = 100,
    offset: Offset = 0,
    all_time: bool = False,
) -> None:
    """Report today's UTC usage; --all-time includes the full preserved history."""
    with admin_database() as engine:
        print_json(admin.usage(engine, key_id, limit, offset, today=not all_time))


@app.command()
def request_list(
    key_id: str | None = None,
    status: RequestStatus | None = None,
    limit: PageLimit = 100,
    offset: Offset = 0,
) -> None:
    """Inspect request IDs and accounting states without prompt or output contents."""
    with admin_database() as engine:
        print_json(admin.requests(engine, key_id, status, limit, offset))


@app.command()
def request_resolve(
    request_id: str,
    input_tokens: Annotated[int, typer.Option(min=0)],
    output_tokens: Annotated[int, typer.Option(min=0)],
) -> None:
    """Reconcile an unknown request after checking engine records; zero releases a known failure."""
    with admin_database() as engine:
        admin.resolve_request(engine, request_id, input_tokens, output_tokens)
        logger.info(f"admin_request_resolved request_id={request_id}")


if __name__ == "__main__":
    app()
