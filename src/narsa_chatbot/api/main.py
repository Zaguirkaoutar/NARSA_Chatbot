"""FastAPI application entrypoint for NARSA Intelligent Chatbot."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from narsa_chatbot.api.admin_routes import router as admin_router
from narsa_chatbot.api.auth_routes import router as auth_router
from narsa_chatbot.api.routes import router as public_router
from narsa_chatbot.config import get_settings
from narsa_chatbot.db.database import (
    DatabaseError,
    check_db_health,
    close_db_pools,
    init_db,
)
from narsa_chatbot.db.seed import ensure_admin_user
from narsa_chatbot.security.rate_limit import (
    RateLimitMiddleware,
    SlidingWindowRateLimiter,
)
from narsa_chatbot.services.rag_adapter import get_rag_health, warm_rag_engine

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize PostgreSQL schema and optional env-configured admin user."""
    try:
        init_db()
        ensure_admin_user()
    except DatabaseError as exc:
        logger.warning("Startup DB initialization skipped: %s", exc)
    warm_rag_engine()
    yield
    close_db_pools()


def create_app() -> FastAPI:
    runtime = get_settings()
    application = FastAPI(
        title=f"{runtime.app_name} API",
        version="1.0.0",
        description=(
            "API backend FastAPI pour NARSA AI Assistant : chat multilingue "
            "intégré au moteur RAG, gestion des sessions et historique PostgreSQL, "
            "authentification JWT et back-office administrateur."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(runtime.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    limiter = SlidingWindowRateLimiter(
        max_requests=runtime.rate_limit_per_minute, window_seconds=60
    )
    application.state.rate_limiter = limiter
    application.add_middleware(RateLimitMiddleware, limiter=limiter)

    @application.middleware("http")
    async def security_and_logging_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith(("/admin/api", "/auth")):
            response.headers["Cache-Control"] = "no-store"
        logger.info(
            "method=%s path=%s status=%d duration_ms=%.2f request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
        return response

    @application.exception_handler(DatabaseError)
    async def database_error_handler(_: Request, exc: DatabaseError):
        return JSONResponse(
            status_code=503,
            content={"detail": str(exc)},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError):
        safe_errors = []
        for err in exc.errors():
            safe_errors.append(
                {
                    "loc": list(err.get("loc", ())),
                    "msg": err.get("msg", "Valeur invalide."),
                    "type": err.get("type", "value_error"),
                }
            )
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception):
        logger.exception("Unhandled error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "Une erreur interne est survenue."},
        )

    @application.get("/")
    def root():
        return {
            "message": f"Bienvenue dans {runtime.app_name} API",
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/health",
        }

    @application.get("/health")
    def health():
        db_status = check_db_health()
        rag_status = get_rag_health()
        return {
            "status": "ok",
            "service": "narsa-chatbot",
            "database": db_status,
            "ai_engine": rag_status,
        }

    application.include_router(public_router)
    application.include_router(auth_router)
    application.include_router(admin_router)
    return application


app = create_app()
