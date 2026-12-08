from datetime import datetime, timedelta

from sqlalchemy import Engine, case, func, select, update
from sqlalchemy.orm import Session

from gateway.cache import AccessCache, BudgetSnapshot, CachedKey
from gateway.errors import GatewayError
from gateway.models import ApiKey, InferenceRequest, Model, User, utcnow
from gateway.quotas import quota_day_start
from gateway.schemas import Admission, ChatRequest, RequestStatus, UsageEvent
from gateway.security import hash_key

REQUEST_RATE_WINDOW = timedelta(minutes=1)
INVALID_KEY_MESSAGE = "Missing, invalid, expired, or revoked API key"


def authenticate(
    session: Session, raw_key: str, cache: AccessCache | None = None
) -> ApiKey | CachedKey:
    if cache is None:
        return _load_active_api_key(session, raw_key)

    key, revision = cache.get_key(raw_key)
    if key is None:
        key = CachedKey.model_validate(_load_active_api_key(session, raw_key))
        # A concurrent revocation can invalidate the revision while the database read runs.
        key.revision = revision
        cache.put_key(raw_key, key)
    if key.expires_at is not None and key.expires_at <= utcnow():
        raise GatewayError("invalid_api_key", INVALID_KEY_MESSAGE, 401)
    return key


def _load_active_api_key(session: Session, raw_key: str) -> ApiKey:
    key = session.scalar(
        select(ApiKey)
        .join(User, User.id == ApiKey.user_id)
        .where(
            ApiKey.key_hash == hash_key(raw_key),
            User.is_active.is_(True),
            ApiKey.revoked_at.is_(None),
            (ApiKey.expires_at.is_(None)) | (ApiKey.expires_at > utcnow()),
        )
    )
    if key is None:
        raise GatewayError("invalid_api_key", INVALID_KEY_MESSAGE, 401)
    return key


def _load_budget_snapshot(session: Session, key_id: str, admitted_at: datetime) -> BudgetSnapshot:
    request = InferenceRequest
    day_start = quota_day_start(admitted_at)
    input_tokens, output_tokens = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (request.status == RequestStatus.COMPLETED, request.input_tokens),
                        else_=request.reserved_input_tokens,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (request.status == RequestStatus.COMPLETED, request.output_tokens),
                        else_=request.reserved_output_tokens,
                    )
                ),
                0,
            ),
        ).where(request.api_key_id == key_id, request.created_at >= day_start)
    ).one()
    recent = session.scalars(
        select(request.created_at).where(
            request.api_key_id == key_id, request.created_at > admitted_at - REQUEST_RATE_WINDOW
        )
    )
    return BudgetSnapshot(
        day=day_start.date(),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        recent_requests=[value.timestamp() for value in recent],
    )


def _check_admission_limits(
    key: CachedKey | ApiKey,
    budget: BudgetSnapshot,
    context_tokens: int,
    output_tokens: int,
    admitted_at: datetime,
) -> None:
    cutoff = (admitted_at - REQUEST_RATE_WINDOW).timestamp()
    budget.recent_requests = [
        timestamp for timestamp in budget.recent_requests if timestamp > cutoff
    ]
    if len(budget.recent_requests) >= key.requests_per_minute:
        raise GatewayError("rate_limited", "Request rate limit exceeded", 429, retry_after=60)
    projected_input = budget.input_tokens + context_tokens
    projected_output = budget.output_tokens + output_tokens
    token_limits = (
        (key.input_token_limit, projected_input),
        (key.output_token_limit, projected_output),
        (key.total_token_limit, projected_input + projected_output),
    )
    if any(limit is not None and required > limit for limit, required in token_limits):
        raise GatewayError("quota_exceeded", "Insufficient token budget for this request", 429)


def reserve(
    engine: Engine, raw_key: str, body: ChatRequest, cache: AccessCache | None = None
) -> Admission:
    """Serialize admission in SQLite so concurrent requests cannot overspend."""
    with Session(engine, expire_on_commit=False) as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        key = authenticate(session, raw_key, cache)
        model = session.scalar(select(Model).where(Model.alias == body.model, Model.is_active))
        if model is None:
            raise GatewayError("model_not_found", "Model is unavailable", 404)
        context_tokens = body.options.num_ctx or model.default_context_tokens
        output_tokens = body.options.num_predict or min(model.default_output_tokens, context_tokens)
        if (
            context_tokens > model.max_context_tokens
            or output_tokens > model.max_output_tokens
            or output_tokens > context_tokens
        ):
            raise GatewayError(
                "model_limit_exceeded", "Requested context or output exceeds model limits", 422
            )
        admitted_at = utcnow()
        cached_budget = cache.get_budget(key, admitted_at.date()) if cache else None
        budget = cached_budget or _load_budget_snapshot(session, key.id, admitted_at)
        try:
            _check_admission_limits(key, budget, context_tokens, output_tokens, admitted_at)
        except GatewayError:
            if cached_budget is None:
                raise
            # Reconciled usage can free conservatively cached reservations.
            budget = _load_budget_snapshot(session, key.id, admitted_at)
            _check_admission_limits(key, budget, context_tokens, output_tokens, admitted_at)
        request = InferenceRequest(
            api_key_id=key.id,
            model_id=model.id,
            created_at=admitted_at,
            reserved_input_tokens=context_tokens,
            reserved_output_tokens=output_tokens,
        )
        session.add(request)
        session.flush()
        if cache:
            budget.input_tokens += context_tokens
            budget.output_tokens += output_tokens
            budget.recent_requests.append(admitted_at.timestamp())
            cache.put_budget(key, budget)
        session.commit()
        return Admission(
            request_id=request.id,
            api_key_id=key.id,
            model_alias=model.alias,
            ollama_tag=model.ollama_tag,
            context_tokens=context_tokens,
            output_tokens=output_tokens,
            temperature=body.options.temperature
            if body.options.temperature is not None
            else model.default_temperature,
        )


def list_models(engine: Engine) -> list[dict]:
    with Session(engine) as session:
        return [
            {
                "name": model.alias,
                "model": model.alias,
                "modified_at": model.updated_at.isoformat(),
                "size": 0,
                "digest": "",
                "details": {},
            }
            for model in session.scalars(select(Model).where(Model.is_active).order_by(Model.alias))
        ]


def reconcile(engine: Engine, events: list[UsageEvent]) -> None:
    """Apply a batch atomically; replay after an ambiguous commit never double-counts."""
    if not events:
        return
    request = InferenceRequest
    fields = (
        "status",
        "http_status",
        "input_tokens",
        "output_tokens",
        "finished_at",
        "duration_ms",
        "error_code",
    )
    values = {
        field: case(
            {event.request_id: getattr(event, field) for event in events},
            value=request.id,
        )
        for field in fields
    }
    failed = [event.request_id for event in events if event.status == RequestStatus.FAILED]
    if failed:
        values.update(
            reserved_input_tokens=case(
                (request.id.in_(failed), 0),
                else_=request.reserved_input_tokens,
            ),
            reserved_output_tokens=case(
                (request.id.in_(failed), 0),
                else_=request.reserved_output_tokens,
            ),
        )
    with Session(engine) as session, session.begin():
        session.execute(
            update(request)
            .where(
                request.id.in_([event.request_id for event in events]),
                request.status.in_([RequestStatus.RESERVED, RequestStatus.UNKNOWN]),
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )


def recover_interrupted(engine: Engine) -> None:
    """Retain budget reservations when a previous process died without final usage."""
    with Session(engine) as session, session.begin():
        session.execute(
            update(InferenceRequest)
            .where(
                InferenceRequest.status == RequestStatus.RESERVED,
            )
            .values(status=RequestStatus.UNKNOWN, error_code="process_interrupted")
        )
