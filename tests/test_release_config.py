"""Exercise the release entry point without a database, service or .env file."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests import settings
from scripts.start_release import release_database, validate_runtime


class ReleaseBoundaries(unittest.TestCase):
    def setUp(self):
        self.env = {
            "DEPLOYMENT_TIER": "staging", "ENVIRONMENT": "production",
            "EXPECTED_DATABASE_HOST": "staging.invalid",
            "STAGING_DATABASE_URL": "postgresql://staging.invalid/local?sslmode=require",
        }

    def test_one_explicit_destination(self):
        with patch("psycopg2.connect") as connect:
            self.assertTrue(release_database(self.env))
            for changes in (
                {"ENVIRONMENT": "development"}, {"DEPLOYMENT_TIER": "production"},
                {"EXPECTED_DATABASE_HOST": "other.invalid"}, {"DATABASE_URL": "ambiguous"},
                {"PGHOSTADDR": "127.0.0.1"}, {"PRODUCTION_DATABASE_URL": "ambiguous"},
                {"STAGING_DATABASE_URL": "postgresql://staging.invalid/local?sslmode=disable"},
                {"STAGING_DATABASE_URL": self.env["STAGING_DATABASE_URL"] + "&hostaddr=127.0.0.1"},
                {"STAGING_DATABASE_URL": self.env["STAGING_DATABASE_URL"] + "&host=other.invalid"},
            ):
                with self.assertRaises(RuntimeError):
                    release_database({**self.env, **changes})
            connect.assert_not_called()

    def test_deployments_cannot_mix_payment_modes_or_bootstrap(self):
        config = settings.model_copy(update={
            "ENVIRONMENT": "production", "FEATURE_PAYMENTS": False,
            "DATABASE_URL": self.env["STAGING_DATABASE_URL"],
            "JWT_SECRET": uuid4().hex + uuid4().hex,
            "PUBLIC_BASE_URL": "https://staging.invalid",
            "OSRM_BASE_URL": "https://routing.invalid",
        })
        validate_runtime(config, "staging")
        for change in ({"FEATURE_PAYMENTS": True}, {"BOOTSTRAP_ADMIN": True},
                       {"DEMO_SNAPSHOT_MODE": True}, {"OSRM_BASE_URL": "http://routing.invalid"}):
            with self.assertRaises(RuntimeError):
                validate_runtime(config.model_copy(update=change), "staging")
        for tier in ("production", "staging"):
            mode = "live" if tier == "production" else "test"
            gateway = config.model_copy(update={
                "FEATURE_PAYMENTS": True,
                "RAZORPAY_KEY_ID": f"rzp_{mode}_" + uuid4().hex,
                "RAZORPAY_KEY_SECRET": uuid4().hex,
                "RAZORPAY_WEBHOOK_SECRET": uuid4().hex,
            })
            validate_runtime(gateway, tier)
            with self.assertRaises(RuntimeError):
                validate_runtime(gateway, "production" if tier == "staging" else "staging")
