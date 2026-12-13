import json
import logging
import uuid
import time
from datetime import datetime, timezone

from fastapi import FastAPI, Request, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from apps.api.config import settings
from services.realtime.broadcaster import live_broadcaster
from services.database.session import get_db
from services.billing.metering import SaaSMeteringService

metering_service = SaaSMeteringService()

from services.security.limiter import limiter

# Configure Logging
logging.basicConfig(level=logging.INFO if not settings.DEBUG else logging.DEBUG)
logger = logging.getLogger("hospitality_agent_cloud")

# Configure Sentry Error Tracking
if settings.SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
            integrations=[FastApiIntegration()]
        )
    except Exception as e:
        logging.warning(f"Failed to initialize Sentry SDK: {e}")

from contextlib import asynccontextmanager
from services.realtime.broadcaster import realtime_hub

@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.is_production:
        from services.security.secrets_service import validate_production_secrets
        validate_production_secrets()

        from services.database.session import AsyncSessionLocal
        from sqlalchemy import text
        async with AsyncSessionLocal() as session:
            res = await session.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector';"))
            if not res.scalar():
                raise RuntimeError("CRITICAL: pgvector extension is required in production database!")

        # Load the shared embedding model at boot (fail fast instead of on the first guest message),
        # and verify it emits vectors that fit the document_chunks.embedding column.
        import asyncio as _asyncio
        from services.rag.embeddings import get_embedding_provider, EMBEDDING_DIMENSION
        probe = await _asyncio.to_thread(get_embedding_provider().embed_text, "startup check")
        if len(probe) != EMBEDDING_DIMENSION:
            raise RuntimeError(f"CRITICAL: embedding provider returns {len(probe)}-dim vectors; database column expects {EMBEDDING_DIMENSION}.")
    await realtime_hub.start_redis_subscriber()
    yield
    await realtime_hub.stop_redis_subscriber()

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Multi-Tenant Autonomous Hospitality Agent Cloud Platform API (Argon2 Auth, Tenant Scoping, PGVector RAG, LiteLLM Agent Loop, Billing Enforcement).",
    lifespan=lifespan
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

# --- PROXY HEADERS MIDDLEWARE ---
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
trusted_proxies = [h.strip() for h in settings.FORWARDED_ALLOW_IPS.split(",") if h.strip()]
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_proxies)

# --- RATE LIMITING MIDDLEWARE ---
from slowapi.middleware import SlowAPIMiddleware
app.add_middleware(SlowAPIMiddleware)

from apps.api.middleware.idempotency import IdempotencyMiddleware
app.add_middleware(IdempotencyMiddleware)

from services.operations.metrics import PrometheusMetricsMiddleware
app.add_middleware(PrometheusMetricsMiddleware)

from apps.api.middleware.security_headers import SecurityHeadersMiddleware
app.add_middleware(SecurityHeadersMiddleware)

from apps.api.middleware.tracing import TracingAndLoggingMiddleware, setup_opentelemetry
app.add_middleware(TracingAndLoggingMiddleware)

# --- CORS MIDDLEWARE HARDENING ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Trace-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After", "X-Audit-Chain-Verified", "X-Verified-Record-Count"],
)

setup_opentelemetry(app)

# --- UNIFIED ERROR ENVELOPE HANDLERS ---
from apps.api.middleware.error_handler import register_error_handlers
register_error_handlers(app)

from apps.api.routers import (
    health, auth, agents, voice, billing, integrations, platform, conversations,
    organizations, hospitality_crud, mfa, sessions, sso, scim, custom_roles, gdpr,
    developer, email_webhooks
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(mfa.router)
app.include_router(sessions.router)
app.include_router(sso.router)
app.include_router(scim.router)
app.include_router(custom_roles.router)
app.include_router(gdpr.router)
app.include_router(developer.router)
app.include_router(organizations.router)
app.include_router(agents.router)
app.include_router(agents.public_router)
app.include_router(voice.router)
app.include_router(billing.router)
app.include_router(integrations.router)
app.include_router(platform.router)
app.include_router(conversations.router)
app.include_router(hospitality_crud.router)
app.include_router(email_webhooks.router)


