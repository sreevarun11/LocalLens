from fastapi import APIRouter, Depends
from backend.app.auth.dependencies import get_current_admin_user
from backend.app.db.repository import Repository
from backend.app.db.local_db import get_database_mode, DB_PATH
from backend.app.config import settings, resolve_project_path
import os

router = APIRouter(prefix="/api/admin", tags=["Admin"])

@router.get("/analytics")
def get_analytics(admin_user: dict = Depends(get_current_admin_user)):
    """
    Returns platform-wide administrative analytics.
    Enforces admin-only access.
    """
    analytics = Repository.get_admin_analytics()
    return analytics

@router.get("/diagnostics")
def get_diagnostics(admin_user: dict = Depends(get_current_admin_user)):
    """
    Returns internal diagnostics and integration status.
    Keys and secrets are strictly masked and never returned.
    """
    db_mode = get_database_mode()
    return {
        "status": "healthy",
        "app_name": settings.APP_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "database": {
            "mode": db_mode,
            "provider": "PostgreSQL (Neon Serverless)" if db_mode == "postgresql" else "SQLite (Local Development)",
            "sqlite_exists": os.path.exists(DB_PATH),
            "telangana_places_db_exists": os.path.exists(resolve_project_path(settings.TELANGANA_PLACES_DB_PATH))
        },
        "flags": {
            "FEATURE_PAYMENTS": settings.FEATURE_PAYMENTS,
            "FEATURE_AI": settings.FEATURE_AI,
            "FEATURE_3D": settings.FEATURE_3D
        },
        "integrations": {
            "razorpay_configured": bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET),
            "gemini_configured": bool(settings.GEMINI_API_KEY),
            "anthropic_configured": bool(settings.ANTHROPIC_API_KEY),
            "osrm_configured": bool(settings.OSRM_BASE_URL),
            "postgresql_configured": bool(settings.DATABASE_URL)
        }
    }
