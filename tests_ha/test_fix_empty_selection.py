"""Unchecking every parameter must not mean "all of them"."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.usgs_streamflow.const import (
    CONF_ENABLED_PARAMETERS,
    CONF_SITE_ID,
    CONF_SITE_NAME,
    DOMAIN,
    USGS_IV_URL,
)

from .helpers import SITE_ID, SITE_NAME, iv_json


async def _unique_ids(hass, aioclient_mock, options) -> set[str]:
    aioclient_mock.get(USGS_IV_URL, json=iv_json("00060", "00065"))
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"usgs_{SITE_ID}",
        title=SITE_NAME,
        data={CONF_SITE_ID: SITE_ID, CONF_SITE_NAME: SITE_NAME},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    return {
        item.unique_id
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }


async def test_empty_selection_creates_only_the_status_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    found = await _unique_ids(hass, aioclient_mock, {CONF_ENABLED_PARAMETERS: []})
    assert found == {f"usgs_{SITE_ID}_status"}


async def test_unset_selection_still_means_all(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    found = await _unique_ids(hass, aioclient_mock, {})
    assert f"usgs_{SITE_ID}_00060" in found
    assert f"usgs_{SITE_ID}_00065" in found
