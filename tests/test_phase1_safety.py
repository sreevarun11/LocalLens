import sqlite3
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from tests import REPORTS_DIR, TEST_DATA_DIR, app
from backend.app.auth.tokens import create_access_token
from backend.app.config import settings
from backend.app.db.local_db import DB_PATH, PostgresConnectionWrapper, check_postgres_schema, get_connection
from backend.app.db.repository import InsufficientReportCredits, Repository


class StartupSafetyTests(unittest.TestCase):
    def test_isolated_storage_survives_production_setting_overrides(self):
        self.assertEqual(Path(DB_PATH).parent, TEST_DATA_DIR)
        self.assertEqual(Path(REPORTS_DIR).parent, TEST_DATA_DIR)
        with patch.object(settings, "ENVIRONMENT", "production"), patch("psycopg2.connect") as connect:
            conn = get_connection()
            self.assertIsInstance(conn, sqlite3.Connection)
            conn.close()
            with patch.object(settings, "DATABASE_URL", "forbidden"):
                with self.assertRaisesRegex(RuntimeError, "external database"):
                    get_connection()
            connect.assert_not_called()

    def test_production_requires_database_before_any_startup_work(self):
        with patch.object(settings, "ENVIRONMENT", "production"), patch("backend.app.main.init_db") as init:
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"), TestClient(app):
                self.fail("Startup should have stopped")
            init.assert_not_called()

    def test_invalid_public_and_cors_origins_rejected(self):
        with patch.object(settings, "ENVIRONMENT", "production"):
            for invalid in ("*", "https://*.example.org", "https://[::1]", "https://localhost",
                            "http://example.org", "https://example.org/path", "https://user@example.org"):
                with self.subTest(origin=invalid):
                    with patch.object(settings, "PUBLIC_BASE_URL", invalid), self.assertRaises(ValueError):
                        settings.get_public_base_url()
                    with patch.object(settings, "CORS_ORIGINS", invalid), self.assertRaises(ValueError):
                        settings.get_cors_origins()

    def test_production_rejects_invalid_or_downgraded_connections(self):
        with patch.object(settings, "ENVIRONMENT", "production"), patch("psycopg2.connect") as connect:
            for target in (" ", "sqlite:///local.db", "postgresql://", "postgresql://db.invalid?sslmode=disable",
                           "postgresql://db.invalid?sslmode=prefer", "postgresql://db.invalid:invalid"):
                with patch.object(settings, "DATABASE_URL", target), self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                    settings.validate_production()
            connect.assert_not_called()

    def test_incomplete_schema_only_triggers_readiness_query(self):
        pg = MagicMock()
        cursor = pg.cursor.return_value
        cursor.fetchall.return_value = [("users",)]
        with patch("backend.app.db.local_db.get_connection", return_value=PostgresConnectionWrapper(pg)):
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                check_postgres_schema()
        cursor.execute.assert_called_once()
        self.assertTrue(cursor.execute.call_args.args[0].strip().startswith("SELECT"))
        pg.commit.assert_not_called()
        pg.close.assert_called_once()

    def test_postgres_startup_checks_schema_without_bootstrapping(self):
        with patch.object(settings, "ENVIRONMENT", "production"), \
             patch.object(settings, "DATABASE_URL", "postgresql://db.invalid/isolated"), \
             patch.object(settings, "PUBLIC_BASE_URL", "https://example.org"), \
             patch("backend.app.main.get_database_mode", return_value="postgresql"), \
             patch("backend.app.main.check_postgres_schema") as check, \
             patch("backend.app.main.init_db") as init, \
             patch.object(Repository, "provision_admin_user") as provision:
            with TestClient(app):
                pass
            check.assert_called_once()
            init.assert_not_called()
            provision.assert_not_called()
            check.side_effect = RuntimeError("offline")
            with self.assertRaisesRegex(RuntimeError, "readiness"), TestClient(app):
                self.fail("Startup should have stopped")
            provision.assert_not_called()

    def test_health_does_not_disclose_connection_exceptions(self):
        with patch("backend.app.api.health.get_connection", side_effect=RuntimeError("private-diagnostic")):
            for url in ("/health", "/api/health"):
                response = TestClient(app).get(url)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("private-diagnostic", response.text)

    def test_bootstrap_never_promotes_or_rotates_existing_accounts(self):
        username, original = uuid.uuid4().hex, uuid.uuid4().hex
        existing = Repository.provision_admin_user(username, original)
        repeated = Repository.provision_admin_user(username, uuid.uuid4().hex)
        self.assertEqual(existing["id"], repeated["id"])
        self.assertIsNotNone(Repository.authenticate_user(username, original))
        ordinary = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        with self.assertRaisesRegex(RuntimeError, "non-admin"):
            Repository.provision_admin_user(ordinary["username"], uuid.uuid4().hex)
        self.assertFalse(Repository.get_user_by_id(ordinary["id"])["is_admin"])


class ReportSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.owner = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        cls.other = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        cls.admin = Repository.provision_admin_user(uuid.uuid4().hex, uuid.uuid4().hex)
        cls.payload = {"locality_name": "Hyderabad", "lat": 17.3616, "lng": 78.4747,
                       "property_context": {"user_notes": "private-test-note"}}

    @staticmethod
    def headers(user):
        return {"Authorization": "Bearer " + create_access_token(user["id"])}

    @staticmethod
    def save_report(user_id):
        return Repository.create_report(
            user_id=user_id, title="Transaction test", locality_name="Hyderabad",
            lat=17.3616, lng=78.4747, comparison_locality_name=None, comparison_lat=None,
            comparison_lng=None, user_profile="family", user_priorities=["healthcare"],
            sections_included=["summary"], verification_hash=uuid.uuid4().hex,
            pdf_storage_path="", qr_code_url="", raw_evidence=[], aggregated_metrics={},
            providers_used=[], property_context={"user_notes": "private-test-note"},
        )

    def test_private_pdf_and_public_verification(self):
        owner_headers = self.headers(self.owner)
        initial = Repository.get_credits(self.owner["id"])["credits_remaining"]
        import segno
        with patch("backend.app.reports.pdf_generator.segno.make", wraps=segno.make) as qr:
            result = self.client.post("/api/reports/generate", json=self.payload, headers=owner_headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["credits_remaining"], initial - 1)
        report_id = result.json()["id"]
        expected = f"https://locallens-teal.vercel.app/verify/{report_id}"
        self.assertEqual(result.json()["verification_url"], expected)
        qr.assert_called_once_with(expected)
        url = result.json()["pdf_url"]
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, headers=self.headers(self.other)).status_code, 404)
        for user, disposition in ((self.owner, "attachment"), (self.admin, "inline")):
            response = self.client.get(url, params={"inline": disposition == "inline"}, headers=self.headers(user))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b"%PDF"))
            self.assertIn(disposition, response.headers["Content-Disposition"])
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertIn("private", response.headers["Cache-Control"])
        verify = self.client.get(f"/api/reports/verify/{report_id}")
        self.assertEqual(verify.status_code, 200)
        self.assertNotIn("private-test-note", verify.text)
        self.assertNotIn(self.owner["id"], verify.text)
        self.assertNotIn("pdf_storage_path", self.client.get("/api/reports", headers=owner_headers).text)

    def test_authorization_precedes_snapshot_regeneration(self):
        report = self.save_report(self.other["id"])
        url = f"/api/reports/{report['id']}/pdf?inline=true"
        with patch("backend.app.api.reports._regenerate_pdf_from_snapshot") as regenerate:
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, headers=self.headers(self.owner)).status_code, 404)
            regenerate.assert_not_called()

    def test_concurrent_generation_never_spends_the_last_credit_twice(self):
        user_id = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)["id"]
        self.assertTrue(Repository.deduct_credit(user_id))
        self.assertTrue(Repository.deduct_credit(user_id))
        barrier = Barrier(6)

        def attempt():
            barrier.wait(timeout=10)
            try:
                return self.save_report(user_id)["credits_remaining"]
            except InsufficientReportCredits:
                return "insufficient"

        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = [f.result() for f in [pool.submit(attempt) for _ in range(6)]]
        self.assertCountEqual(outcomes, [0] + ["insufficient"] * 5)
        self.assertEqual(len(Repository.get_user_reports(user_id)), 1)
        self.assertEqual(Repository.get_credits(user_id)["credits_used"], 3)
        self.assertFalse(Repository.deduct_credit(user_id))

    def test_late_failures_rollback_report_snapshot_and_charge(self):
        user_id = self.owner["id"]
        before = Repository.get_credits(user_id)
        reports = Repository.get_user_reports(user_id)
        for table in ("report_data_snapshots", "report_properties"):
            with self.subTest(table=table):
                conn = get_connection()
                self.assertIsInstance(conn, sqlite3.Connection)
                denied = []

                def authorize(action, name, column, db, source):
                    if action == sqlite3.SQLITE_INSERT and name == table:
                        denied.append(name)
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK

                conn.set_authorizer(authorize)
                with patch("backend.app.db.repository.get_connection", return_value=conn):
                    self.assertIsNone(self.save_report(user_id))
                self.assertTrue(denied)
                self.assertEqual(Repository.get_credits(user_id), before)
                self.assertEqual(Repository.get_user_reports(user_id), reports)

    def test_unsaved_pdfs_are_discarded(self):
        before = set(Path(REPORTS_DIR).iterdir())
        with patch.object(Repository, "create_report", side_effect=[None, InsufficientReportCredits()]):
            for expected in (500, 402):
                response = self.client.post("/api/reports/generate", json=self.payload, headers=self.headers(self.owner))
                self.assertEqual(response.status_code, expected)
                self.assertEqual(set(Path(REPORTS_DIR).iterdir()), before)
