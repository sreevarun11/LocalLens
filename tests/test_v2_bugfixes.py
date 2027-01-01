import asyncio
from datetime import datetime
import json
import os
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from tests import app
from backend.app.config import settings
from backend.app.ai.llm_provider import LLMService, GEMINI_TIMEOUT_SECONDS
from backend.app.ai.claim_validator import ClaimValidator
from backend.app.providers.geocoding import PhotonGeocodingProvider
from backend.app.providers.environment import TelanganaWaterQualityProvider
from backend.app.reports.pdf_generator import generate_report_pdf
from backend.app.db.repository import Repository
from backend.app.auth.tokens import create_access_token
from backend.app.schemas.base import EvidenceItem, DataSourceInfo, ModuleResult, Coverage
from backend.app.schemas.modules import AirQualityData

client = TestClient(app)


class TestV2Bugfixes(unittest.TestCase):
    def test_llm_service_gemini_sdk_config_and_fallback(self):
        self.assertEqual(GEMINI_TIMEOUT_SECONDS, 10.0)
        with patch.object(settings, "LLM_PROVIDER", "gemini"), \
             patch.object(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite"), \
             patch.object(settings, "GEMINI_API_KEY", "test-key"), \
             patch.object(settings, "FEATURE_AI", True):
            svc = LLMService()
            self.assertEqual(svc.model_name, "gemini-3.5-flash-lite")

            mock_response = MagicMock()
            mock_response.text = json.dumps({"headline": "Ok", "sections": [], "verify_on_site": []})
            mock_generate = AsyncMock(return_value=mock_response)
            mock_client_instance = MagicMock()
            mock_client_instance.aio.models.generate_content = mock_generate

            with patch("google.genai.Client", return_value=mock_client_instance) as client_cls:
                res = asyncio.run(svc.generate_summary("Test prompt"))
                self.assertEqual(res, {"headline": "Ok", "sections": [], "verify_on_site": []})
                client_cls.assert_called_once()
                _, kwargs = client_cls.call_args
                self.assertEqual(kwargs["api_key"], "test-key")
                self.assertEqual(kwargs["http_options"].timeout, 10000)

            # Timeout / failure cleanly triggers None return for deterministic fallback
            mock_client_instance.aio.models.generate_content = AsyncMock(side_effect=asyncio.TimeoutError())
            with patch("google.genai.Client", return_value=mock_client_instance):
                res_err = asyncio.run(svc.generate_summary("Test prompt"))
                self.assertIsNone(res_err)

    def test_claim_validator_accepts_radius_m_and_rejects_invented_numbers(self):
        ev = EvidenceItem(
            id="loc1:education:count_within_radius",
            locality_key="loc1",
            module="education",
            metric="count_within_radius",
            title="Education Count",
            finding="11 education listings within 1500m",
            value=11,
            unit="listings",
            radius_m=1500,
            provenance_kind="map_listing",
            granularity="nearby_place",
            source=DataSourceInfo(name="OpenStreetMap"),
            fetched_at=datetime.utcnow(),
        )
        ev_map = {ev.id: ev}

        valid_stmt = {
            "text": "Found 11 educational listings within a 1500-meter radius.",
            "kind": "observation",
            "evidence_ids": [ev.id],
        }
        ok, reason = ClaimValidator.validate_statement(valid_stmt, ev_map, set(), {"Hyderabad"})
        self.assertTrue(ok, f"Expected radius 1500m to be accepted, got: {reason}")

        valid_km_stmt = {
            "text": "Found 11 educational listings within 1.5 km.",
            "kind": "observation",
            "evidence_ids": [ev.id],
        }
        ok_km, reason_km = ClaimValidator.validate_statement(valid_km_stmt, ev_map, set(), {"Hyderabad"})
        self.assertTrue(ok_km, f"Expected radius 1.5 km to be accepted, got: {reason_km}")

        bad_stmt = {
            "text": "Found 11 educational listings within 999 meters.",
            "kind": "observation",
            "evidence_ids": [ev.id],
        }
        ok_bad, reason_bad = ClaimValidator.validate_statement(bad_stmt, ev_map, set(), {"Hyderabad"})
        self.assertFalse(ok_bad)
        self.assertIn("Invented number", reason_bad)

    def test_photon_comma_fallback_ranks_central_locality_first(self):
        provider = PhotonGeocodingProvider()

        comma_features = {
            "features": [
                {
                    "geometry": {"coordinates": [78.472, 17.529]},
                    "properties": {
                        "osm_id": 1001,
                        "name": "Kompally tanda",
                        "city": "Ward 132 Jeedimetla",
                        "state": "Telangana",
                        "country": "India",
                        "osm_value": "hamlet",
                        "type": "locality",
                    },
                }
            ]
        }
        bbox_features = {
            "features": [
                comma_features["features"][0],
                {
                    "geometry": {"coordinates": [78.491842, 17.544703]},
                    "properties": {
                        "osm_id": 4245803493,
                        "name": "kompally",
                        "state": "Telangana",
                        "country": "India",
                        "osm_value": "suburb",
                        "type": "locality",
                    },
                },
            ]
        }

        resp_comma = MagicMock(status_code=200)
        resp_comma.json.return_value = comma_features
        resp_bbox = MagicMock(status_code=200)
        resp_bbox.json.return_value = bbox_features

        calls = []

        async def fake_get(url, params=None, headers=None):
            calls.append(params)
            if "," in params.get("q", ""):
                return resp_comma
            return resp_bbox

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value.get = AsyncMock(side_effect=fake_get)

        with patch("backend.app.providers.geocoding.httpx.AsyncClient", return_value=mock_client):
            preds = asyncio.run(provider.autocomplete("Kompally, Hyderabad"))

        self.assertEqual(len(calls), 2)
        self.assertIn("bbox", calls[1])
        self.assertGreaterEqual(len(preds), 2)
        self.assertEqual(preds[0].main_text.lower(), "kompally")

    def test_telangana_water_resolves_hyderabad_suburbs_at_mandal_tier(self):
        provider = TelanganaWaterQualityProvider()
        samples = [
            ("kompally", 17.5447, 78.4918, "Quthbullapur"),
            ("gachibowli", 17.4436, 78.3520, "Serilingampally"),
            ("kondapur", 17.4600, 78.3600, "Serilingampally"),
            ("kukatpally", 17.4849, 78.4138, "Kukatpally"),
            ("alwal", 17.5000, 78.5100, "Alwal"),
            ("medchal", 17.6300, 78.4810, "Medchal"),
            ("uppal", 17.4060, 78.5590, "Uppal"),
            ("lb nagar", 17.3457, 78.5522, "Saroornagar"),
        ]
        for loc_name, lat, lng, expected_mandal in samples:
            res = asyncio.run(provider.get_water_quality(lat, lng, locality=loc_name))
            self.assertEqual(res.status, "available", f"Failed water resolution for {loc_name}")
            self.assertIsNotNone(res.data)
            self.assertEqual(res.data.data_level, "mandal", f"Expected mandal tier for {loc_name}, got {res.data.data_level}")
            self.assertEqual(res.data.mandal_name, expected_mandal, f"Mismatch for {loc_name}")

    def test_report_persists_sections_included_and_real_comparison_data(self):
        email = f"v2rep_{uuid.uuid4().hex[:8]}@example.com"
        user = Repository.create_user(email, "SecurePass123!", "Report Tester", is_email_verified=True)
        token = create_access_token(user["id"], email, True)
        headers = {"Authorization": f"Bearer {token}"}

        fake_env = ModuleResult[AirQualityData](
            module="environment",
            status="available",
            provenance_kind="modeled_estimate",
            data=AirQualityData(aqi=88, aqi_scale="US AQI", pm25=21.4, pm10=38.0, model_grid_resolution_km=40.0),
            sources=[DataSourceInfo(name="Open-Meteo")],
            coverage=Coverage(granularity="city", radius_m=40000),
        )

        with patch("backend.app.providers.environment.OpenMeteoAirQualityProvider.get_air_quality", new=AsyncMock(return_value=fake_env)), \
             patch("backend.app.providers.geocoding.PhotonGeocodingProvider.reverse_geocode", new=AsyncMock(return_value=None)), \
             patch("backend.app.api.reports.generate_report_pdf", wraps=generate_report_pdf) as pdf_spy:
            resp = client.post("/api/reports/generate", headers=headers, json={
                "locality_name": "Gachibowli, Hyderabad",
                "lat": 17.4436,
                "lng": 78.3520,
                "user_profile": "family",
                "user_priorities": ["education", "healthcare"],
                "sections_included": ["summary", "environment", "sources"],
                "comparison_locality_name": "Kompally, Hyderabad",
                "comparison_lat": 17.5447,
                "comparison_lng": 78.4918,
            })

        self.assertEqual(resp.status_code, 200, resp.text)
        report_id = resp.json()["id"]
        saved = Repository.get_report_by_id(report_id)
        self.assertIsNotNone(saved)
        snapshot = saved.get("snapshot") or {}
        agg = snapshot.get("aggregated_metrics") or {}
        pdf_ctx = agg["pdf_context"]
        self.assertEqual(pdf_ctx["sections_included"], ["summary", "environment", "sources"])
        self.assertEqual(saved.get("sections_included") or agg.get("sections_included"), ["summary", "environment", "sources"])
        comp = pdf_ctx["comparison_data"]
        self.assertIsNotNone(comp)
        self.assertEqual(comp["locality_name"], "Kompally, Hyderabad")
        self.assertEqual(comp["aqi"], 88)
        self.assertEqual(comp["water_category"], "Over-Exploited")
        self.assertGreater(comp["total_amenities"], 0)

        pdf_spy.assert_called_once()
        _, call_kwargs = pdf_spy.call_args
        self.assertEqual(call_kwargs["sections_included"], ["summary", "environment", "sources"])
        self.assertEqual(call_kwargs["comparison_data"]["locality_name"], "Kompally, Hyderabad")
        pdf_out = call_kwargs["output_path"]
        self.assertTrue(os.path.exists(pdf_out))
        self.assertGreater(os.path.getsize(pdf_out), 1000)

        pdf_resp = client.get(f"/api/reports/{report_id}/pdf", headers=headers)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertIn("pdf", pdf_resp.headers.get("content-type", "").lower())


if __name__ == "__main__":
    unittest.main()
