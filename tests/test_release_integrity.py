"""Offline invariants for the evidence, report and reconciliation paths."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock, patch
import uuid

from fastapi.testclient import TestClient

from tests import app, REPORTS_DIR, TEST_DATA_DIR
from backend.app.ai.claim_validator import ClaimValidator
from backend.app.api.ai import llm_service, SYNTHESIS_CACHE
from backend.app.auth.tokens import create_access_token
from backend.app.config import settings
from backend.app.db.repository import Repository
from backend.app.evidence.builder import EvidenceBuilder
from backend.app.evidence.comparison import ComparisonEngine
from backend.app.evidence.personalization import PersonalizationEngine
from backend.app.providers.environment import TelanganaWaterQualityProvider
from backend.app.schemas.base import Coverage, DataSourceInfo, EvidenceItem, ModuleResult
from backend.app.schemas.location import PlacesData
from backend.app.schemas.modules import AirQualityData


def search(status="available", **kwargs):
    return ModuleResult[PlacesData](
        module="places", status=status, data=PlacesData(radius_m=300, **kwargs),
        provenance_kind="map_listing", sources=[DataSourceInfo(name="OpenStreetMap")],
        coverage=Coverage(radius_m=300, granularity="nearby_place"),
    )


class IntelligenceIntegrity(unittest.TestCase):
    def test_failed_empty_and_zero_aqi(self):
        env = ModuleResult[AirQualityData](
            module="environment", status="limited", data=AirQualityData(aqi=0),
            measured_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            provenance_kind="modeled_estimate", sources=[DataSourceInfo(name="Open-Meteo")],
            coverage=Coverage(granularity="city"),
        )
        for failure in (None, search("error"), search("unavailable")):
            summary = ComparisonEngine.compare_localities(
                "A", "B", failure, search("unavailable", query_completed=True),
                env, env, None, None, None, None, priorities=["education"], radius_m=300,
            )
            count = next(row for row in summary.rows if row.metric == "count_within_radius")
            self.assertEqual((count.val_a, count.val_b, count.comparability), (None, 0, "not_comparable"))
            self.assertFalse(summary.key_differences)
            air = next(r for r in summary.rows if r.metric == "aqi")
            self.assertEqual((air.val_a, air.val_b, air.comparability), (0, 0, "comparable"))

        for time in (None, datetime(2026, 1, 2, tzinfo=timezone.utc)):
            other = env.model_copy(update={"measured_at": time})
            for left in (env, other) if time is None else (env,):
                summary = ComparisonEngine.compare_localities(
                    "A", "B", None, None, left, other, None, None, None, None)
                self.assertEqual(next(r for r in summary.rows if r.metric == "aqi").comparability, "not_comparable")

    def test_full_counts_survive_marker_cap_and_small_survey(self):
        result = search("limited", cap_reached=True, counts_complete=True,
                        counts_by_category={"education": 15}, nearest_by_category={"education": 80})
        items, _ = EvidenceBuilder.build_evidence(locality_key="a", places_res=result)
        facts = {it.metric: it for it in items if it.module == "education"}
        self.assertEqual(facts["count_within_radius"].value, 15)
        self.assertEqual(facts["nearest_distance_m"].value, 80)
        self.assertNotIn("ring_500m_count", facts)
        self.assertNotIn("ring_1000m_count", facts)

    def test_unrelated_lifestyle_item_cannot_support_a_school(self):
        items, gaps = EvidenceBuilder.build_evidence(locality_key="a", places_res=search(
            counts_by_category={"lifestyle": 1}, nearest_by_category={"lifestyle": 80},
            surveyed_categories=["lifestyle"]))
        findings, _, _ = PersonalizationEngine.evaluate(items, gaps, "family", ["education", "parks"])
        self.assertTrue(all(f.metric_value is None for f in findings))

    def test_water_vintages_and_missing_classification(self):
        provider = TelanganaWaterQualityProvider()
        # Use the repository's complete 2024 registry separately from 2022 OCS records.
        with patch.dict(provider._dataset, {"ocs_mandals": {}}):
            result = asyncio.run(provider.get_water_quality(17.5000, 78.5100, locality="Alwal"))
        self.assertEqual((result.data.category_year, result.data.district_year), (2024, 2022))
        items, _ = EvidenceBuilder.build_evidence(locality_key="a", water_res=result)
        facts = {i.metric:i for i in items if i.module == "water"}
        self.assertIn("2024", facts["assessment_category"].reporting_period)
        self.assertIn("2022", facts["district_stage_of_extraction_pct"].reporting_period)
        with patch.object(provider, "_find_district_record", return_value=("Hyderabad", {"dt_code":"536"})):
            incomplete = asyncio.run(provider.get_water_quality(17.385, 78.4867))
            self.assertIsNone(incomplete.data.assessment_category)
            self.assertEqual(incomplete.status, "limited")

    def test_exact_claims_and_untrusted_output(self):
        item = EvidenceItem(id="a", locality_key="a", module="education", metric="nearest_distance_m",
                            value=100, unit="m", radius_m=1500, provenance_kind="map_listing",
                            granularity="nearby_place", source=DataSourceInfo(name="Map"), fetched_at=datetime.now(timezone.utc))
        for text in ("Nearest school is 1m away.", "Nearest school is 103m away.",
                     "Nearest school is 1500m away.", "Nearest school is Atlantis.", "Found 100 schools."):
            valid, _ = ClaimValidator.validate_statement({"text":text,"evidence_ids":["a"]},{"a":item},set(),set())
            self.assertFalse(valid, text)
        for raw in ([], {"headline":"Best area", "sections":[]}, {"headline":"Evidence Summary", "sections":[None]}):
            self.assertFalse(ClaimValidator.validate_response(raw, [item], [], ["A"])[1])

    def test_quota_is_atomic(self):
        subject = uuid.uuid4().hex
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: Repository.reserve_ai_request(subject, 2), range(6)))
        self.assertEqual(sum(results), 2)

    def test_model_cache_preferences_and_quota_fallback(self):
        client = TestClient(app)
        payload = {"locality_name": "Hyderabad", "locality_key": "a", "priorities": ["education"],
                   "places": search(counts_by_category={"education":1},
                                    nearest_by_category={"education":100}).model_dump(mode="json")}
        raw = {"headline":"Available Evidence Summary", "sections":[{"priority":"education", "statements":[
            {"kind":"observation", "text":"Nearest school is 100m away.", "evidence_ids":["a:education:nearest_distance_m"]}]}]}
        with patch.dict(SYNTHESIS_CACHE, clear=True), patch.object(llm_service,"configured",return_value=True), \
             patch.object(llm_service,"generate_summary",new=AsyncMock(return_value=raw)) as generate, \
             patch.object(Repository,"reserve_ai_request", side_effect=[True,False]) as reserve:
            for _ in range(2):
                self.assertEqual(client.post("/api/ai/summarize",json=payload).json()["mode"], "ai_grounded")
            payload["distance_preferences"] = [{"priority":"education", "preferred_distance_m":500}]
            response = client.post("/api/ai/summarize",json=payload)
            self.assertEqual(response.json()["mode"], "deterministic_fallback")
            self.assertEqual(reserve.call_count, 2)
            generate.assert_awaited_once()


class ArchiveAndPayments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.owner = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        cls.auth = {"Authorization": "Bearer " + create_access_token(cls.owner["id"])}

    def test_exact_recovery_public_projection_and_corruption(self):
        self.assertEqual(Path(REPORTS_DIR).parent, TEST_DATA_DIR)
        response = self.client.post("/api/reports/generate",headers=self.auth,
                                    json={"locality_name":"Hyderabad","lat":17.385,"lng":78.4867})
        self.assertEqual(response.status_code, 200)
        rid = response.json()["id"]
        file = Path(REPORTS_DIR) / f"report_{rid}.pdf"
        original = file.read_bytes()
        file.unlink()
        url = response.json()["pdf_url"]
        self.assertEqual(self.client.get(url,headers=self.auth).content, original)
        public = self.client.get("/api/reports/verify/" + rid)
        self.assertEqual(public.json()["pdf_sha256"], hashlib.sha256(original).hexdigest())
        self.assertNotIn("private_pdf_base64", public.text)
        self.assertNotIn("private_pdf_base64", self.client.get("/api/reports/"+rid,headers=self.auth).text)
        report = Repository.get_report_by_id(rid)
        report["snapshot"]["aggregated_metrics"]["pdf_sha256"] = "invalid"
        with patch.object(Repository,"get_report_by_id_for_user",return_value=report):
            self.assertEqual(self.client.get(url,headers=self.auth).status_code, 503)

    def test_captured_webhook_and_duplicate_delivery(self):
        uid = self.owner["id"]
        before = Repository.get_credits(uid)["credits_remaining"]
        oid, pid, key = (uuid.uuid4().hex for _ in range(3))
        Repository.record_payment_order(uid, oid, amount_paise=2900, amount_inr=29)
        captured = {"id":pid,"order_id":oid,"currency":"INR","status":"captured","captured":True,"amount":2900}
        def deliver(event="payment.captured", invalid=False, **changes):
            payload = {"event":event,"payload":{"payment":{"entity":{**captured,**changes}}}}
            raw = json.dumps(payload, indent=2).encode()
            signature = hmac.new(key.encode(),raw,hashlib.sha256).hexdigest()
            return self.client.post("/api/payments/webhook",content=raw,
                                    headers={"X-Razorpay-Signature":"invalid" if invalid else signature})
        with patch.object(settings,"RAZORPAY_WEBHOOK_SECRET",key):
            self.assertEqual(deliver(invalid=True).status_code,400)
            self.assertEqual(deliver(currency="USD").status_code,400)
            self.assertEqual(deliver(captured=False).status_code,400)
            self.assertEqual(deliver(amount=1).status_code,409)
            self.assertEqual(deliver("payment.authorized").json()["status"],"ignored")
            self.assertEqual(Repository.get_credits(uid)["credits_remaining"],before)
            self.assertEqual(deliver().status_code,200)
            self.assertEqual(deliver("order.paid").status_code,200)
            self.assertEqual(deliver(id=uuid.uuid4().hex).status_code,409)
            self.assertEqual(Repository.get_credits(uid)["credits_remaining"],before+1)

    def test_checkout_requires_capture_for_the_original_order_price(self):
        uid = self.owner["id"]
        before = Repository.get_credits(uid)["credits_remaining"]
        oid, pid, key = (uuid.uuid4().hex for _ in range(3))
        Repository.record_payment_order(uid, oid, amount_paise=2900, amount_inr=29)
        signed = hmac.new(key.encode(), f"{oid}|{pid}".encode(), hashlib.sha256).hexdigest()
        receipt = {"razorpay_order_id": oid, "razorpay_payment_id": pid, "razorpay_signature": signed}
        gateway = Mock()
        fetch = gateway.Client.return_value.payment.fetch
        def verify():
            return self.client.post("/api/payments/verify-payment", headers=self.auth, json=receipt)
        with patch.dict("sys.modules", {"razorpay": gateway}), patch.multiple(
            settings, RAZORPAY_KEY_ID=uuid.uuid4().hex, RAZORPAY_KEY_SECRET=key, REPORT_PRICE_PAISE=3100
        ):
            entity = {"id": pid, "order_id": oid, "currency": "INR", "status": "captured",
                      "captured": True, "amount": 2900}
            fetch.return_value = {**entity, "captured": False, "status": "authorized"}
            self.assertEqual(verify().status_code, 409)
            fetch.return_value = {**entity, "amount": 3100}
            self.assertEqual(verify().status_code, 400)
            self.assertEqual(Repository.get_credits(uid)["credits_remaining"], before)
            fetch.return_value = entity
            self.assertEqual(verify().status_code, 200)
            self.assertEqual(verify().status_code, 200)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(Repository.get_credits(uid)["credits_remaining"], before + 1)

    def test_absent_credit_record_blocks_charges_and_report_generation(self):
        missing = Repository.get_credits(uuid.uuid4().hex)
        self.assertIsNone(missing["credits_remaining"])
        self.assertIsNone(missing["credits_used"])
        with patch.object(Repository, "get_credits", return_value=missing):
            self.assertEqual(self.client.post("/api/payments/create-order", headers=self.auth, json={}).status_code, 503)
            response = self.client.post("/api/reports/generate", headers=self.auth,
                                        json={"locality_name": "Hyderabad", "lat": 17.385, "lng": 78.4867})
            self.assertEqual(response.status_code, 503)

    def test_disabled_purchases(self):
        with patch.object(settings,"FEATURE_PAYMENTS",False):
            self.assertEqual(self.client.post("/api/payments/create-order",headers=self.auth,json={}).status_code,503)
