"""A long Retry-After must not stall a poll, setup or the config dialog."""
import asyncio
import unittest

from custom_components.usgs_streamflow import client as usgs
from tests import _ha


class TestRetryAfterCap(unittest.TestCase):
    def setUp(self):
        real = usgs.asyncio
        self.addCleanup(setattr, usgs, "asyncio", real)
        self.slept = _ha.patch_no_sleep(usgs)

    def _search(self, *responses):
        session = _ha.FakeSession(responses)
        _ha.set_session(session)
        client = usgs.ModernClient(object(), api_key="K")
        return session, lambda: asyncio.run(client.search_sites("01646500"))

    def test_long_retry_after_fails_at_once(self):
        for value in ("3600", "inf"):
            with self.subTest(value=value):
                self.slept.clear()
                session, run = self._search(
                    _ha.FakeResp(status=429, headers={"Retry-After": value})
                )
                with self.assertRaises(usgs.UsgsHttpStatusError) as ctx:
                    run()
                self.assertEqual(ctx.exception.status, 429)
                self.assertEqual(self.slept, [])
                self.assertEqual(len(session.calls), 1)

    def test_short_retry_after_is_still_honored(self):
        _, run = self._search(
            _ha.FakeResp(status=429, headers={"Retry-After": "5"}),
            _ha.FakeResp(json_data={"features": []}),
        )
        self.assertEqual(run(), [])
        self.assertEqual(self.slept, [5.0])


if __name__ == "__main__":
    unittest.main()
