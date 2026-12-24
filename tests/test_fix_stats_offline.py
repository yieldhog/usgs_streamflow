"""Statistics must not rank readings from an offline station or a failed poll."""
import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace

from custom_components.usgs_streamflow import streamflow_stats as st
from custom_components.usgs_streamflow.const import StatsParamConfig
from custom_components.usgs_streamflow.stats_coordinator import USGSStatsCoordinator
from tests import _ha

NOW = datetime(2026, 6, 11, 4, 0, tzinfo=UTC)


class TestStatsFollowTheSource(unittest.TestCase):
    def setUp(self):
        _ha.set_now(NOW)
        self.source = SimpleNamespace(
            site_id="X",
            site_name="Test",
            last_update_success=True,
            data=SimpleNamespace(
                values={"00060": 16.0},
                reading_times={"00060": NOW},
                station_offline=False,
            ),
        )
        self.coord = USGSStatsCoordinator(
            object(), self.source, None, {"00060": StatsParamConfig()}
        )
        self.coord.envelopes["00060"] = st.build_envelope(
            [(date(y, 6, 11), float(y - 2000)) for y in range(2001, 2031)],
            param_cd="00060",
            statistic_id="00003",
            min_samples=5,
            built=NOW,
        )

    def test_online_station_has_a_result(self):
        self.assertIn("00060", self.coord._compute())

    def test_offline_station_has_none(self):
        self.source.data.station_offline = True
        self.assertEqual(self.coord._compute(), {})

    def test_failed_poll_has_none_until_it_recovers(self):
        self.source.last_update_success = False
        self.coord._handle_source_update()
        self.assertEqual(self.coord.data, {})
        self.source.last_update_success = True
        self.coord._handle_source_update()
        self.assertIn("00060", self.coord.data)


if __name__ == "__main__":
    unittest.main()
