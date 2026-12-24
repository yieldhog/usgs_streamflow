"""A parameter whose own reading is old must not be shown as current."""
import unittest
from datetime import UTC, datetime

from custom_components.usgs_streamflow import client as usgs
from custom_components.usgs_streamflow.coordinator import USGSStreamflowCoordinator
from tests import _ha

NOW = datetime(2026, 6, 11, 4, 0, tzinfo=UTC)
RECENT = datetime(2026, 6, 11, 3, 30, tzinfo=UTC)
DEAD = datetime(2019, 10, 1, 16, 15, tzinfo=UTC)


def build(**readings):
    coord = USGSStreamflowCoordinator.__new__(USGSStreamflowCoordinator)
    return coord._build_coordinator_data(
        usgs.LatestResult(
            readings={
                code.removeprefix("p"): usgs.Reading(value, when)
                for code, (value, when) in readings.items()
            }
        )
    )


class TestStaleParameter(unittest.TestCase):
    def setUp(self):
        _ha.set_now(NOW)

    def test_old_reading_is_blanked_while_station_stays_online(self):
        data = build(p00060=(8600.0, RECENT), p00010=(24.3, DEAD))
        self.assertFalse(data.station_offline)
        self.assertEqual(data.values["00060"], 8600.0)
        self.assertIsNone(data.values["00010"])
        # Still a reported sensor, with its age visible.
        self.assertIn("00010", data.reported_params)
        self.assertEqual(data.reading_times["00010"], DEAD)

    def test_reading_without_a_timestamp_is_left_alone(self):
        data = build(p00060=(8600.0, RECENT), p00010=(6.5, None))
        self.assertEqual(data.values["00010"], 6.5)

    def test_offline_station_is_unchanged(self):
        data = build(p00010=(24.3, DEAD))
        self.assertTrue(data.station_offline)
        self.assertEqual(data.values["00010"], 24.3)


if __name__ == "__main__":
    unittest.main()
