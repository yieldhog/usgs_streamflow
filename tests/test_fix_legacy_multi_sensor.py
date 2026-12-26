"""Legacy parsing when USGS returns several sensors for one parameter.

WaterServices returns one ``values`` block per sensor.  At USGS 01646500 the
first water-temperature block is a discontinued sensor whose last reading is
from 2019; reading only that block reported it as current.
"""
import unittest
from datetime import date

from custom_components.usgs_streamflow import client as usgs
from tests import _ha  # noqa: F401  (side effect: installs HA stubs)

OLD = "2019-10-01T12:15:00.000-04:00"
NEW = "2026-06-11T03:30:00.000-04:00"


def block(*points):
    return {"value": [{"value": v, "dateTime": d} for d, v in points]}


def payload(*blocks):
    return {
        "value": {
            "timeSeries": [
                {
                    "variable": {"variableCode": [{"value": "00010"}]},
                    "values": list(blocks),
                }
            ]
        }
    }


class TestLatest(unittest.TestCase):
    def _reading(self, *blocks):
        return usgs.LegacyClient._parse_latest(payload(*blocks)).readings.get("00010")

    def test_discontinued_sensor_listed_first_is_ignored(self):
        reading = self._reading(block((OLD, "24.3")), block((NEW, "6.5")))
        self.assertEqual(reading.value, 6.5)
        self.assertEqual(reading.reading_time.year, 2026)

    def test_order_does_not_matter(self):
        reading = self._reading(block((NEW, "6.5")), block((OLD, "24.3")))
        self.assertEqual(reading.value, 6.5)

    def test_empty_first_block_does_not_hide_the_parameter(self):
        self.assertEqual(self._reading(block(), block((NEW, "6.5"))).value, 6.5)

    def test_same_time_prefers_the_sensor_with_a_value(self):
        reading = self._reading(block((NEW, "-999999")), block((NEW, "6.5")))
        self.assertEqual(reading.value, 6.5)

    def test_two_live_sensors_do_not_alternate(self):
        earlier = "2026-06-11T03:15:00.000-04:00"
        for first, second in ((earlier, NEW), (NEW, earlier), (NEW, NEW)):
            reading = self._reading(block((first, "6.5")), block((second, "9.9")))
            self.assertEqual(reading.value, 6.5)

    def test_live_sensors_after_a_dead_one_use_the_first_live_one(self):
        reading = self._reading(
            block((OLD, "24.3")), block((NEW, "6.5")), block((NEW, "9.9"))
        )
        self.assertEqual(reading.value, 6.5)

    def test_no_data_in_any_block_creates_no_reading(self):
        self.assertIsNone(self._reading(block(), block()))


class TestHistory(unittest.TestCase):
    def test_recent_values_come_from_the_current_sensor_only(self):
        points = usgs._parse_instantaneous_series(
            payload(block((OLD, "24.3")), block((NEW, "6.5")))
        )
        self.assertEqual([v for _, v in points], [6.5])

    def test_daily_record_keeps_a_replaced_sensors_history(self):
        records = usgs._parse_daily_values(
            payload(
                block(("2026-01-02", "8"), ("2026-01-03", "9")),
                block(("2019-01-01", "1"), ("2026-01-02", "99")),
            )
        )
        self.assertEqual(
            sorted(records),
            [(date(2019, 1, 1), 1.0), (date(2026, 1, 2), 8.0), (date(2026, 1, 3), 9.0)],
        )


if __name__ == "__main__":
    unittest.main()
