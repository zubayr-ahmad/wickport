from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from gateway.models import ApiKey, InferenceRequest, Model, User, utcnow
from gateway.quotas import quota_day_start
from gateway.repository import charged_tokens
from gateway.schemas import KeyLimits, ModelConfiguration
from gateway.security import KEY_PREFIX_LENGTH, generate_key, hash_key


def enroll_user(engine: Engine, user: User, key_name: str, limits: KeyLimits) -> dict[str, str]:
    """Create a user and its first named key in one transaction."""
    raw_key = generate_key()
    with Session(engine) as session, session.begin():
        session.add(user)
        session.flush()
        key = ApiKey(
            user_id=user.id,
            name=key_name,
            key_hash=hash_key(raw_key),
            key_prefix=raw_key[:KEY_PREFIX_LENGTH],
            **limits.model_dump(),
        )
        session.add(key)
        session.flush()
        return {"user_id": user.id, "key_id": key.id, "name": key.name, "api_key": raw_key}


def add_user(engine: Engine, name: str, email: str | None) -> str:
    with Session(engine) as session, session.begin():
        user = User(name=name, email=email)
        session.add(user)
        session.flush()
        return user.id


def issue_key(
    engine: Engine,
    user_id: str,
    name: str,
    limits: KeyLimits,
    expires_at: datetime | None,
) -> tuple[str, str]:
    raw_key = generate_key()
    with Session(engine) as session, session.begin():
        if session.get(User, user_id) is None:
            raise ValueError("User does not exist")
        key = ApiKey(
            user_id=user_id,
            name=name,
            key_hash=hash_key(raw_key),
            key_prefix=raw_key[:KEY_PREFIX_LENGTH],
            expires_at=expires_at,
            **limits.model_dump(),
        )
        session.add(key)
        session.flush()
        return key.id, raw_key


def change_key(engine: Engine, key_id: str, values: dict) -> None:
    with Session(engine) as session, session.begin():
        key = session.get(ApiKey, key_id)
        if key is None:
            raise ValueError("API key does not exist")
        limits = {field: getattr(key, field) for field in KeyLimits.model_fields}
        limits.update({name: value for name, value in values.items() if name in limits})
        KeyLimits.model_validate(limits)
        for name, value in values.items():
            setattr(key, name, value)


def change_user(engine: Engine, user_id: str, active: bool) -> None:
    with Session(engine) as session, session.begin():
        user = session.get(User, user_id)
        if user is None:
            raise ValueError("User does not exist")
        user.is_active = active


def save_model(engine: Engine, configuration: ModelConfiguration, active: bool) -> None:
    with Session(engine) as session, session.begin():
        model = session.scalar(select(Model).where(Model.alias == configuration.alias))
        if model is None:
            session.add(Model(**configuration.model_dump(), is_active=active))
            return
        for name, value in configuration.model_dump().items():
            setattr(model, name, value)
        model.is_active = active


def users(engine: Engine, limit: int, offset: int) -> list[dict]:
    now = utcnow()
    active_keys = select(func.count(ApiKey.id)).where(
        ApiKey.user_id == User.id,
        ApiKey.revoked_at.is_(None),
        ApiKey.expires_at.is_(None) | (ApiKey.expires_at > now),
    )
    last_used = (
        select(func.max(InferenceRequest.created_at))
        .join(ApiKey, ApiKey.id == InferenceRequest.api_key_id)
        .where(ApiKey.user_id == User.id)
    )
    with Session(engine) as session:
        rows = session.execute(
            select(
                User.id,
                User.name,
                User.email,
                User.is_active,
                User.created_at,
                active_keys.scalar_subquery().label("active_keys"),
                last_used.scalar_subquery().label("last_used_at"),
            )
            .order_by(User.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [dict(row._mapping) for row in rows]


def keys(
    engine: Engine,
    user_id: str | None,
    limit: int,
    offset: int,
    *,
    status: Literal["active", "expired", "revoked"] | None = None,
) -> list[dict]:
    request = InferenceRequest
    now = utcnow()
    today = (request.api_key_id == ApiKey.id) & (request.created_at >= quota_day_start(now))
    statement = (
        select(
            ApiKey.id,
            ApiKey.user_id,
            ApiKey.name,
            ApiKey.key_prefix,
            ApiKey.created_at,
            ApiKey.expires_at,
            ApiKey.revoked_at,
            ApiKey.requests_per_minute,
            ApiKey.input_token_limit,
            ApiKey.output_token_limit,
            ApiKey.total_token_limit,
            select(func.max(request.created_at))
            .where(request.api_key_id == ApiKey.id)
            .scalar_subquery()
            .label("last_used_at"),
            select(func.count(request.id)).where(today).scalar_subquery().label("requests_today"),
            *(
                select(func.coalesce(func.sum(charged_tokens(actual, reserved)), 0))
                .where(today)
                .scalar_subquery()
                .label(name)
                for name, actual, reserved in (
                    ("input_tokens_today", request.input_tokens, request.reserved_input_tokens),
                    ("output_tokens_today", request.output_tokens, request.reserved_output_tokens),
                )
            ),
        )
        .order_by(ApiKey.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if user_id:
        statement = statement.where(ApiKey.user_id == user_id)
    if status == "active":
        statement = statement.where(
            ApiKey.revoked_at.is_(None), ApiKey.expires_at.is_(None) | (ApiKey.expires_at > now)
        )
    elif status == "expired":
        statement = statement.where(ApiKey.revoked_at.is_(None), ApiKey.expires_at <= now)
    elif status == "revoked":
        statement = statement.where(ApiKey.revoked_at.is_not(None))
    with Session(engine) as session:
        return [dict(row._mapping) for row in session.execute(statement)]


def usage(
    engine: Engine, key_id: str | None, limit: int, offset: int, *, today: bool = True
) -> list[dict]:
    request = InferenceRequest
    statement = (
        select(
            ApiKey.id.label("key_id"),
            ApiKey.name.label("key_name"),
            Model.alias.label("model"),
            func.count(request.id).label("requests"),
            request.status,
            func.coalesce(func.sum(request.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(request.output_tokens), 0).label("output_tokens"),
            func.sum(request.reserved_input_tokens).label("reserved_input_tokens"),
            func.sum(request.reserved_output_tokens).label("reserved_output_tokens"),
        )
        .join(ApiKey, ApiKey.id == request.api_key_id)
        .join(Model, Model.id == request.model_id)
    )
    if key_id:
        statement = statement.where(ApiKey.id == key_id)
    if today:
        statement = statement.where(request.created_at >= quota_day_start())
    statement = statement.group_by(ApiKey.id, ApiKey.name, Model.alias, request.status)
    with Session(engine) as session:
        return [
            dict(row._mapping)
            for row in session.execute(
                statement.order_by(ApiKey.id, Model.alias, request.status)
                .limit(limit)
                .offset(offset),
            )
        ]


def resolve_request(engine: Engine, request_id: str, input_tokens: int, output_tokens: int) -> None:
    with Session(engine) as session, session.begin():
        result = session.execute(
            update(InferenceRequest)
            .where(
                InferenceRequest.id == request_id,
                InferenceRequest.status == "unknown",
            )
            .values(
                status="completed",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                error_code="admin_reconciled",
                finished_at=utcnow(),
            )
        )
        if result.rowcount != 1:
            raise ValueError("Request does not exist or is not unknown")


def requests(
    engine: Engine,
    key_id: str | None,
    status: str | None,
    limit: int,
    offset: int,
    *,
    model: str | None = None,
) -> list[dict]:
    request = InferenceRequest
    statement = (
        select(
            request.id,
            request.api_key_id,
            ApiKey.name.label("key_name"),
            request.model_id,
            Model.alias.label("model"),
            request.status,
            request.created_at,
            request.finished_at,
            request.duration_ms,
            request.input_tokens,
            request.output_tokens,
            request.reserved_input_tokens,
            request.reserved_output_tokens,
            request.http_status,
            request.error_code,
        )
        .join(ApiKey, ApiKey.id == request.api_key_id)
        .join(Model, Model.id == request.model_id)
    )
    if key_id:
        statement = statement.where(request.api_key_id == key_id)
    if status:
        statement = statement.where(request.status == status)
    if model:
        statement = statement.where(Model.alias == model)
    with Session(engine) as session:
        return [
            dict(row._mapping)
            for row in session.execute(
                statement.order_by(request.created_at.desc()).limit(limit).offset(offset),
            )
        ]


def models(engine: Engine, limit: int, offset: int) -> list[dict]:
    fields = ModelConfiguration.model_fields
    request = InferenceRequest
    today = (request.model_id == Model.id) & (request.created_at >= quota_day_start())
    statement = (
        select(
            *(getattr(Model, field) for field in fields),
            Model.is_active,
            select(func.count(request.id)).where(today).scalar_subquery().label("requests_today"),
            select(
                func.coalesce(func.sum(request.input_tokens), 0)
                + func.coalesce(func.sum(request.output_tokens), 0)
            )
            .where(today)
            .scalar_subquery()
            .label("tokens_today"),
        )
        .order_by(Model.alias)
        .limit(limit)
        .offset(offset)
    )
    with Session(engine) as session:
        return [dict(row) for row in session.execute(statement).mappings()]


def overview(engine: Engine) -> dict[str, int]:
    day_start = quota_day_start()
    now = utcnow()
    today = InferenceRequest.created_at >= day_start
    with Session(engine) as session:
        requests_today, tokens_today = session.execute(
            select(
                func.count(InferenceRequest.id),
                func.coalesce(func.sum(InferenceRequest.input_tokens), 0)
                + func.coalesce(func.sum(InferenceRequest.output_tokens), 0),
            ).where(today)
        ).one()
        active_keys = session.scalar(
            select(func.count(ApiKey.id))
            .join(User)
            .where(
                User.is_active.is_(True),
                ApiKey.revoked_at.is_(None),
                (ApiKey.expires_at.is_(None)) | (ApiKey.expires_at > now),
            )
        )
        active_models = session.scalar(
            select(func.count(Model.id)).where(Model.is_active.is_(True))
        )
    return {
        "requests_today": requests_today,
        "tokens_today": tokens_today,
        "active_keys": active_keys,
        "active_models": active_models,
    }


def _totals() -> tuple:
    request = InferenceRequest
    return (
        func.count(request.id).label("requests"),
        func.count(request.id).filter(request.status == "failed").label("failed"),
        func.coalesce(func.sum(request.input_tokens), 0).label("input_tokens"),
        func.coalesce(func.sum(request.output_tokens), 0).label("output_tokens"),
    )


def activity(engine: Engine, days: int) -> list[dict]:
    first_day = quota_day_start() - timedelta(days=days - 1)
    request = InferenceRequest
    day = func.date(request.created_at)
    latency = func.avg(request.duration_ms).filter(request.status == "completed")
    statement = (
        select(day.label("day"), *_totals(), func.round(latency).label("latency_ms"))
        .where(request.created_at >= first_day)
        .group_by(day)
    )
    with Session(engine) as session:
        totals = {row.day: row._mapping for row in session.execute(statement)}
    empty = {"requests": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0, "latency_ms": None}
    dates = [(first_day + timedelta(days=offset)).date().isoformat() for offset in range(days)]
    return [dict(totals.get(date, {"day": date, **empty})) for date in dates]


def breakdown(engine: Engine, by: Literal["model", "key"], days: int, limit: int) -> list[dict]:
    request = InferenceRequest
    group = (Model.id, Model.alias) if by == "model" else (ApiKey.id, ApiKey.name)
    tokens = func.sum(
        func.coalesce(request.input_tokens, 0) + func.coalesce(request.output_tokens, 0)
    )
    statement = (
        select(group[0].label("id"), group[1].label("name"), *_totals())
        .join(ApiKey, ApiKey.id == request.api_key_id)
        .join(Model, Model.id == request.model_id)
        .where(request.created_at >= quota_day_start() - timedelta(days=days - 1))
        .group_by(*group)
        .order_by(tokens.desc(), func.count(request.id).desc())
        .limit(limit)
    )
    with Session(engine) as session:
        return [dict(row._mapping) for row in session.execute(statement)]
