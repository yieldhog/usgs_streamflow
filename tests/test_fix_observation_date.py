"""UTC timestamps must be ranked against the local calendar day."""
import unittest
from datetime import UTC, date, datetime, timedelta, timezone

from custom_components.usgs_streamflow import stats_coordinator as sc
from tests import _ha

EASTERN = timezone(timedelta(hours=-5))


class TestObservationDate(unittest.TestCase):
    def setUp(self):
        previous = _ha._state.get("tz", UTC)
        self.addCleanup(_ha._state.__setitem__, "tz", previous)
        _ha._state["tz"] = EASTERN

    def test_utc_evening_reading_belongs_to_the_local_day(self):
        reading = datetime(2026, 6, 12, 1, 0, tzinfo=UTC)  # 8 pm on the 11th
        self.assertEqual(sc._observation_date(reading), date(2026, 6, 11))

    def test_a_gauges_own_offset_is_trusted(self):
        pacific = timezone(timedelta(hours=-8))
        reading = datetime(2026, 6, 11, 23, 30, tzinfo=pacific)
        self.assertEqual(sc._observation_date(reading), date(2026, 6, 11))


if __name__ == "__main__":
    unittest.main()
