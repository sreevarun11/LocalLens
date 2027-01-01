"""Only the Google signature verifier is substituted. Use real account and session transactions."""
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from fastapi.testclient import TestClient
from tests import app, settings
from backend.app.api import auth
from backend.app.auth.tokens import decode_access_token
from backend.app.db import repository
from backend.app.db.repository import Repository


class GoogleSignIn(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        audience = uuid.uuid4().hex
        self.claims = dict(iss="https://accounts.google.com", aud=audience, exp=int(time.time()) + 1800,
                           email=uuid.uuid4().hex + "@example.invalid", email_verified=True,
                           sub=uuid.uuid4().hex)
        self.email = self.claims["email"]
        self.password = uuid.uuid4().hex
        self.credential = uuid.uuid4().hex
        self.enterContext(patch.object(settings, "GOOGLE_CLIENT_ID", audience))
        self.enterContext(patch.dict(auth._failed_login_attempts, clear=True))
        self.verify = self.enterContext(patch.object(auth.id_token, "verify_oauth2_token", return_value=self.claims))

    def login(self, **kwargs):
        return self.client.post("/api/auth/google", json={"credential": self.credential, **kwargs})

    def local(self, admin=False):
        return Repository.create_user(email=self.email, password=self.password, is_admin=admin)

    def test_new_account_session_and_return(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        user_id = data["user"]["id"]
        self.assertFalse(data["user"]["is_admin"])
        self.assertNotIn("google_sub", data["user"])
        self.assertNotIn(self.credential, response.text)
        self.assertEqual(data["credits"]["credits_remaining"], 3)
        self.assertEqual(data["token_type"], "bearer")
        token = data["access_token"]
        self.assertTrue(Repository.is_session_valid(token))
        self.assertEqual(decode_access_token(token)["sub"], user_id)
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).json()["user"]["id"], user_id)
        self.assertTrue(Repository.deduct_credit(user_id))
        self.claims["email"] = uuid.uuid4().hex + "@example.invalid"
        returning = self.login().json()
        self.assertEqual(returning["user"]["id"], user_id)
        self.assertEqual(returning["credits"]["credits_remaining"], 2)
        self.assertNotEqual(token, returning["access_token"])
        self.client.post("/api/auth/logout", headers=headers)
        self.assertFalse(Repository.is_session_valid(token))
        self.assertTrue(Repository.is_session_valid(returning["access_token"]))

    def test_password_and_recovery_are_disabled_for_google_only(self):
        user = self.login().json()["user"]
        response = self.client.post("/api/auth/login", json={"email": self.email, "password": self.password})
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(Repository.regenerate_recovery_codes(user["id"], self.password)[0])
        self.assertFalse(Repository.recover_password(self.email, uuid.uuid4().hex, self.password)[0])
        with closing(repository.get_connection()) as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id = ?", (user["id"],))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_browser_client_must_match_and_never_controls_audience(self):
        mismatch = self.login(client_id=uuid.uuid4().hex)
        self.assertEqual(mismatch.status_code, 503)
        self.assertEqual(mismatch.json()["error"]["code"], "GOOGLE_CONFIG")
        self.verify.assert_not_called()
        self.assertEqual(self.login(client_id=self.claims["aud"]).status_code, 200)
        self.assertEqual(self.verify.call_args.kwargs["audience"], self.claims["aud"])

    def test_verification_outage_and_session_errors_are_sanitized(self):
        self.verify.side_effect = auth.TransportError(self.credential)
        with self.assertLogs("locallens.google") as logs:
            response = self.login()
        self.assertEqual(response.json()["error"]["code"], "GOOGLE_KEYS")
        self.assertNotIn(self.credential, response.text + str(logs.output))
        self.verify.side_effect = None
        with patch.object(Repository, "create_session", return_value=False):
            response = self.login()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "GOOGLE_SESSION")
        self.assertEqual(self.login().json()["credits"]["credits_remaining"], 3)

    def test_account_storage_failure_is_distinct_from_session_failure(self):
        with patch.object(Repository, "create_or_link_google_user", side_effect=RuntimeError(self.credential)), \
                self.assertLogs("locallens.google") as logs:
            response = self.login()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "GOOGLE_ACCOUNT")
        self.assertNotIn(self.credential, response.text + str(logs.output))

    def test_not_configured(self):
        with patch.object(settings, "GOOGLE_CLIENT_ID", None):
            self.assertEqual(self.login().status_code, 503)
            self.verify.assert_not_called()

    def test_invalid_token_and_rate_limit(self):
        self.verify.side_effect = ValueError(self.credential)
        for _ in range(auth.MAX_FAILED_LOGIN_ATTEMPTS):
            result = self.login()
            self.assertEqual(result.status_code, 401)
            self.assertNotIn(self.credential, result.text)
        self.assertEqual(self.login().status_code, 429)
        malformed = self.client.post("/api/auth/google", json={"credential": [self.credential]})
        self.assertEqual(malformed.status_code, 422)
        self.assertNotIn(self.credential, malformed.text)

    def test_reject_invalid_claims(self):
        for field, value in (("email_verified", False), ("email_verified", "true"), ("email_verified", 1),
                             ("iss", "example.invalid"), ("aud", "other"), ("exp", 1), ("sub", ""),
                             ("sub", " x"), ("sub", None), ("email", "no-address")):
            with self.subTest(field=field), patch.dict(self.claims, {field: value}):
                auth._failed_login_attempts.clear()
                self.assertEqual(self.login().status_code, 401)

    def test_secure_link_keeps_balance_password_and_recovery(self):
        owner = self.local()
        Repository.deduct_credit(owner["id"])
        self.claims["email"] = " " + self.email.upper() + " "
        self.assertEqual(self.login().status_code, 409)
        self.assertEqual(self.login(current_password=uuid.uuid4().hex).status_code, 401)
        self.assertIsNone(Repository.get_user_by_google_sub(self.claims["sub"]))
        linked = self.login(current_password=self.password).json()
        self.assertEqual(linked["user"]["id"], owner["id"])
        self.assertEqual(linked["credits"]["credits_remaining"], 2)
        local = self.client.post("/api/auth/login", json={"email": self.email, "password": self.password})
        self.assertEqual(local.status_code, 200)
        new = uuid.uuid4().hex
        self.assertTrue(Repository.recover_password(self.email, owner["recovery_codes"][0], new)[0])
        self.assertIsNotNone(Repository.authenticate_user(self.email, new))
        self.assertEqual(self.login().json()["user"]["id"], owner["id"])

    def test_no_conflicting_subject(self):
        user = self.login().json()["user"]
        original_sub = self.claims["sub"]
        self.claims["sub"] = uuid.uuid4().hex
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(Repository.get_user_by_google_sub(original_sub)["id"], user["id"])
        self.assertIsNone(Repository.get_user_by_google_sub(self.claims["sub"]))

    def test_never_link_admin(self):
        self.local(admin=True)
        self.assertEqual(self.login(current_password=self.password).status_code, 401)
        self.assertIsNone(Repository.get_user_by_google_sub(self.claims["sub"]))

    def test_concurrent_registration(self):
        def sign_in(_):
            with closing(TestClient(app)) as client:
                response = client.post("/api/auth/google", json={"credential": self.credential})
                self.assertEqual(response.status_code, 200)
                return response.json()["user"]["id"]

        with ThreadPoolExecutor(max_workers=5) as pool:
            ids = set(pool.map(sign_in, range(5)))
        self.assertEqual(len(ids), 1)
        user_id = ids.pop()
        with closing(repository.get_connection()) as conn:
            cur = conn.cursor()
            for table, key in (("profiles", "id"), ("user_preferences", "user_id"), ("report_credits", "user_id")):
                cur.execute(f"SELECT COUNT(*) FROM {table} WHERE {key} = ?", (user_id,))
                self.assertEqual(cur.fetchone()[0], 1)
            cur.execute("SELECT COUNT(*) FROM users WHERE email = ?", (self.email,))
            self.assertEqual(cur.fetchone()[0], 1)
        self.assertEqual(Repository.get_credits(user_id)["credits_remaining"], 3)

    def test_account_creation_rolls_back(self):
        with patch.object(repository, "_create_account_rows", side_effect=RuntimeError):
            self.assertEqual(self.login().status_code, 503)
        self.assertIsNone(Repository.get_user_by_google_sub(self.claims["sub"]))
        self.assertEqual(self.login().json()["credits"]["credits_remaining"], 3)
