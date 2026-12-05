import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import reports
from reports import StatusIn


class LiveMapUpdateTests(unittest.TestCase):
    @patch("reports.services.publish_map_update")
    @patch("reports.query", return_value=[{"category": "road_blockage"}])
    @patch("reports.run", return_value=(None, 1))
    def test_verifying_road_blockage_broadcasts_map_update(self, run, query, publish):
        result = reports.set_status(42, StatusIn(status="verified"))

        self.assertEqual(result, {"ok": True})
        publish.assert_called_once_with("road_blockage_verified")

    @patch("reports.services.publish_map_update")
    @patch("reports.query", return_value=[{"category": "landslide"}])
    @patch("reports.run", return_value=(None, 1))
    def test_other_reports_do_not_broadcast_road_blockage_update(self, run, query, publish):
        reports.set_status(42, StatusIn(status="verified"))

        publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
