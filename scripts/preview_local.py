"""Loopback-only interactive preview. Never run a hosted migration or use a configured DB."""
import logging
import os
from pathlib import Path
from unittest.mock import patch


def main():
    os.environ["ENVIRONMENT"] = "test"
    os.environ["LOCALLENS_LIVE_TESTS"] = "0"
    logging.disable(logging.CRITICAL)
    with patch("psycopg2.connect", side_effect=RuntimeError("PostgreSQL disabled in preview")):
        from dotenv import dotenv_values
        import uvicorn
        from backend.app.config import PROJECT_ROOT, TEST_DATA_DIR, settings
        from backend.app.db.local_db import DB_PATH, get_database_mode

        if (settings.ENVIRONMENT != "test" or settings.DATABASE_URL or not TEST_DATA_DIR
                or get_database_mode() != "sqlite" or Path(DB_PATH).resolve().parent != TEST_DATA_DIR.resolve()):
            raise RuntimeError("Isolated local storage required")
        settings.GOOGLE_CLIENT_ID = dotenv_values(PROJECT_ROOT / ".env", interpolate=False).get("GOOGLE_CLIENT_ID")
        from backend.app.main import app
        from backend.app.api.reports import REPORTS_DIR

        if not Path(REPORTS_DIR).resolve().is_relative_to(TEST_DATA_DIR.resolve()):
            raise RuntimeError("Temporary report storage required")

        # Allow only the public Google failure codes. Never print URLs, bodies or exception details.
        class SignInStatus(logging.Handler):
            def emit(self, record):
                if record.msg == "Google sign-in status=%d code=%s" and len(record.args) == 2:
                    status, code = record.args
                    if isinstance(status, int) and code in {
                        "GOOGLE_CONFIG", "GOOGLE_TOKEN", "GOOGLE_KEYS", "GOOGLE_PROOF", "GOOGLE_LINK",
                        "GOOGLE_CONFLICT", "GOOGLE_SCHEMA", "GOOGLE_SESSION", "GOOGLE_ACCOUNT",
                    }:
                        print(f"Google sign-in {status} {code}", flush=True)

        root = logging.getLogger()
        root.handlers[:] = [logging.NullHandler()]
        log = logging.getLogger("locallens.google")
        log.handlers[:] = [SignInStatus()]
        log.propagate = False
        log.setLevel(logging.WARNING)
        logging.disable(logging.NOTSET)

        @app.middleware("http")
        async def check_session(request, call_next):
            response = await call_next(request)
            if request.url.path == "/api/auth/me":
                print(f"LocalLens session check {response.status_code}", flush=True)
            elif request.url.path == "/api/auth/google" and response.status_code in (200, 422, 429, 500):
                print(f"Google sign-in {response.status_code}", flush=True)
            return response

        print("LocalLens temporary API at http://127.0.0.1:8000", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, log_config=None)


if __name__ == "__main__":
    main()
