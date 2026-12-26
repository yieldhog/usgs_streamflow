"""Switching off the retiring API must not depend on Advanced Mode."""
import asyncio
import json
import pathlib
import unittest

from custom_components.usgs_streamflow.config_flow import USGSStreamflowOptionsFlow
from tests import _ha  # noqa: F401  (side effect: installs HA stubs)

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components/usgs_streamflow"


class _Entry:
    options = {"backend": "legacy"}


class TestBackendSelector(unittest.TestCase):
    def test_form_offers_the_backend_without_advanced_mode(self):
        flow = USGSStreamflowOptionsFlow()
        flow.config_entry = _Entry()
        flow.show_advanced_options = False
        form = asyncio.run(flow.async_step_init(None))
        self.assertIn("backend", {marker.key for marker in form["schema"].fields})

    def test_instructions_do_not_mention_advanced_mode(self):
        for name in ("strings.json", "translations/en.json"):
            text = json.dumps(json.loads((ROOT / name).read_text(encoding="utf-8")))
            self.assertNotIn("Advanced Mode", text, name)


if __name__ == "__main__":
    unittest.main()
