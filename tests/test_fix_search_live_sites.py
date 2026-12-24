"""Modern site search must only offer sites that have continuous data."""
import asyncio
import json
import unittest

from custom_components.usgs_streamflow.client import ModernClient
from tests import _ha


def site(number, name="SITE"):
    return {
        "properties": {
            "monitoring_location_number": number,
            "monitoring_location_name": name,
        }
    }


def series(*numbers):
    return {
        "features": [
            {"properties": {"monitoring_location_id": f"USGS-{n}"}} for n in numbers
        ]
    }


class TestSearchOnlyLiveSites(unittest.TestCase):
    def _search(self, *responses):
        session = _ha.FakeSession(responses)
        _ha.set_session(session)
        hits = asyncio.run(
            ModernClient(object(), api_key="K").search_sites("bear", state="CO")
        )
        return [hit.site_id for hit in hits], session.calls

    def test_sites_without_a_continuous_series_are_dropped(self):
        ids, calls = self._search(
            _ha.FakeResp(json_data={"features": [site("00000001"), site("00000002")]}),
            _ha.FakeResp(json_data=series("00000002", "00000002")),
        )
        self.assertEqual(ids, ["00000002"])
        self.assertTrue(calls[1]["url"].endswith("/time-series-metadata/items"))
        body = json.loads(calls[1]["data"])
        self.assertEqual(body["args"][0]["args"][1], ["USGS-00000001", "USGS-00000002"])
        self.assertEqual(body["args"][1]["args"][1], "Points")

    def test_checks_further_chunks_until_enough_are_found(self):
        numbers = [f"{i:08d}" for i in range(600)]
        ids, calls = self._search(
            _ha.FakeResp(json_data={"features": [site(n) for n in numbers]}),
            _ha.FakeResp(json_data=series(*numbers[:5])),
            _ha.FakeResp(json_data=series(*numbers[250:300])),
        )
        self.assertEqual(len(ids), 50)
        self.assertEqual(ids[:6], numbers[:5] + [numbers[250]])
        self.assertEqual(len(calls), 3)

    def test_nothing_live_means_no_hits(self):
        ids, _ = self._search(
            _ha.FakeResp(json_data={"features": [site("00000001")]}),
            _ha.FakeResp(json_data=series()),
        )
        self.assertEqual(ids, [])

    def test_no_data_check_when_nothing_matched(self):
        _, calls = self._search(_ha.FakeResp(json_data={"features": []}))
        self.assertEqual(len(calls), 1)

    def test_failed_check_still_returns_the_search(self):
        ids, _ = self._search(
            _ha.FakeResp(json_data={"features": [site("00000001")]}),
            _ha.FakeResp(status=500),
        )
        self.assertEqual(ids, ["00000001"])


if __name__ == "__main__":
    unittest.main()
