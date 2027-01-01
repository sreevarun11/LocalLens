"""Start a packaged release only after checking its destination. Never migrate or seed."""
import os
from urllib.parse import urlsplit

from psycopg2.extensions import parse_dsn


def release_database(env):
    tier = env.get("DEPLOYMENT_TIER")
    if tier not in ("staging", "production") or env.get("ENVIRONMENT") != "production":
        raise RuntimeError("Set a release tier and enable production safeguards.")
    selected = tier.upper() + "_DATABASE_URL"
    other = "STAGING_DATABASE_URL" if tier == "production" else "PRODUCTION_DATABASE_URL"
    if env.get(other) or env.get("DATABASE_URL") or any(env.get(k) for k in ("PGHOSTADDR", "PGSERVICE")):
        raise RuntimeError("Remove ambiguous database settings from this service.")
    target = env.get(selected, "")
    host = env.get("EXPECTED_DATABASE_HOST", "").strip().lower()
    try:
        parsed = urlsplit(target)
        params = parse_dsn(target)
        valid = (
            parsed.scheme in ("postgresql", "postgres") and host and "," not in host
            and parsed.hostname == host == params.get("host", "").lower()
            and params.get("sslmode") in ("require", "verify-ca", "verify-full")
            and not {"hostaddr", "service"}.intersection(params)
        )
    except Exception:
        valid = False
    if not valid:
        raise RuntimeError("Check the selected database, expected host and TLS settings.")
    return target


def validate_runtime(config, tier):
    config.validate_production()
    if not config.JWT_SECRET or len(config.JWT_SECRET.strip()) < 32:
        raise RuntimeError("A dedicated release signing key is required.")
    if config.ENVIRONMENT != "production" or config.BOOTSTRAP_ADMIN or config.DEMO_SNAPSHOT_MODE:
        raise RuntimeError("Release mode forbids test settings, demo mode and account provisioning.")
    if config.REPORT_PRICE_PAISE <= 0 or config.AI_DAILY_LIMIT_PER_USER < 0:
        raise RuntimeError("Check the report price and daily AI quota.")
    if not config.OSRM_BASE_URL.startswith("https://"):
        raise RuntimeError("Configure a secure routing endpoint for releases.")
    credentials = (config.RAZORPAY_KEY_ID, config.RAZORPAY_KEY_SECRET, config.RAZORPAY_WEBHOOK_SECRET)
    if config.FEATURE_PAYMENTS or any(credentials):
        prefix = "rzp_test_" if tier == "staging" else "rzp_live_"
        if not all(credentials) or not credentials[0].startswith(prefix):
            raise RuntimeError("Check the checkout and webhook credentials for this tier.")


def main():
    # Do not import application code until the tier is selected. Do not log
    # connection strings or third-party validation errors.
    try:
        os.environ["DATABASE_URL"] = release_database(os.environ)
        if not os.environ.get("PUBLIC_BASE_URL"):
            raise RuntimeError("Set the verification origin for this release tier.")
        from backend.app.config import settings
        validate_runtime(settings, os.environ["DEPLOYMENT_TIER"])
        port = int(os.environ.get("PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit("Invalid release settings. Check the deployment guide.") from None
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    main()
