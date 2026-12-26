"""Each finished envelope is persisted before the next download starts."""
import asyncio
import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace

from custom_components.usgs_streamflow.const import StatsParamConfig
from custom_components.usgs_streamflow.stats_coordinator import USGSStatsCoordinator
from tests import _ha


class Client:
    async def get_daily_means(self, site, param, stat, start, end):
        if param == "72019":
            raise asyncio.CancelledError
        return [(date(y, 6, 11), 1.0) for y in range(2001, 2031)]


class TestIncrementalSave(unittest.TestCase):
    def test_cancelled_build_keeps_finished_envelopes(self):
        _ha.set_now(datetime(2026, 6, 11, tzinfo=UTC))
        source = SimpleNamespace(site_id="X", site_name="T", data=None)
        coord = USGSStatsCoordinator(
            object(),
            source,
            Client(),
            {"00060": StatsParamConfig(), "72019": StatsParamConfig()},
        )

        async def go():
            with self.assertRaises(asyncio.CancelledError):
                await coord._ensure_envelopes()
            return await coord._store.async_load()

        saved = asyncio.run(go())
        self.assertIn("00060", saved["envelopes"])


if __name__ == "__main__":
    unittest.main()
