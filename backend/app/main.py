from contextlib import asynccontextmanager
import logging
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.app.config import settings
from backend.app.db.local_db import check_postgres_schema, get_database_mode, init_db
from backend.app.db.repository import Repository
from backend.app.api.health import router as health_router, health_check
from backend.app.api.location import router as location_router
from backend.app.api.modules import router as modules_router
from backend.app.api.insights import router as insights_router
from backend.app.api.compare import router as compare_router
from backend.app.api.ai import router as ai_router
from backend.app.api.auth import router as auth_router
from backend.app.api.user import router as user_router
from backend.app.api.reports import router as reports_router
from backend.app.api.payments import router as payments_router
from backend.app.api.admin import router as admin_router

# Setup structured logging without leaking PII or secrets
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("locallens")
# Provider URLs can contain coordinates, lookup text or access parameters.
for library in ("httpx", "httpcore", "google_genai"):
    logging.getLogger(library).setLevel(logging.WARNING)

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production()
    try:
        postgres = get_database_mode() == "postgresql"
        if postgres:
            check_postgres_schema()
        else:
            init_db()
        if settings.BOOTSTRAP_ADMIN or (not postgres and settings.ADMIN_PASSWORD):
            admin = Repository.provision_admin_user(settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD)
            if not admin:
                raise RuntimeError("Administrator provisioning failed.")
    except Exception:
        if settings.ENVIRONMENT == "production":
            raise RuntimeError("Database readiness or administrator provisioning failed.") from None
        logger.error("Database readiness or administrator provisioning failed. Check local configuration.")
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="LocalLens API — Real neighborhood intelligence without fabrication",
    lifespan=lifespan,
)

# CORS middleware
try:
    allowed_cors_origins = settings.get_cors_origins()
except Exception as exc:
    logger.warning("CORS origins could not be resolved at import time: %s", exc)
    allowed_cors_origins = []

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI normally echoes the rejected input, including passwords or malformed credentials.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse(status_code=422, content={"error": {"code": "HTTP_422",
                            "message": "Check the sign-in details and try again."}})
    return await request_validation_exception_handler(request, exc)


# Custom error format handler: { "error": { "code": "...", "message": "..." } }
@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": getattr(exc, "public_code", f"HTTP_{exc.status_code}"),
                "message": exc.detail
            }
        }
    )

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled server error (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again later."
            }
        }
    )

# Include Routers
app.include_router(health_router, prefix="/api")
app.include_router(location_router, prefix="/api")
app.include_router(modules_router, prefix="/api")
app.include_router(insights_router, prefix="/api")
app.include_router(compare_router, prefix="/api")
app.include_router(ai_router, prefix="/api")
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(reports_router)
app.include_router(payments_router)
app.include_router(admin_router)

@app.get("/health", tags=["Health"])
async def root_health_check():
    return await health_check()


@app.get("/")
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "docs_url": "/docs"
    }
