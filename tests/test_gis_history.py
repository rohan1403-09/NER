import unittest
from unittest.mock import patch

import gis


class HistoricalCsvRouteTests(unittest.TestCase):
    def test_history_route_reads_the_supplied_csvs_directly(self):
        with patch("gis.db.rows", side_effect=AssertionError("database should not be queried")):
            history = gis.geo_historical_landslide_data()

        self.assertEqual(history["type"], "FeatureCollection")
        self.assertEqual(len(history["features"]), 8)


if __name__ == "__main__":
    unittest.main()
