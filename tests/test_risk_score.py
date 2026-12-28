import unittest
from unittest.mock import patch

import services


class RiskScoreTests(unittest.TestCase):
    def test_score_uses_0_to_50_scale_and_preserves_existing_tier(self):
        conditions = {
            "rain_24h": 50,
            "rain_72h": 100,
            "soil_moisture_pct": 70,
        }
        with (
            patch("services.conditions", return_value=conditions),
            patch("services.slope_at", return_value=None),
            patch("services.db.rows", return_value=[]),
        ):
            risk = services.assess(0, 0)

        self.assertEqual(risk["score"], 25)
        self.assertEqual(risk["level"], "high")

    def test_moderate_tier_starts_at_13_on_the_0_to_50_scale(self):
        conditions = {
            "rain_24h": 10,
            "rain_72h": 100,
            "soil_moisture_pct": 55,
        }
        with (
            patch("services.conditions", return_value=conditions),
            patch("services.slope_at", return_value=None),
            patch("services.db.rows", return_value=[]),
        ):
            risk = services.assess(0, 0)

        self.assertEqual(risk["score"], 13)
        self.assertEqual(risk["level"], "moderate")

    def test_score_caps_at_50(self):
        conditions = {
            "rain_24h": 100,
            "rain_72h": 200,
            "soil_moisture_pct": 85,
        }
        reports = [{"latitude": 0, "longitude": 0}] * 3
        with (
            patch("services.conditions", return_value=conditions),
            patch("services.slope_at", return_value={"slope_deg": 30}),
            patch("services.db.rows", return_value=reports),
        ):
            risk = services.assess(0, 0)

        self.assertEqual(risk["score"], 50)
        self.assertEqual(risk["level"], "critical")


if __name__ == "__main__":
    unittest.main()
