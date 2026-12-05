import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import gis
import services


class NearbyMapFeatureTests(unittest.TestCase):
    @patch("gis.query")
    def test_recent_pending_and_verified_reports_are_filtered_to_the_selected_city_radius(self, query):
        query.return_value = [
            {"id": 1, "category": "road_blockage", "description": "Closed road", "location": "Main Street",
             "status": "pending", "lat": 28.6139, "lon": 77.2090, "created_at": 1},
            {"id": 2, "category": "road_blockage", "description": "Far away", "lat": 19.0760,
             "lon": 72.8777, "location": "Mumbai", "status": "verified", "created_at": 1},
        ]

        result = gis.geo_reports(lat=28.6139, lon=77.2090, radius_km=25)

        self.assertEqual([feature["properties"]["id"] for feature in result["features"]], [1])
        self.assertEqual(result["features"][0]["properties"]["status"], "pending")
        self.assertEqual(result["features"][0]["properties"]["location"], "Main Street")
        self.assertIn("status IN ('pending','verified')", query.call_args[0][0])
        self.assertIn("created_at>?", query.call_args[0][0])

    @patch("services.fetch_json")
    def test_nearby_places_includes_hospitals_and_fire_stations(self, fetch_json):
        fetch_json.side_effect = [
            {"features": [{
                "properties": {
                    "osm_value": "hospital", "osm_type": "N", "osm_id": 1,
                    "name": "City Hospital", "city": "Ghaziabad",
                },
                "geometry": {"coordinates": [77.2090, 28.6139]},
            }]},
            {"features": [{
                "properties": {
                    "osm_value": "fire_station", "osm_type": "W", "osm_id": 2,
                    "name": "Central Fire Station", "city": "Ghaziabad",
                },
                "geometry": {"coordinates": [77.22, 28.62]},
            }]},
        ]

        places = services.nearby_places(28.6139, 77.2090, 25)

        self.assertEqual([place["category"] for place in places], ["hospital", "fire_station"])
        self.assertEqual(places[0]["name"], "City Hospital")
        hospital_url, fire_url = [call.args[0] for call in fetch_json.call_args_list]
        self.assertIn("photon.komoot.io", hospital_url)
        self.assertIn("osm_tag=amenity%3Ahospital", hospital_url)
        self.assertIn("osm_tag=amenity%3Afire_station", fire_url)

    @patch("services.fetch_json")
    def test_nearby_places_surfaces_provider_failures(self, fetch_json):
        fetch_json.side_effect = services.UpstreamError("Photon unavailable")

        with self.assertRaisesRegex(services.UpstreamError, "Photon unavailable"):
            services.nearby_places(28.6139, 77.2090, 25)

        fetch_json.assert_called_once()

    @patch("gis.services.nearby_places")
    def test_places_route_returns_geojson_features(self, nearby_places):
        nearby_places.return_value = [{
            "id": "node/1", "category": "hospital", "name": "City Hospital",
            "address": "Main Street", "lat": 28.6139, "lon": 77.2090, "distance_km": 0.3,
        }]

        result = gis.geo_places(lat=28.6, lon=77.2, radius_km=25)

        self.assertEqual(result["features"][0]["geometry"]["coordinates"], [77.2090, 28.6139])
        self.assertEqual(result["features"][0]["properties"]["category"], "hospital")
        nearby_places.assert_called_once_with(28.6, 77.2, 25)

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
