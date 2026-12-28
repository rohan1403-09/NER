import unittest

from database.landslide_data import (
    build_history_geojson,
    build_landslide_signs,
    build_reference_records,
)


class LandslideReferenceDataTests(unittest.TestCase):
    def test_loads_all_signs_from_dataset_eight(self):
        signs = build_landslide_signs()

        self.assertEqual(len(signs), 5)
        self.assertEqual(signs[0]["crack"], "Tension crack")
        self.assertTrue(signs[0]["image_url"].startswith("https://"))

    def test_imports_all_supplied_csv_rows_and_only_maps_geographic_sources(self):
        records = build_reference_records()

        self.assertGreater(len(records), 80)
        self.assertIn("landslide_data_8.csv", {record["source_file"] for record in records})
        self.assertEqual(
            sum(record["source_file"] == "landslide_data_3.csv" for record in records),
            5,
        )
        self.assertTrue(
            any(record["source_file"] == "landslide_data_5.csv" for record in records)
        )
        corridor = next(
            record
            for record in records
            if record["source_file"] == "landslide_data_5.csv"
            and "West Bengal" in record["data"].get("State", "")
        )
        self.assertIsNone(corridor["latitude"])
        self.assertTrue(
            any(
                record["source_file"] == "landslide_data_2.csv"
                and record["latitude"] is None
                for record in records
            )
        )
        self.assertTrue(
            all(
                record["location_precision"] == "state-reference"
                for record in records
                if record["latitude"] is not None
            )
        )

    def test_map_features_group_rows_at_approximate_state_references(self):
        geojson = build_history_geojson(build_reference_records())

        self.assertEqual(geojson["type"], "FeatureCollection")
        self.assertEqual(len(geojson["features"]), 8)
        feature = next(
            item for item in geojson["features"] if item["properties"]["state"] == "Assam"
        )
        self.assertGreater(feature["properties"]["record_count"], 1)
        self.assertIn(
            "not the event location", feature["properties"]["location_precision"]
        )
        self.assertEqual(len(feature["geometry"]["coordinates"]), 2)
        self.assertEqual(feature["geometry"]["type"], "Point")

    def test_historical_road_impacts_are_counted_from_csv_rows(self):
        geojson = build_history_geojson(build_reference_records())
        sikkim = next(
            item for item in geojson["features"] if item["properties"]["state"] == "Sikkim"
        )

        self.assertGreater(sikkim["properties"]["road_disruption_count"], 0)
        self.assertTrue(
            any(
                record["source_file"] == "landslide_data_5.csv"
                and record["row_number"]
                for record in sikkim["properties"]["records"]
            )
        )


if __name__ == "__main__":
    unittest.main()
