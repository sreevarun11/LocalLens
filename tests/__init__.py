"""Shared entry point for package, direct-module and unittest discovery runs."""
import os
from unittest import skipUnless
from unittest.mock import patch

import httpx

# Select a disposable database before any application settings can load .env.
os.environ["ENVIRONMENT"] = "test"

# Fail before DNS or authentication even if a future test bypasses get_connection.
# The separate PostgreSQL runner owns its private Unix socket connector.
patch("psycopg2.connect", side_effect=RuntimeError("External database connections are disabled in tests.")).start()

from backend.app.config import TEST_DATA_DIR, settings

if TEST_DATA_DIR is None or settings.ENVIRONMENT != "test" or settings.DATABASE_URL:
    raise RuntimeError("Tests require a fresh process with isolated storage.")

live_providers = os.getenv("LOCALLENS_LIVE_TESTS") == "1"
requires_live_provider = skipUnless(live_providers, "Requires opt-in public provider access")

if not live_providers:
    # Keep the in-process ASGI client and local datasets usable. Requests to
    # external providers exercise the existing outage paths in offline runs.
    def _offline(transport, request):
        raise httpx.ConnectError("Offline test run", request=request)

    async def _offline_async(transport, request):
        _offline(transport, request)

    patch.object(httpx.HTTPTransport, "handle_request", _offline).start()
    patch.object(httpx.AsyncHTTPTransport, "handle_async_request", _offline_async).start()

from backend.app.db.local_db import init_db
from backend.app.main import app
from backend.app.api.reports import REPORTS_DIR

# Many legacy tests use TestClient outside a lifespan context.
init_db()
