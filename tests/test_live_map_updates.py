import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import reports
from reports import StatusIn


class LiveMapUpdateTests(unittest.TestCase):
    @patch("reports.services.publish_map_update")
    @patch("reports.run", return_value=(None, 1))
    def test_report_status_change_broadcasts_map_update(self, run, publish):
        result = reports.set_status(42, StatusIn(status="rejected"))

        self.assertEqual(result, {"ok": True})
        publish.assert_called_once_with("report_status_updated")


if __name__ == "__main__":
    unittest.main()
