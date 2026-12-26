"""Rate and trend sensors must go unknown when their parameter stops reporting."""
import asyncio
import unittest
from datetime import UTC, datetime, timedelta

from custom_components.usgs_streamflow import client as usgs
from custom_components.usgs_streamflow.coordinator import USGSStreamflowCoordinator
from custom_components.usgs_streamflow.sensor import _compute_rate, _compute_trend
from tests import _ha

START = datetime(2026, 6, 11, 4, 0, tzinfo=UTC)
GAUGE = "00065"
MISSING = object()


class Client:
    uses_auth = False
    gauge = None

    async def get_latest_values(self, site_id, params):
        readings = {"00060": usgs.Reading(100.0, _ha._state["now"])}
        if self.gauge is not MISSING:
            readings[GAUGE] = self.gauge
        return usgs.LatestResult(readings)

    async def get_recent_values(self, *args):
        return []


class TestStaleRate(unittest.TestCase):
    def setUp(self):
        _ha.set_now(START)
        self.client = Client()
        self.coord = USGSStreamflowCoordinator(object(), "X", "Test", client=self.client)

    def _poll(self, minutes, gauge):
        now = START + timedelta(minutes=minutes)
        _ha.set_now(now)
        self.client.gauge = gauge(now)
        self.coord.data = asyncio.run(self.coord._async_update_data())
        return self.coord.recent_points(GAUGE, 60)

    def _rise(self):
        for i in range(3):
            points = self._poll(i * 15, lambda now, i=i: usgs.Reading(2.0 + i, now))
        self.assertEqual(_compute_trend(points, 0.02, 0.0), "rising")

    def test_value_goes_missing(self):
        self._rise()
        points = self._poll(45, lambda now: usgs.Reading(None, now))
        self.assertIsNone(_compute_rate(points))

    def test_parameter_disappears_from_the_response(self):
        self._rise()
        self.assertEqual(self._poll(45, lambda now: MISSING), [])

    def test_same_observation_repeated_for_hours(self):
        self._rise()
        frozen = usgs.Reading(4.0, START + timedelta(minutes=30))
        # A gauge that transmits only every few hours keeps its trend...
        self.assertTrue(self._poll(270, lambda now: frozen))
        # ...but past six hours the last answer is too old to repeat.
        self.assertEqual(self._poll(405, lambda now: frozen), [])

    def test_recovers_when_readings_resume(self):
        self._rise()
        self._poll(45, lambda now: usgs.Reading(None, now))
        points = self._poll(60, lambda now: usgs.Reading(5.0, now))
        self.assertIsNotNone(_compute_rate(points))


if __name__ == "__main__":
    unittest.main()
