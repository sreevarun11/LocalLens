import unittest
import os
import uuid
from pathlib import Path
from unittest.mock import patch
import subprocess
import sys
from fastapi.testclient import TestClient

from tests import app, REPORTS_DIR, TEST_DATA_DIR
from backend.app.auth.tokens import create_access_token
from backend.app.config import settings
from backend.app.db.local_db import (
    get_connection,
    get_database_mode,
    PostgresCursorWrapper,
    DB_PATH
)
from backend.app.db.repository import Repository

client = TestClient(app)

class TestDatabaseAndPersistence(unittest.TestCase):
    def test_01_active_database_mode_and_data_integrity(self):
        """Check persisted data across connections in this run's isolated database."""
        self.assertEqual(get_database_mode(), "sqlite")
        self.assertEqual(Path(DB_PATH).parent, TEST_DATA_DIR)
        user = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        self.assertEqual(Repository.get_user_by_id(user["id"])["username"], user["username"])
        self.assertEqual(Repository.get_credits(user["id"])["credits_remaining"], 3)
        self.assertTrue(Repository.deduct_credit(user["id"]))
        self.assertEqual(Repository.get_credits(user["id"])["credits_remaining"], 2)

    def test_02_postgres_query_translation_and_wrapper(self):
        """Verify PostgresCursorWrapper translates SQLite ? placeholders to PostgreSQL %s placeholders."""
        class MockPgCursor:
            def __init__(self):
                self.last_query = None
                self.last_params = None
                self.rowcount = 1

            def execute(self, query, params=None):
                self.last_query = query
                self.last_params = params

        mock_cur = MockPgCursor()
        wrapper = PostgresCursorWrapper(mock_cur)

        # 1. Query with multiple ? placeholders
        query = "SELECT * FROM users WHERE id = ? AND email = ? AND is_admin = ?"
        params = ("u123", "test@example.com", True)
        wrapper.execute(query, params)

        self.assertEqual(
            mock_cur.last_query,
            "SELECT * FROM users WHERE id = %s AND email = %s AND is_admin = %s",
            "Placeholders must be converted from ? to %s"
        )
        self.assertEqual(mock_cur.last_params, params)

        # 2. Query without params
        wrapper.execute("SELECT COUNT(*) FROM users")
        self.assertEqual(mock_cur.last_query, "SELECT COUNT(*) FROM users")
        self.assertIsNone(mock_cur.last_params)

    def test_03_production_database_fails_loudly_without_silent_fallback(self):
        """Simulate an outage without a real database connection."""
        with patch.object(settings, "ENVIRONMENT", "production"), \
             patch("backend.app.db.local_db.get_database_mode", return_value="postgresql"), \
             patch("psycopg2.connect", side_effect=RuntimeError("connection unavailable")):
            with self.assertRaisesRegex(RuntimeError, "Production database connection failed"):
                get_connection()

    def test_04_ephemeral_filesystem_pdf_regeneration(self):
        """Restore a newly created test snapshot. Never remove an existing PDF."""
        user = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        report_id = str(uuid.uuid4())
        pdf_file = os.path.join(REPORTS_DIR, f"report_{report_id}.pdf")
        self.assertEqual(Path(REPORTS_DIR).parent, TEST_DATA_DIR)
        self.assertFalse(os.path.exists(pdf_file))
        report = Repository.create_report(
            user_id=user["id"], report_id=report_id, title="Regeneration", locality_name="Hyderabad",
            lat=17.4, lng=78.4, comparison_locality_name=None, comparison_lat=None,
            comparison_lng=None, user_profile="family", user_priorities=["education"],
            sections_included=["summary"], verification_hash=uuid.uuid4().hex,
            pdf_storage_path=pdf_file, qr_code_url=f"https://example.org/verify/{report_id}",
            raw_evidence=[], aggregated_metrics={"pdf_context": {"findings": []}}, providers_used=[]
        )
        self.assertIsNotNone(report)
        token = create_access_token(user["id"])
        resp = client.get(f"/api/reports/{report_id}/pdf", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200, f"Expected 200 on PDF download, got {resp.status_code}")
        self.assertEqual(resp.headers.get("content-type"), "application/pdf")

        # Verify valid PDF header
        content = resp.content
        self.assertTrue(content.startswith(b"%PDF"), "Regenerated content must be a valid PDF starting with %PDF")
        self.assertTrue(os.path.exists(pdf_file), "Regenerated PDF file should now exist on disk")

    def test_05_migration_dry_run_script_execution(self):
        """Validate the preflight without reading .env or any external database."""
        result = subprocess.run(
            [sys.executable, "-B", "scripts/migrate_to_postgres.py", "--dry-run", "--offline-source", DB_PATH],
            capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("Target Database: offline", result.stdout)
        self.assertIn("Table 'users':", result.stdout)
        self.assertIn("Table 'payments':", result.stdout)
        self.assertIn("Preflight validation passed successfully", result.stdout)


if __name__ == "__main__":
    unittest.main()
