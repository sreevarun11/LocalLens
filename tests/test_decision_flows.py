"""Offline account and shortlist integration tests. Always enter through tests first."""
from concurrent.futures import ThreadPoolExecutor
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from tests import app, settings
from backend.app.api import auth
from backend.app.auth.tokens import create_access_token
from backend.app.db.repository import Repository
from backend.app.providers import local_search


class Shortlist(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.owner = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        other = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        self.headers = {"Authorization": "Bearer " + create_access_token(self.owner["id"])}
        self.other = {"Authorization": "Bearer " + create_access_token(other["id"])}
        self.place = local_search.details("pin_500100")
        self.url = "/api/saved-locations"

    def test_private_progress_and_reopening(self):
        p = self.place
        payload = dict(locality_name=p.name, lat=p.lat, lng=p.lng, postal_place_id=p.place_id, radius_m=1000)
        saved = self.client.post(self.url, headers=self.headers, json=payload).json()
        path = self.url + "/" + saved["id"]
        checks = {"completed": ["vos_water_supply"]}
        self.assertEqual(self.client.put(path + "/visit", headers=self.other, json=checks).status_code, 404)
        self.assertEqual(self.client.put(path + "/visit", json=checks).status_code, 401)
        self.assertEqual(self.client.put(path + "/visit", headers=self.headers, json={"completed": ["invalid"]}).status_code, 422)
        self.assertEqual(self.client.put(path + "/visit", headers=self.headers, json=checks).status_code, 200)
        self.assertEqual(self.client.put(path, headers=self.headers, json={"notes": "Ask about supply hours"}).status_code, 200)
        self.assertEqual(self.client.post(self.url, headers=self.headers, json=payload).json()["id"], saved["id"])
        rows = self.client.get(self.url, headers=self.headers).json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["visit_checks"], checks["completed"])
        self.assertEqual(rows[0]["notes"], "Ask about supply hours")
        self.assertEqual(rows[0]["radius_m"], 1000)
        self.assertEqual(rows[0]["postal_place_id"], p.place_id)
        self.assertEqual(self.client.get(self.url, headers=self.other).json(), [])
        self.assertEqual(self.client.delete(path, headers=self.other).status_code, 404)
        self.assertEqual(self.client.delete(path, headers=self.headers).status_code, 200)

    def test_comparison_uses_selected_radius_and_links_both_points(self):
        second = local_search.details("pin_500032")
        for p in (self.place, second):
            Repository.add_saved_location(self.owner["id"], p.name, p.lat, p.lng)
        payload = dict(locality_name=self.place.name, lat=self.place.lat, lng=self.place.lng,
                       comparison_locality_name=second.name, comparison_lat=second.lat, comparison_lng=second.lng,
                       radius_m=500, user_priorities=["parks", "education"])
        result = self.client.post("/api/reports/generate", json=payload, headers=self.headers)
        self.assertEqual(result.status_code, 200)
        report_id = result.json()["id"]
        saved = self.client.get(self.url, headers=self.headers).json()
        self.assertEqual([row["report_ids"] for row in saved], [[report_id], [report_id]])
        report = Repository.get_report_by_id_for_user(report_id, self.owner["id"])
        context = report["snapshot"]["aggregated_metrics"]["pdf_context"]
        self.assertEqual(context["radius_m"], 500)
        self.assertEqual(context["amenity_rows"][0]["category"], "parks")
        self.assertIsNone(context["comparison_data"]["total_amenities"])
        for row in context["amenity_rows"]:
            if row["nearest_m"] is not None:
                self.assertLessEqual(row["nearest_m"], 500)
        for distance in context["comparison_data"]["nearest_by_category"].values():
            if distance is not None:
                self.assertLessEqual(distance, 500)

    def test_concurrent_duplicate_saves(self):
        def save(_):
            p = self.place
            return Repository.add_saved_location(self.owner["id"], p.name, p.lat, p.lng)["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(len(set(pool.map(save, range(4)))), 1)
        self.assertEqual(len(Repository.get_saved_locations(self.owner["id"])), 1)


class SignedGoogleFlow(unittest.TestCase):
    def test_real_verifier_with_local_certificate_and_temporary_session(self):
        # Exercise the installed Google JWT verifier without internet access.
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from jose import jwt

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        audience = uuid.uuid4().hex
        now = int(time.time())
        claims = dict(iss="https://accounts.google.com", aud=audience, exp=now + 300,
                      iat=now + 5, email_verified=True, email=uuid.uuid4().hex + "@example.invalid", sub=uuid.uuid4().hex)
        with patch.object(auth.id_token, "_fetch_certs", return_value={"test": pem}), \
             patch.object(settings, "GOOGLE_CLIENT_ID", audience), TestClient(app) as client:
            def submit(**overrides):
                credential = jwt.encode({**claims, **overrides}, key, algorithm="RS256", headers={"kid": "test"})
                return client.post("/api/auth/google", json={"credential": credential, "client_id": audience})

            self.assertEqual(submit(aud=uuid.uuid4().hex).status_code, 401)
            self.assertEqual(submit(iat=now - 300, exp=now - 1).status_code, 401)
            response = submit()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["credits"]["credits_remaining"], 3)
            self.assertEqual(client.get("/api/auth/me", headers={
                "Authorization": "Bearer " + response.json()["access_token"]}).status_code, 200)
