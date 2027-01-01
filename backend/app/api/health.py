import os
import time
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from backend.app.config import TEST_DATA_DIR, settings, resolve_project_path
from backend.app.db.local_db import get_connection, get_database_mode, PostgresConnectionWrapper

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check():
    configured_mode = "unconfigured"
    active_mode = None
    db_status = "ok"
    db_error = None
    t0 = time.perf_counter()
    conn = None
    try:
        configured_mode = get_database_mode()
        conn = get_connection()
        active_mode = "postgresql" if isinstance(conn, PostgresConnectionWrapper) else "sqlite"
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
    except Exception:
        db_status = "error"
        db_error = "Database unavailable."
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    db_latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    payload = {
        "status": "ok" if db_status == "ok" else "degraded",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "checks": {
            "fastapi": {"status": "ok"},
            "database": {
                "configured_mode": configured_mode,
                "active_mode": active_mode,
                "engine": {"postgresql": "PostgreSQL (Neon Serverless)", "sqlite": "SQLite Local DB"}.get(active_mode),
                "isolated_test_storage": TEST_DATA_DIR is not None,
                "status": db_status,
                "latency_ms": db_latency_ms,
                "error": db_error,
            },
        },
        "flags": {
            "FEATURE_PAYMENTS": settings.FEATURE_PAYMENTS,
            "FEATURE_3D": settings.FEATURE_3D,
            "FEATURE_AI": settings.FEATURE_AI,
            "DEMO_SNAPSHOT_MODE": settings.DEMO_SNAPSHOT_MODE,
            "FEATURE_COMPARE_LOAD_ALL": settings.FEATURE_COMPARE_LOAD_ALL
        }
    }
    return JSONResponse(status_code=200 if db_status == "ok" else 503, content=payload)

@router.get("/health/providers")
async def provider_health():
    """
    Lists configuration and local file presence. This endpoint does not probe remote providers.
    All keys and secrets are strictly masked and never returned.
    Used by /data-sources transparency page and Admin diagnostics.
    """
    providers = [
        {
            "id": "maplibre_openfreemap",
            "name": "MapLibre GL JS & OpenFreeMap (Vector Basemap)",
            "configured": True,
            "storage_policy": "client_render",
            "license": "BSD-3-Clause / OpenFreeMap Terms",
            "attribution": "MapLibre contributors · © OpenStreetMap contributors",
            "status": "configured"
        },
        {
            "id": "osm_photon",
            "name": "Photon Geocoder (Komoot / OpenStreetMap)",
            "configured": True,
            "storage_policy": "storable",
            "license": "ODbL 1.0 / Apache 2.0",
            "attribution": "Data © OpenStreetMap contributors · Photon by Komoot",
            "status": "configured"
        },
        {
            "id": "osrm_routing",
            "name": "OSRM Road-Network Routing Engine",
            "configured": True,
            "storage_policy": "storable",
            "license": "ODbL 1.0 / BSD 2-Clause",
            "attribution": "Project OSRM · Road-network geometry (No live traffic claims)",
            "status": "configured"
        },
        {
            "id": "telangana_spatial_db",
            "name": "Telangana Spatial Facilities & Amenities Database",
            "configured": os.path.exists(resolve_project_path(settings.TELANGANA_PLACES_DB_PATH)),
            "storage_policy": "storable",
            "license": "ODbL 1.0",
            "attribution": "OpenStreetMap contributors · Telangana spatial extract",
            "status": "configured" if os.path.exists(resolve_project_path(settings.TELANGANA_PLACES_DB_PATH)) else "missing_database_file"
        },
        {
            "id": "open_meteo",
            "name": "Open-Meteo Air Quality & Weather (ECMWF CAMS Global)",
            "configured": True,
            "storage_policy": "storable",
            "license": "Copernicus / Open-Meteo Terms",
            "attribution": "ECMWF Copernicus Atmosphere Monitoring Service (~40 km Global Grid)",
            "status": "configured"
        },
        {
            "id": "water_cgwb",
            "name": "Central Ground Water Board (CGWB) & TGWD Assessment",
            "configured": True,
            "storage_policy": "storable",
            "license": "NDSAP India Open Data",
            "attribution": "Ministry of Jal Shakti, CGWB & Ground Water Dept, Govt. of Telangana (2022 baseline and OCS records, 2024 supplementary mandal assessment)",
            "status": "configured"
        },
        {
            "id": "safety_telangana",
            "name": "Telangana Emergency Directory & Police Infrastructure",
            "configured": True,
            "storage_policy": "storable",
            "license": "Public Safety Directory / Official Portals",
            "attribution": "Telangana Police, Fire Services, SHE Teams (1090) & National 112 ERSS",
            "status": "configured"
        },
        {
            "id": "database_persistence",
            "name": (
                "Database Persistence Engine (PostgreSQL - Neon Serverless)"
                if get_database_mode() == "postgresql"
                else "Database Persistence Engine (PostgreSQL Neon / SQLite Local DB)"
            ),
            "configured": True,
            "storage_policy": "storable",
            "license": "Proprietary Application Architecture",
            "attribution": "LocalLens Data Repository (Neon PostgreSQL / SQLite)",
            "status": "configured"
        },
        {
            "id": "payments_razorpay",
            "name": "Razorpay Payment Gateway (Test Mode / Live)",
            "configured": bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET),
            "storage_policy": "storable",
            "license": "Razorpay Merchant Terms",
            "attribution": "Razorpay Software Pvt Ltd",
            "status": "configured" if (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET) else "unconfigured"
        },
        {
            "id": "llm_synthesis",
            "name": f"AI Grounded Synthesis ({settings.LLM_PROVIDER} / {settings.GEMINI_MODEL if settings.LLM_PROVIDER == 'gemini' else settings.LLM_MODEL})",
            "configured": bool(settings.FEATURE_AI and (settings.GEMINI_API_KEY if settings.LLM_PROVIDER == "gemini" else settings.ANTHROPIC_API_KEY)),
            "storage_policy": "storable",
            "license": "Commercial API Terms / Deterministic Engine",
            "attribution": "Google DeepMind / Anthropic / LocalLens Synthesis Engine",
            "status": "configured" if (settings.FEATURE_AI and (settings.GEMINI_API_KEY if settings.LLM_PROVIDER == "gemini" else settings.ANTHROPIC_API_KEY)) else "deterministic_fallback_active"
        },
        {
            "id": "google_maps",
            "name": "Google Maps Platform (optional)",
            "configured": bool(settings.GOOGLE_MAPS_SERVER_KEY),
            "storage_policy": "not_stored",
            "license": "Google Cloud Terms",
            "attribution": "Google Maps Platform (Replaced by OpenFreeMap & MapLibre)",
            "status": "not_required" if not settings.GOOGLE_MAPS_SERVER_KEY else "optional_configured"
        },
        {
            "id": "osm_overpass",
            "name": "OpenStreetMap Overpass API (Fallback Spatial Provider)",
            "configured": True,
            "storage_policy": "storable",
            "license": "ODbL 1.0",
            "attribution": "© OpenStreetMap contributors",
            "status": "configured"
        },
        {
            "id": "crime_ncrb",
            "name": "NCRB Crime in India (City/State Benchmark)",
            "configured": False,
            "storage_policy": "storable",
            "license": "Open Government Data (OGD) India",
            "attribution": "National Crime Records Bureau (NCRB) Ministry of Home Affairs",
            "status": "unavailable"
        }
    ]
    return {"providers": providers}
