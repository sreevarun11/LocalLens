import os
import tempfile
import unittest
from pypdf import PdfReader

from tests import REPORTS_DIR
from backend.app.reports.pdf_generator import generate_report_pdf
from backend.app.api.reports import _regenerate_pdf_from_snapshot


class TestPdfEditorialOverhaul(unittest.TestCase):
    def test_full_editorial_sample_pdf_and_text_assertions(self):
        preview_path = os.path.join(REPORTS_DIR, "_preview_editorial_sample.pdf")
        fixed_ts = "2026-12-20T09:30:00+00:00"
        full_hash = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
        verify_url = "https://locallens.app/verify/editorial-sample-001"

        amenity_rows = [
            {"category": "healthcare", "count": 9, "nearest_m": 733, "nearest_name": "Himagiri Hospital", "status": "available"},
            {"category": "education", "count": 11, "nearest_m": 150, "nearest_name": "IIIT Hyderabad", "status": "available"},
            {"category": "safety_infrastructure", "count": 6, "nearest_m": 151, "nearest_name": "Gachibowli Police Station", "status": "available"},
            {"category": "daily_life", "count": 57, "nearest_m": 110, "nearest_name": "IDBI Bank", "status": "available"},
            {"category": "transport", "count": 16, "nearest_m": 209, "nearest_name": "DLF Bus Stop", "status": "available"},
            {"category": "lifestyle", "count": 130, "nearest_m": 95, "nearest_name": "Botanical Garden Trail", "status": "available"},
        ]
        findings = [
            {
                "priority": "education",
                "headline": "Education: Nearest facility identified at 150m",
                "detail": "Found 11 education listings within 1500m (<=1.5 km).",
                "entities": [{"name": "IIIT Hyderabad", "distance_m": 150}],
            },
            {
                "priority": "healthcare",
                "headline": "Healthcare: Nearest clinic at 733m",
                "detail": "9 hospitals & clinics mapped within 1500m.",
                "entities": [{"name": "Himagiri Hospital", "distance_m": 733}],
            },
            {
                "priority": "transport",
                "headline": "Transport: 16 transit halts mapped",
                "detail": "Nearest bus stop is 209m straight-line distance.",
                "entities": [{"name": "DLF Bus Stop", "distance_m": 209}],
            },
            {
                "priority": "daily_life",
                "headline": "Daily Essentials: 57 retail & banking points",
                "detail": "High concentration of grocery and banking POIs within 1.5 km.",
                "entities": [{"name": "IDBI Bank", "distance_m": 110}],
            },
            {
                "priority": "water",
                "headline": "Groundwater Categorized Critical (Serilingampally)",
                "detail": "CGWB Ranga Reddy extraction stage is 60.21%.",
                "entities": [],
            },
        ]
        env_data = {
            "aqi": 94,
            "pm25": 22.5,
            "pm10": 38.4,
            "temperature_c": 29.5,
            "weather_desc": "Clear sky",
            "model_grid_resolution_km": 40.0,
        }
        water_data = {
            "district_name": "Ranga Reddy",
            "mandal_name": "Serilingampally",
            "assessment_category": "Critical",
            "district_stage_of_extraction_pct": 60.21,
            "water_table_pre_monsoon_mbgl": 14.2,
            "water_table_post_monsoon_mbgl": 9.8,
            "tds_range_mg_l": "77 - 2254",
            "ph_range": "6.57 - 8.98",
        }
        safety_data = {
            "nearby_facilities": [
                {"facility_type": "police", "name": "Gachibowli Police Station", "distance_m": 151},
                {"facility_type": "fire_station", "name": "Madhapur Fire Station", "distance_m": 2450},
            ]
        }
        comparison_data = {
            "locality_name": "Kompally, Hyderabad",
            "total_amenities": 27,
            "counts_by_category": {
                "healthcare": 5,
                "education": 1,
                "safety_infrastructure": 0,
                "daily_life": 5,
                "transport": 2,
                "lifestyle": 14,
            },
            "nearest_by_category": {
                "healthcare": 269,
                "education": 297,
                "safety_infrastructure": None,
                "daily_life": 180,
                "transport": 0,
            },
            "aqi": 94,
            "pm25": 22.5,
            "water_category": "Over-Exploited",
            "water_mandal": "Quthbullapur",
            "water_district": "Medchal Malkajgiri",
            "water_soe_pct": 56.98,
            "safety_facilities_count": 0,
        }
        checklist = [
            "Verify peak-hour traffic congestion along Old Mumbai Highway & ISB Road.",
            "Confirm building overhead tank TDS and municipal HMWS&SB supply timings.",
            "Check DG backup switchover delay and diesel surcharge rates in maintenance bill.",
            "Inspect night street lighting from nearest bus stop to building gate.",
            "Measure indoor 4G/5G cellular reception across bedrooms and balcony.",
            "Inspect stormwater drainage slope at basement ramp before monsoon.",
            "Check proximity and timings of nearest pediatric clinic and pharmacy.",
            "Verify visitor parking policy and society move-in fees in writing.",
        ]

        out = generate_report_pdf(
            output_path=preview_path,
            report_id="ed170900-sample-0001",
            locality_name="Gachibowli, Hyderabad",
            resolved_locality_name="Gachibowli, Ward 105 Serilingampally, Hyderabad",
            verification_hash=full_hash,
            verification_url=verify_url,
            findings=findings,
            amenity_rows=amenity_rows,
            env_data=env_data,
            water_data=water_data,
            safety_data=safety_data,
            property_context={
                "property_address": "Skyline Towers, Flat 804",
                "floor_level": "8th Floor",
                "water_source_declared": "HMWS&SB Piped + Borewell",
                "power_backup_declared": "Full DG Backup",
                "rent_or_price": "₹ 60,000 / month",
                "user_notes": "Verify peak-hour traffic & HMWS&SB water supply",
            },
            checklist_questions=checklist,
            comparison_name="Kompally, Hyderabad",
            comparison_data=comparison_data,
            user_profile="family",
            user_priorities=["education", "healthcare", "transport", "water"],
            coords={"lat": 17.4436, "lng": 78.3520},
            radius_m=1500,
            created_at=fixed_ts,
        )

        self.assertTrue(os.path.exists(out))
        reader = PdfReader(out)
        full_text = "\n".join(page.extract_text() or "" for page in reader.pages)

        # Verify Rupee symbol & zero tofu replacement boxes
        self.assertIn("₹", full_text)
        self.assertIn("60,000 / month", full_text)
        self.assertNotIn("\u25a0", full_text)

        # Verify zero hardcoded placeholder strings or escaped entities
        self.assertNotIn("Evaluated in compare mode", full_text)
        self.assertNotIn("Model grid estimate", full_text)
        self.assertNotIn("&nbsp;", full_text)

        # Verify locked created_at, real comparison metrics, landmarks, and >5 checklist items
        self.assertIn("20 December 2026", full_text)
        self.assertIn("Quthbullapur", full_text)
        self.assertIn("Over-Exploited", full_text)
        self.assertIn("Himagiri Hospital", full_text)
        self.assertNotIn("mbgl", full_text)
        self.assertIn("Verify visitor parking policy", full_text)  # 8th item (beyond old [:5])
        self.assertIn("Groundwater Categorized Critical", full_text)  # 5th finding (beyond old [:3])
        self.assertNotIn(full_hash, full_text)
        for page in reader.pages:
            self.assertTrue(any(a.get_object().get("/A", {}).get("/URI") == verify_url
                                for a in page.get("/Annots", [])))

    def test_minimal_report_retains_verification_link_and_honors_sections(self):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            full_hash = "0123456789abcdef" * 4
            out = generate_report_pdf(
                output_path=tmp_path,
                report_id="min-sec-001",
                locality_name="Kompally, Hyderabad",
                verification_hash=full_hash,
                verification_url="https://locallens.app/verify/min-sec-001",
                findings=[{"headline": "Transit Nearby", "detail": "2 bus stops mapped within 1500m."}],
                amenity_rows=[{"category": "healthcare", "count": 5, "nearest_m": 269, "status": "available"}],
                env_data={"aqi": 82, "pm25": 20.1},
                property_context={"floor_level": ""},  # empty must be suppressed
                sections_included=["summary"],  # omit amenities & environment & even 'sources'
                created_at="2026-12-21T14:15:00+00:00",
            )
            reader = PdfReader(out)
            self.assertEqual(len(reader.pages), 1)
            text = reader.pages[0].extract_text() or ""
            self.assertNotIn("Nearby everyday essentials", text)
            self.assertNotIn("Water, air and public safety", text)
            self.assertNotIn("Property details you supplied", text)
            self.assertIn("Transit Nearby", text)
            self.assertNotIn(full_hash, text)
            self.assertTrue(any(a.get_object().get("/A", {}).get("/URI") == "https://locallens.app/verify/min-sec-001"
                                for a in reader.pages[0].get("/Annots", [])))
            self.assertIn("21 December 2026", text)
            self.assertNotIn("\u25a0", text)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_snapshot_regeneration_preserves_locked_created_at(self):
        rid = "regen-ts-lock-001"
        fixed_ts = "2025-11-05T08:45:00+00:00"
        full_hash = "fedcba9876543210" * 4
        target_pdf = os.path.join(REPORTS_DIR, f"report_{rid}.pdf")
        if os.path.exists(target_pdf):
            os.remove(target_pdf)

        fake_report = {
            "id": rid,
            "locality_name": "Madhapur, Hyderabad",
            "lat": 17.4483,
            "lng": 78.3915,
            "created_at": fixed_ts,
            "verification_hash": full_hash,
            "qr_code_url": f"https://locallens.app/verify/{rid}",
            "user_profile": "commuter",
            "user_priorities": ["transport", "healthcare"],
            "sections_included": ["amenities", "summary", "sources"],
            "property_context": {"rent_or_price": "₹ 35,000"},
            "snapshot": {
                "aggregated_metrics": {
                    "pdf_context": {
                        "created_at": fixed_ts,
                        "resolved_locality_name": "Madhapur, Hyderabad",
                        "sections_included": ["amenities", "summary", "sources"],
                        "findings": [{"headline": "Transit Hub", "detail": "Metro access within 600m."}],
                        "amenity_rows": [{"category": "transport", "count": 12, "nearest_m": 250, "status": "available"}],
                        "env_data": None,
                        "water_data": None,
                        "safety_data": None,
                        "checklist": [],
                        "comparison_data": None,
                    }
                }
            },
        }
        try:
            regen_path = _regenerate_pdf_from_snapshot(fake_report, rid)
            self.assertIsNotNone(regen_path)
            self.assertTrue(os.path.exists(regen_path))
            reader = PdfReader(regen_path)
            text = "\n".join(p.extract_text() or "" for p in reader.pages)
            self.assertIn("05 November 2025", text)
            self.assertIn("₹ 35,000", text)
            self.assertNotIn(full_hash, text)
            self.assertNotIn("Environmental, Water & Safety Intelligence", text)
            self.assertNotIn("\u25a0", text)
        finally:
            if os.path.exists(target_pdf):
                os.remove(target_pdf)


if __name__ == "__main__":
    unittest.main()
