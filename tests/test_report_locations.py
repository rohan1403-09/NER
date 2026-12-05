import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import core
import reports
from fastapi import HTTPException


class FakeCursor:
    lastrowid = 42


class FakeConnection:
    def __init__(self):
        self.executed = []

    def execute(self, sql, args=()):
        self.executed.append((sql, args))
        return FakeCursor()

    def commit(self):
        pass

    def close(self):
        pass


class ReportLocationTests(unittest.TestCase):
    @patch("reports.services.publish_map_update")
    @patch("reports.conn")
    def test_submitted_report_saves_location_and_refreshes_map(self, conn, publish):
        connection = FakeConnection()
        conn.return_value = connection

        result = reports.create_report(
            category="road_blockage",
            location="Main Street, Ghaziabad",
            description="Road is blocked",
            lat="28.61",
            lon="77.20",
            media=[],
            user={"id": 7},
        )

        self.assertEqual(result["status"], "pending")
        self.assertIn("unverified", result["message"])
        sql, args = connection.executed[0]
        self.assertIn("location", sql)
        self.assertEqual(args[3], "Main Street, Ghaziabad")
        self.assertEqual(args[4:6], (28.61, 77.2))
        publish.assert_called_once_with("report_submitted")

    @patch("reports.conn")
    def test_report_without_coordinates_is_rejected(self, conn):
        with self.assertRaises(HTTPException) as error:
            reports.create_report(
                category="landslide",
                location="Hill Road",
                description="Slope is sliding",
                lat=None,
                lon=None,
                media=[],
                user={"id": 7},
            )

        self.assertEqual(error.exception.status_code, 400)
        conn.assert_not_called()

    def test_database_adds_location_column_to_existing_report_table(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "existing.sqlite3"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute(
                    "CREATE TABLE reports (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                    "category TEXT NOT NULL, description TEXT, lat REAL, lon REAL, "
                    "status TEXT DEFAULT 'pending', created_at INTEGER NOT NULL)"
                )
                connection.commit()

            with patch("core.DB_PATH", database):
                core.init_db()
                with closing(core.conn()) as connection:
                    columns = {row["name"] for row in connection.execute("PRAGMA table_info(reports)")}

        self.assertIn("location", columns)


if __name__ == "__main__":
    unittest.main()
