import os
import unittest
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import alerts
import gis


class MapReadAccessTests(unittest.TestCase):
    @patch("gis.db.rows", return_value=[])
    def test_non_admin_reports_query_is_limited_to_verified(self, rows):
        gis.geo_reports(lat=None, lon=None, user={"role": "district_user"})

        rows.assert_called_once_with(
            "reports",
            filters={"status": "verified"},
            order="created_at",
            limit=500,
        )

    @patch("gis.db.rows", return_value=[])
    def test_non_admin_alert_query_is_limited_to_active(self, rows):
        gis.geo_alerts(lat=None, lon=None, user={"role": "district_user"})

        rows.assert_called_once_with(
            "alerts",
            filters={"status": "active"},
            order="created_at",
            limit=500,
        )

    @patch("alerts.db.rows", return_value=[])
    def test_non_admin_alert_feed_is_limited_to_active(self, rows):
        alerts.list_alerts(lat=None, lon=None, user={"role": "district_user"})

        rows.assert_called_once_with(
            "alerts",
            filters={"status": "active"},
            order="created_at",
            limit=100,
        )

    @patch("gis.db.rows", return_value=[])
    def test_admin_report_query_keeps_pending_and_verified_rows(self, rows):
        gis.geo_reports(lat=None, lon=None, user={"role": "admin"})

        rows.assert_called_once_with(
            "reports",
            filters=None,
            order="created_at",
            limit=500,
        )


if __name__ == "__main__":
    unittest.main()
