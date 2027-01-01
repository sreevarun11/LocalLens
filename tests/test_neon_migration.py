import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from tests import app
from backend.app.config import settings
from backend.app.db.local_db import _pg_connect_kwargs
from backend.app.db.repository import Repository
from backend.app.auth.tokens import create_access_token

client = TestClient(app)


class TestNeonMigration(unittest.TestCase):
    def test_removed_unused_supabase_settings_fields(self):
        for field in (
            "SUPABASE_URL",
            "SUPABASE_ANON_KEY",
            "SUPABASE_SERVICE_ROLE_KEY",
            "SUPABASE_SECRET_KEY",
            "SUPABASE_PUBLISHABLE_KEY",
        ):
            self.assertFalse(hasattr(settings, field), f"Unused {field} should be removed from Settings")

    def test_jwt_secret_priority_and_legacy_fallback(self):
        with patch.object(settings, "ENVIRONMENT", "production"):
            with patch.object(settings, "JWT_SECRET", "primary_neon_jwt_secret_at_least_32_chars_long"), \
                 patch.object(settings, "SUPABASE_JWT_SECRET", "legacy_supabase_jwt_secret_at_least_32_chars"):
                self.assertEqual(settings.get_jwt_secret(), "primary_neon_jwt_secret_at_least_32_chars_long")

            with patch.object(settings, "JWT_SECRET", ""), \
                 patch.object(settings, "SUPABASE_JWT_SECRET", "legacy_supabase_jwt_secret_at_least_32_chars"):
                self.assertEqual(settings.get_jwt_secret(), "legacy_supabase_jwt_secret_at_least_32_chars")

    def test_neon_pg_connect_kwargs_timeout_tls_and_channel_binding(self):
        # Plain Neon host without query string gets 10s timeout + sslmode=require
        kw_plain = _pg_connect_kwargs("postgresql://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb")
        self.assertEqual(kw_plain["connect_timeout"], 10)
        self.assertEqual(kw_plain["sslmode"], "require")

        # Neon URL with sslmode=require&channel_binding=require preserves both cleanly
        kw_cb = _pg_connect_kwargs(
            "postgresql://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
        )
        self.assertEqual(kw_cb["connect_timeout"], 10)
        self.assertEqual(kw_cb["sslmode"], "require")

        # Neon URL with channel_binding=require but missing sslmode defaults sslmode=require
        kw_cb_only = _pg_connect_kwargs(
            "postgresql://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb?channel_binding=require"
        )
        self.assertEqual(kw_cb_only["connect_timeout"], 10)
        self.assertEqual(kw_cb_only["sslmode"], "require")

        # Non-TLS local PostgreSQL keeps localhost clean without forcing sslmode
        kw_local = _pg_connect_kwargs("postgresql://postgres:pass@127.0.0.1:5432/locallens")
        self.assertEqual(kw_local["connect_timeout"], 10)
        self.assertNotIn("sslmode", kw_local)

    def test_admin_diagnostics_and_health_reflect_neon_without_supabase(self):
        admin_user = Repository.provision_admin_user(settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD)
        self.assertIsNotNone(admin_user)
        token = create_access_token(admin_user["id"], admin_user["username"], True, is_admin=True)
        resp = client.get("/api/admin/diagnostics", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        diag = resp.json()
        self.assertNotIn("supabase_configured", diag["integrations"])
        self.assertIn("postgresql_configured", diag["integrations"])
        self.assertIn("provider", diag["database"])

        health_resp = client.get("/api/health/providers")
        self.assertEqual(health_resp.status_code, 200)
        providers = {p["id"]: p for p in health_resp.json()["providers"]}
        self.assertIn("Neon", providers["database_persistence"]["name"])
        self.assertNotIn("supabase", health_resp.text.lower())


if __name__ == "__main__":
    unittest.main()
