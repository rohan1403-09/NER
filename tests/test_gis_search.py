import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import gis


class NearbyMapFeatureTests(unittest.TestCase):
    @patch("gis.query")
    def test_reports_are_filtered_to_the_selected_city_radius(self, query):
        query.return_value = [
            {"id": 1, "category": "road_blockage", "description": "Closed road", "lat": 28.6139,
             "lon": 77.2090, "created_at": 1},
            {"id": 2, "category": "road_blockage", "description": "Far away", "lat": 19.0760,
             "lon": 72.8777, "created_at": 1},
        ]

        result = gis.geo_reports(lat=28.6139, lon=77.2090, radius_km=25)

        self.assertEqual([feature["properties"]["id"] for feature in result["features"]], [1])

    @patch("gis.query")
    def test_alert_zones_intersecting_the_search_radius_are_included(self, query):
        query.return_value = [
            {"id": 1, "lat": 0, "lon": 0.3, "radius_km": 10, "level": "high", "title": "Nearby"},
            {"id": 2, "lat": 0, "lon": 1, "radius_km": 5, "level": "high", "title": "Far away"},
        ]

        result = gis.geo_alerts(lat=0, lon=0, radius_km=25)

        self.assertEqual([feature["properties"]["id"] for feature in result["features"]], [1])


if __name__ == "__main__":
    unittest.main()
