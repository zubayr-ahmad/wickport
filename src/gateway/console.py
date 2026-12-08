from collections import deque
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from gateway import admin
from gateway.config import Settings
from gateway.errors import GatewayError
from gateway.models import utcnow
from gateway.schemas import KeyLimits, ModelConfiguration
from gateway.security import hash_key

COOKIE = "wickport_operator"
COOKIE_PATH = "/api/admin"
SESSION_SECONDS = 8 * 60 * 60


class OperatorSessions:
    def __init__(self, email: str, password: str) -> None:
        self.email_digest = hash_key(email.strip().casefold())
        self.password_digest = hash_key(password)
        self.sessions: dict[str, float] = {}
        self.failures: deque[float] = deque()

    def sign_in(self, email: str, password: str) -> str:
        now = monotonic()
        while self.failures and self.failures[0] <= now - 60:
            self.failures.popleft()
        if len(self.failures) >= 10:
            raise GatewayError("sign_in_limited", "Too many attempts. Try again in a minute.", 429)
        email_matches = compare_digest(hash_key(email.strip().casefold()), self.email_digest)
        password_matches = compare_digest(hash_key(password), self.password_digest)
        if not (email_matches and password_matches):
            self.failures.append(now)
            raise GatewayError("invalid_password", "Incorrect operator email or password", 401)

        self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}
        while len(self.sessions) >= 32:
            self.sessions.pop(next(iter(self.sessions)))
        token = token_urlsafe(32)
        self.sessions[hash_key(token)] = now + SESSION_SECONDS
        return token

    def active(self, token: str) -> bool:
        return len(token) == 43 and self.sessions.get(hash_key(token), 0) > monotonic()

    def revoke(self, token: str) -> None:
        if len(token) == 43:
            self.sessions.pop(hash_key(token), None)


def require_console_header(request: Request) -> None:
    if request.headers.get("X-Wickport-Console") != "1":
        raise GatewayError("console_header_required", "Console request header required", 403)


def require_session(request: Request) -> None:
    if not request.app.state.operator_sessions.active(request.cookies.get(COOKIE, "")):
        raise GatewayError("operator_sign_in_required", "Sign in to continue", 401)


def database(request: Request) -> Engine:
    return request.app.state.engine


DB = Annotated[Engine, Depends(database)]
Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]
Days = Annotated[int, Query(ge=1, le=180)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Login(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=512)


class NewUser(BaseModel):
    name: Name
    email: str | None = Field(default=None, max_length=254)


class Status(BaseModel):
    active: bool


class KeyDetails(KeyLimits):
    name: Name
    expires_at: AwareDatetime | None = None


class NewKey(KeyDetails):
    user_id: str = Field(min_length=1, max_length=36)


class ModelDetails(ModelConfiguration):
    is_active: bool = True


class TokenCounts(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


router = APIRouter(dependencies=[Depends(require_console_header)])
protected = APIRouter(dependencies=[Depends(require_session)])


@router.post("/session", status_code=204)
async def sign_in(body: Login, request: Request, response: Response) -> None:
    sessions = request.app.state.operator_sessions
    token = sessions.sign_in(body.email, body.password)
    sessions.revoke(request.cookies.get(COOKIE, ""))
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=request.app.state.operator_secure_cookie,
        samesite="strict",
        path=COOKIE_PATH,
    )


@protected.get("/session")
async def session() -> dict:
    return {"authenticated": True}


@router.delete("/session", status_code=204)
async def sign_out(request: Request, response: Response) -> None:
    request.app.state.operator_sessions.revoke(request.cookies.get(COOKIE, ""))
    response.delete_cookie(
        COOKIE,
        path=COOKIE_PATH,
        secure=request.app.state.operator_secure_cookie,
        httponly=True,
        samesite="strict",
    )


@protected.get("/users")
def list_users(engine: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    return admin.users(engine, limit, offset)


@protected.post("/users", status_code=201)
def add_user(body: NewUser, engine: DB) -> dict:
    try:
        return {"id": admin.add_user(engine, body.name, body.email or None)}
    except IntegrityError as error:
        raise GatewayError("email_in_use", "This email is already in use", 409) from error


@protected.patch("/users/{user_id}", status_code=204)
def update_user(user_id: str, body: Status, engine: DB) -> None:
    try:
        admin.change_user(engine, user_id, body.active)
    except ValueError as error:
        raise GatewayError("user_missing", str(error), 404) from error


@protected.get("/keys")
def list_keys(
    engine: DB,
    user_id: str | None = None,
    status: Literal["active", "expired", "revoked"] | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[dict]:
    return admin.keys(engine, user_id, limit, offset, status=status)


@protected.post("/keys", status_code=201)
def add_key(body: NewKey, engine: DB) -> dict:
    limits = KeyLimits.model_validate(body.model_dump())
    try:
        key_id, api_key = admin.issue_key(engine, body.user_id, body.name, limits, body.expires_at)
    except ValueError as error:
        raise GatewayError("user_missing", str(error), 404) from error
    return {"id": key_id, "api_key": api_key}


@protected.patch("/keys/{key_id}", status_code=204)
def update_key(key_id: str, body: KeyDetails, engine: DB) -> None:
    try:
        admin.change_key(engine, key_id, body.model_dump())
    except ValueError as error:
        raise GatewayError("key_missing", str(error), 404) from error


@protected.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: str, engine: DB) -> None:
    try:
        admin.change_key(engine, key_id, {"revoked_at": utcnow()})
    except ValueError as error:
        raise GatewayError("key_missing", str(error), 404) from error


@protected.get("/models")
def list_models(engine: DB, limit: Limit = 100, offset: Offset = 0) -> list[dict]:
    return admin.models(engine, limit, offset)


@protected.put("/models", status_code=204)
def save_model(body: ModelDetails, engine: DB) -> None:
    configuration = ModelConfiguration.model_validate(body.model_dump())
    admin.save_model(engine, configuration, body.is_active)


@protected.get("/overview")
def overview(engine: DB) -> dict[str, int]:
    return admin.overview(engine)


@protected.get("/activity")
def daily_activity(engine: DB, days: Days = 7) -> list[dict]:
    return admin.activity(engine, days)


@protected.get("/breakdown")
def usage_breakdown(
    engine: DB, by: Literal["model", "key"], days: Days = 7, limit: Limit = 10
) -> list[dict]:
    return admin.breakdown(engine, by, days, limit)


@protected.get("/requests")
def requests(
    engine: DB,
    key_id: str | None = None,
    status: str | None = None,
    model: str | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[dict]:
    return admin.requests(engine, key_id, status, limit, offset, model=model)


@protected.post("/requests/{request_id}/reconcile", status_code=204)
def reconcile(request_id: str, body: TokenCounts, engine: DB) -> None:
    try:
        admin.resolve_request(engine, request_id, body.input_tokens, body.output_tokens)
    except ValueError as error:
        raise GatewayError("request_not_reconcilable", str(error), 409) from error


router.include_router(protected)


def register_console(app: FastAPI, settings: Settings) -> None:
    password = settings.wickport_operator_password.get_secret_value()
    email = settings.wickport_operator_email.strip()
    if not email or "@" not in email or len(email) > 254:
        raise ValueError("WICKPORT_OPERATOR_EMAIL must be set to a valid email address")
    if not 8 <= len(password) <= 512:
        raise ValueError("WICKPORT_OPERATOR_PASSWORD must contain 8 to 512 characters")
    static_path = Path(settings.wickport_ui_directory)
    if not (static_path / "index.html").is_file():
        raise ValueError("Wickport console is enabled but its built index.html is missing")

    app.state.operator_sessions = OperatorSessions(email, password)
    app.state.operator_secure_cookie = settings.wickport_ui_secure_cookie
    app.include_router(router, prefix=COOKIE_PATH, include_in_schema=False)
    app.mount("/ui", StaticFiles(directory=static_path, html=True), name="console")

    @app.middleware("http")
    async def console_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(COOKIE_PATH + "/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path == "/ui" or request.url.path.startswith("/ui/"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response
