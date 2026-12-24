"""The modern backend asks only for the data it reads."""
import asyncio
import unittest

from custom_components.usgs_streamflow.client import ModernClient
from tests import _ha


class TestSlimRequests(unittest.TestCase):
    def _params(self, call):
        session = _ha.FakeSession([_ha.FakeResp(json_data={"features": []})])
        _ha.set_session(session)
        asyncio.run(call(ModernClient(object(), api_key="K")))
        return session.calls[0]["params"]

    def test_daily_record_is_one_large_slim_page(self):
        params = self._params(
            lambda c: c.get_daily_means(
                "X", "00060", "00003", "1996-01-01", "2026-01-01"
            )
        )
        self.assertEqual(params["limit"], "50000")
        self.assertEqual(params["skipGeometry"], "true")
        self.assertEqual(params["properties"], "time,value")

    def test_recent_values_are_slim(self):
        params = self._params(lambda c: c.get_recent_values("X", "00060", 180))
        self.assertEqual(params["skipGeometry"], "true")
        self.assertEqual(params["properties"], "time,value")

    def test_latest_values_skip_geometry_but_keep_properties(self):
        params = self._params(lambda c: c.get_latest_values("X", ["00060"]))
        self.assertEqual(params["skipGeometry"], "true")
        self.assertNotIn("properties", params)


if __name__ == "__main__":
    unittest.main()
