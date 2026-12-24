"""The startup history requests run together, and one failure stays contained."""
import asyncio
import unittest
from datetime import UTC, datetime

from custom_components.usgs_streamflow.coordinator import USGSStreamflowCoordinator
from tests import _ha

NOW = datetime(2026, 6, 11, 4, 0, tzinfo=UTC)


class Client:
    def __init__(self):
        self.running = self.peak = 0

    async def get_recent_values(self, site, param, minutes):
        self.running += 1
        self.peak = max(self.peak, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        if param == "00065":
            raise ValueError("boom")
        return [(NOW, 1.0)]


class TestConcurrentSeed(unittest.TestCase):
    def test_requests_overlap_and_failures_are_isolated(self):
        _ha.set_now(NOW)
        client = Client()
        coord = USGSStreamflowCoordinator(object(), "X", "T", client=client)

        asyncio.run(coord._seed_history())

        self.assertEqual(client.peak, 3)
        self.assertEqual(list(coord._history["00060"]), [(NOW, 1.0)])
        self.assertEqual(list(coord._history["72019"]), [(NOW, 1.0)])


if __name__ == "__main__":
    unittest.main()
