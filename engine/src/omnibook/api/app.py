"""Application factory with injectable settings and engine; no import-time connections."""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

from ..db.session import make_engine, validate_runtime_connection
from ..domain import DomainError
from .limits import LoginLimiter
from .middleware import RequestBoundary
from .routes import auth, bookings, tenancy
from .routes.registry import add_record_routes
from .schemas.common import ErrorResponse
from .sessions import SessionManager
from .settings import Settings
from .tokens import TokenManager

logger = logging.getLogger(__name__)


def error_response(
    status: int, code: str, message: str, *, headers=None, details=None
) -> JSONResponse:
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        **(headers or {}),
    }
    error = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status, headers=headers)


def create_app(settings: Settings | None = None, *, engine: Engine | None = None) -> FastAPI:
    settings = (
        settings
        if settings is not None
        else Settings(_secrets_dir=os.environ.get("OMNIBOOK_SECRETS_DIR"))
    )
    tokens = TokenManager(settings)
    own_engine = engine is None
    engine = (
        engine
        if engine is not None
        else make_engine(
            settings.database_url.get_secret_value(),
            allow_local_insecure=settings.allow_local_insecure,
        )
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            if own_engine:
                engine.dispose()

    app = FastAPI(
        title="OmniBook Engine",
        version="0.1.0",
        lifespan=lifespan,
        debug=False,
        responses={
            status: {"model": ErrorResponse}
            for status in (400, 401, 403, 404, 409, 413, 415, 422, 429, 500, 503)
        },
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.tokens = tokens
    app.state.sessions = SessionManager(engine, tokens, settings)
    app.state.login_limiter = LoginLimiter()

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        return error_response(
            error.status_code, "http_error", str(error.detail), headers=error.headers
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        details = [{"path": e["loc"], "type": e["type"]} for e in error.errors()]
        return error_response(422, "invalid_request", "Request validation failed", details=details)

    @app.exception_handler(PermissionError)
    async def permission_error(request: Request, error: PermissionError):
        return error_response(403, "forbidden", "Operation is not permitted")

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, error: DomainError):
        status = {"not_found": 404, "constraint_failed": 409, "database_busy": 503}.get(
            error.code, 422
        )
        return error_response(
            status, error.code, str(error), headers={"Retry-After": "1"} if status == 503 else None
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, error: SQLAlchemyError):
        return error_response(
            503, "database_unavailable", "Database is unavailable", headers={"Retry-After": "1"}
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        logger.error("Unhandled API exception: %s", type(error).__name__)
        return error_response(500, "internal_error", "Internal server error")

    @app.get("/health/live", tags=["health"])
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    def ready() -> dict[str, str]:
        with engine.connect() as connection:
            validate_runtime_connection(connection)
            connection.execute(text('SELECT 1 FROM omnibook."Roles" LIMIT 1'))
            connection.execute(text('SELECT 1 FROM omnibook."AuthSessions" LIMIT 0'))
        return {"status": "ready"}

    router = APIRouter(prefix="/v1")
    router.include_router(auth.router)
    router.include_router(bookings.router)
    router.include_router(tenancy.router)
    add_record_routes(router)
    app.include_router(router)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
            max_age=600,
        )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts, www_redirect=False
    )
    app.add_middleware(RequestBoundary, max_body_bytes=settings.max_body_bytes)
    return app
