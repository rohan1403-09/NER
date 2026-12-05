import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import services


class WorldwideGeocodingTests(unittest.TestCase):
    @patch("services.fetch_json")
    def test_uses_global_fallback_when_primary_search_has_no_match(self, fetch_json):
        fetch_json.side_effect = [
            [],
            {"features": []},
            {"results": [{
                "name": "Tokyo",
                "admin1": "Tokyo",
                "country": "Japan",
                "latitude": 35.6762,
                "longitude": 139.6503,
                "feature_code": "PPLC",
            }]},
        ]

        matches = services.geocode("Tokyo")

        self.assertEqual(matches[0]["name"], "Tokyo, Tokyo, Japan")
        self.assertEqual((matches[0]["lat"], matches[0]["lon"]), (35.6762, 139.6503))
        primary_url = fetch_json.call_args_list[0].args[0]
        photon_url = fetch_json.call_args_list[1].args[0]
        fallback_url = fetch_json.call_args_list[2].args[0]
        self.assertNotIn("countrycodes", primary_url)
        self.assertIn("photon.komoot.io", photon_url)
        self.assertNotIn("countryCode", fallback_url)

    @patch("services.fetch_json")
    def test_photon_prioritizes_city_matches_for_misspelled_queries(self, fetch_json):
        fetch_json.side_effect = [
            [],
            {"features": [
                {
                    "properties": {"name": "Uttar Pradesh", "country": "India", "type": "state"},
                    "geometry": {"coordinates": [80.859666, 27.1303344]},
                },
                {
                    "properties": {
                        "name": "Bareilly", "city": "Bareilly",
                        "state": "Uttar Pradesh", "country": "India", "type": "city",
                    },
                    "geometry": {"coordinates": [79.4047452, 28.4582345]},
                },
            ]},
        ]

        matches = services.geocode("Bareily, uttar pradesh")

        self.assertEqual(matches[0]["name"], "Bareilly, Uttar Pradesh, India")
        self.assertEqual((matches[0]["lat"], matches[0]["lon"]), (28.4582345, 79.4047452))


if __name__ == "__main__":
    unittest.main()
