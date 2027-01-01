import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from tests import app, settings
from backend.app.api import location
from backend.app.config import PROJECT_ROOT


class AtlasSearch(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def query(self, term):
        return self.client.get("/api/location/autocomplete", params={"query": term})

    def test_real_index_and_details(self):
        places = ["Kukatpally", "Gachibowli", "Madhapur", "Kondapur", "Miyapur", "Secunderabad"]
        for query, expected in [(name, name) for name in places] + [
            ("500072", places[0]), ("500081", places[2]), ("500032", places[1]), ("500100", "Doolapally"),
            ("KUKAT", places[0]), ("gAcHiBoULi", places[1]),
        ]:
            with self.subTest(query=query):
                result = self.query(query)
                self.assertEqual(result.status_code, 200)
                first = result.json()[0]
                self.assertEqual(first["main_text"], expected)
                details = self.client.get("/api/location/details", params={"place_id": first["place_id"]}).json()
                self.assertEqual(details["name"], expected)
                self.assertEqual(details["state"], "Telangana")
                self.assertIn("OSM" if query.isdecimal() else "OpenStreetMap", details["provider"])
                if query.isdecimal():
                    self.assertEqual(details["postal_code"], query)
                    self.assertTrue(details["approximate_postal"])
                self.assertTrue(15 < details["lat"] < 20 and 77 < details["lng"] < 82)
        self.assertIn("approximate", self.query("110001").json()[0]["provider"])
        for pin in ("000000", "50007", "5000729"):
            self.assertEqual(self.query(pin).json(), [])

    def test_multi_locality_pins_require_an_explicit_choice(self):
        for pin, names in (("500081", {"Madhapur", "HITEC City"}),
                           ("500090", {"Mallampet", "Nizampet", "Bachupally", "Pragathi Nagar"}),
                           ("500089", {"Manikonda", "Narsingi"})):
            with self.subTest(pin=pin):
                options = self.query("PIN " + pin).json()
                self.assertTrue(names.issubset({item["main_text"] for item in options}))
                labels = {(item["main_text"], item["secondary_text"]) for item in options}
                self.assertEqual(len(labels), len(options))
                self.assertIsNone(location.local_search.details("pin_" + pin))
                with self.assertRaises(ValueError):
                    location.local_search.selected_postal_area(pin, None, None, None)
                for option in options:
                    selected = location.local_search.selected_postal_area(pin, option["place_id"], None, None)
                    self.assertEqual(selected.name, option["main_text"])
                    self.assertEqual(selected.postal_code, pin)
                    self.assertTrue(selected.approximate_postal)

    def test_postal_report_uses_named_node_and_keeps_exact_selection(self):
        import io
        import uuid

        from pypdf import PdfReader
        from backend.app.auth.tokens import create_access_token
        from backend.app.db.repository import Repository

        def details(place_id):
            return self.client.get("/api/location/details", params={"place_id": place_id}).json()

        point = details("osm_n3858661566")
        area = details(self.query("500100").json()[0]["place_id"])
        other = details(self.query("Kukatpally").json()[0]["place_id"])
        self.assertEqual((area["lat"], area["lng"]), (point["lat"], point["lng"]))
        self.assertEqual(details("pin_500100")["name"], point["name"])
        user = Repository.create_user(username=uuid.uuid4().hex, password=uuid.uuid4().hex)
        headers = {"Authorization": "Bearer " + create_access_token(user["id"])}
        payload = dict(locality_name=area["name"], postal_place_id=area["place_id"],
                       lat=other["lat"], lng=other["lng"])

        def generate():
            response = self.client.post("/api/reports/generate", headers=headers, json=payload)
            self.assertEqual(response.status_code, 200)
            result = response.json()
            record = Repository.get_report_by_id_for_user(result["id"], user["id"])
            return record, result["pdf_url"]

        record, url = generate()
        self.assertEqual(record["locality_name"], "Doolapally · 500100")
        self.assertEqual((record["lat"], record["lng"]), (point["lat"], point["lng"]))
        context = record["snapshot"]["aggregated_metrics"]["pdf_context"]
        self.assertEqual(context["postal_context"]["primary"]["district"], "Medchal Malkajgiri")
        distances = [row["nearest_m"] for row in context["amenity_rows"] if row["nearest_m"] is not None]
        self.assertGreater(min(distances), 0)
        self.assertTrue(context["water_data"])
        pdf = PdfReader(io.BytesIO(self.client.get(url, headers=headers).content))
        self.assertEqual(len(pdf.pages), 1)
        text = pdf.pages[0].extract_text()
        for fragment in ("Doolapally", "500100", "Approximate postal centre", "Groundwater extraction",
                         "drinking water quality", "GeoNames"):
            self.assertIn(fragment, text)
        for fragment in ("Hair Clinic", "UTC", "mbgl", "PM2.5", "PM10", "TDS"):
            self.assertNotIn(fragment, text)

        payload.update(exact_location=True, locality_name=other["name"])
        exact, _ = generate()
        self.assertEqual((exact["lat"], exact["lng"]), (other["lat"], other["lng"]))
        self.assertEqual(exact["locality_name"], other["name"])

    def test_all_districts(self):
        atlas = json.loads((PROJECT_ROOT / "frontend/public/districts.json").read_text(encoding="utf-8"))
        self.assertEqual(len({d["name"] for d in atlas}), 33)
        for district in atlas:
            with self.subTest(district=district["name"]):
                self.assertTrue(district["path"])
                results = self.client.get("/api/location/district", params={"district": district["name"]}).json()
                self.assertTrue(results)
                self.assertEqual({p["district"] for p in results}, {district["name"]})

    def test_no_results_timeout_outage_and_fallback(self):
        with patch.object(location.photon_geocoder, "autocomplete", return_value=[]) as photon:
            self.assertEqual(self.query("zzzzzzz").json(), [])
            photon.side_effect = httpx.ReadTimeout("timeout")
            self.assertEqual(self.query("zzzzzzz").status_code, 504)
            photon.side_effect = ValueError()
            self.assertEqual(self.query("zzzzzzz").status_code, 503)
            self.assertTrue(self.query("Kukatpally").json())
            self.assertEqual(photon.await_count, 3)
            with patch.object(settings, "GOOGLE_MAPS_SERVER_KEY", "test-only"), \
                    patch.object(location.google_geocoder, "autocomplete", side_effect=httpx.ConnectError("offline")):
                photon.side_effect = None
                photon.return_value = location.local_search.autocomplete("Kukatpally")
                self.assertTrue(self.query("zzzzzzz").json())
