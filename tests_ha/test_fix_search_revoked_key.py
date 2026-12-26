"""A revoked saved API key must not block adding another gauge."""
from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.usgs_streamflow.client import (
    ModernClient,
    SiteHit,
    UsgsHttpStatusError,
)
from custom_components.usgs_streamflow.const import CONF_API_KEY, DOMAIN


async def test_search_falls_back_and_does_not_prefill_the_bad_key(
    hass: HomeAssistant, modern_entry, aioclient_mock: AiohttpClientMocker, monkeypatch
) -> None:
    modern_entry.add_to_hass(hass)  # its key is OLD_KEY
    used: list[str] = []

    async def search(self, term, *, state=None):
        used.append(self._api_key)
        if self._api_key == "OLD_KEY":
            raise UsgsHttpStatusError(403)
        return [SiteHit(site_id="06710247", site_name="Another Gauge")]

    monkeypatch.setattr(ModernClient, "search_sites", search)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"search_term": "06710247"}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "select_site"
    assert used == ["OLD_KEY", "DEMO_KEY"]
    key_field = next(k for k in result["data_schema"].schema if k == CONF_API_KEY)
    prefill = (key_field.description or {}).get("suggested_value")
    if prefill is None:
        prefill = key_field.default()
    assert prefill == ""
