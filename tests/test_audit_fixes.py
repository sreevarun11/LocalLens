import unittest
import os
import uuid
from fastapi.testclient import TestClient
from tests import app
from backend.app.db.repository import Repository
from backend.app.config import settings

class TestAuditFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_01_admin_provisioning_and_analytics_authorization(self):
        """Only deliberately provisioned administrators can read analytics."""
        # 1. Create a regular non-admin user
        reg_username = f"reg_user_{uuid.uuid4().hex[:6]}"
        reg_user = Repository.create_user(
            username=reg_username,
            password="StrongPassword123!",
            display_name="Regular User",
            is_email_verified=True,
            is_admin=False
        )
        self.assertIsNotNone(reg_user)
        self.assertFalse(reg_user["is_admin"])

        # Login as regular user
        login_res = self.client.post("/api/auth/login", json={
            "username": reg_username,
            "password": "StrongPassword123!"
        })
        self.assertEqual(login_res.status_code, 200)
        reg_token = login_res.json()["access_token"]

        # Attempt to access /api/admin/analytics as regular user -> must be 403 Forbidden
        admin_res_forbidden = self.client.get(
            "/api/admin/analytics",
            headers={"Authorization": f"Bearer {reg_token}"}
        )
        self.assertEqual(admin_res_forbidden.status_code, 403)

        admin_username = settings.ADMIN_USERNAME
        refused = self.client.post("/api/auth/register", json={
            "username": admin_username, "password": uuid.uuid4().hex,
        })
        self.assertEqual(refused.status_code, 400)
        admin_user = Repository.provision_admin_user(admin_username, settings.ADMIN_PASSWORD)
        self.assertTrue(admin_user["is_admin"])
        admin_login = self.client.post("/api/auth/login", json={
            "username": admin_username, "password": settings.ADMIN_PASSWORD,
        })
        self.assertEqual(admin_login.status_code, 200)
        admin_token = admin_login.json()["access_token"]
        self.assertTrue(admin_login.json()["user"]["is_admin"])

        # Access /api/admin/analytics as admin -> must be 200 OK
        admin_res_ok = self.client.get(
            "/api/admin/analytics",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        self.assertEqual(admin_res_ok.status_code, 200)
        data = admin_res_ok.json()
        self.assertIn("users", data)
        self.assertIn("activity", data)
        self.assertIn("payments", data)

        # Verify real database collections in analytics response
        self.assertIn("recent_registrations", data["users"])
        self.assertIsInstance(data["users"]["recent_registrations"], list)
        self.assertIn("recent_reports", data["activity"])
        self.assertIsInstance(data["activity"]["recent_reports"], list)
        self.assertIn("recent_payments", data["payments"])
        self.assertIsInstance(data["payments"]["recent_payments"], list)

    def test_02_searchbar_real_localities(self):
        """Former shortcuts remain searchable without embedded locality choices."""
        searchbar_path = os.path.join("frontend", "src", "components", "search", "SearchBar.tsx")
        with open(searchbar_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertNotIn("handleDemoSelect", content)
        self.assertIn("api.getAutocomplete(", content)
        for city in ("Hyderabad", "Nizamabad", "Mancherial"):
            with self.subTest(city=city):
                response = self.client.get("/api/location/autocomplete", params={"query": city})
                self.assertEqual(response.status_code, 200)
                self.assertIn(city, [item["main_text"] for item in response.json()])

        # Ensure legacy Bengaluru demo localities were removed from SearchBar demo chips
        self.assertNotIn("Koramangala, Bengaluru", content)
        self.assertNotIn("Indiranagar, Bengaluru", content)
        self.assertNotIn("Chandapura, Bengaluru", content)

    def test_03_explore_page_locality_insight_removal_and_dynamic_radius(self):
        """Verify Section 4 Locality Insight is removed and no hardcoded 1,500m remains in ExplorePage.tsx."""
        explore_path = os.path.join("frontend", "src", "pages", "ExplorePage.tsx")
        with open(explore_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Section 4 Locality Insight must be completely removed
        self.assertNotIn("Locality Insight", content)
        self.assertNotIn("Evidence-Based Analysis", content)
        self.assertNotIn("Evidence Synthesis Methodology", content)
        self.assertNotIn("WHAT WE FOUND", content)
        self.assertNotIn("WHAT IS LIMITED", content)
        self.assertNotIn("WHAT IS UNAVAILABLE", content)

        # No hardcoded 1,500m or 1500m in ExplorePage.tsx category text
        self.assertNotIn("1,500m", content)
        self.assertNotIn("1500m.", content)

        # The shared radius selector now feeds the survey, map and report.
        self.assertIn("<Radius radius={surveyRadius} onChange={setSurveyRadius}", content)
        self.assertIn("location={selectedLocation} radius={surveyRadius}", content)
        self.assertIn("api.getPlaces(lat,lng,radius,", content)
        self.assertIn("api.getCrime(lat,lng,radius,", content)
        self.assertIn("const options={location,profile,priorities,distances,radius}", content)

    def test_04_compare_page_dynamic_radius_and_placeholders(self):
        """The two labelled locality or PIN searches share the selected survey radius."""
        compare_path = os.path.join("frontend", "src", "pages", "ComparePage.tsx")
        with open(compare_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("First locality or PIN code", content)
        self.assertIn("Second locality or PIN code", content)
        self.assertNotIn("Search first locality (e.g. Koramangala)", content)
        self.assertNotIn("Search second locality (e.g. Indiranagar)", content)

        self.assertIn("<Radius radius={radius} onChange={setRadius}", content)
        self.assertIn("radius_m:radius", content)
        self.assertIn("comparison:b,priorities,profile,distances,radius", content)
        with open("frontend/src/components/decision/Preferences.tsx", encoding="utf-8") as controls:
            self.assertIn("distance(n)", controls.read())
        self.assertNotIn("Identical radius: 1500m straight-line distance", content)

    def test_05_footer_attribution(self):
        """Verify App.tsx footer has exact required attribution and Admin navigation."""
        app_path = os.path.join("frontend", "src", "App.tsx")
        with open(app_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("Created with purpose by Maheshwaram Sree Varun", content)
        self.assertIn("© 2026 LocalLens. All rights reserved.", content)
        self.assertIn('<Link to="/admin" className="hover:text-teal-700">Admin</Link>', content)

    def test_06_payments_page_owner_fix_preserved(self):
        """Verify PaymentsPage.tsx preserves the owner's manual fix and does not simulate checkout."""
        payments_path = os.path.join("frontend", "src", "pages", "PaymentsPage.tsx")
        with open(payments_path, "r", encoding="utf-8") as f:
            content = f.read()

        # The explicit owner error must be intact
        self.assertIn("Razorpay checkout is unavailable or payment configuration is incomplete", content)
        self.assertIn("No payment was made. Please try again later.", content)
        # Simulated payment verification fallback must NOT exist
        self.assertNotIn("verifyPayment({ razorpay_order_id: order.id, razorpay_payment_id: 'pay_simulated'", content)

if __name__ == "__main__":
    unittest.main()
