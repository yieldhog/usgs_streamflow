"""Reauth must reload the entry exactly once, whatever state it is in."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

import custom_components.usgs_streamflow as integration
from custom_components.usgs_streamflow.client import MODERN_BASE_URL
from custom_components.usgs_streamflow.const import CONF_API_KEY, DOMAIN

from .helpers import modern_latest_json, modern_tsm_json

TSM_URL = f"{MODERN_BASE_URL}/collections/time-series-metadata/items"
LATEST_URL = f"{MODERN_BASE_URL}/collections/latest-continuous/items"
CONTINUOUS_URL = f"{MODERN_BASE_URL}/collections/continuous/items"


def _mock_api(aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(TSM_URL, json=modern_tsm_json("00060"))
    aioclient_mock.get(LATEST_URL, json=modern_latest_json("00060"))
    aioclient_mock.get(CONTINUOUS_URL, json={"features": [], "links": []})


async def _reauth(hass: HomeAssistant, entry, key: str) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: key}
    )
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()


@pytest.mark.parametrize("key", ["NEW_KEY", "OLD_KEY"])
async def test_loaded_entry_reloads_once(
    hass: HomeAssistant, modern_entry, aioclient_mock: AiohttpClientMocker, key
) -> None:
    _mock_api(aioclient_mock)
    modern_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(modern_entry.entry_id)
    await hass.async_block_till_done()

    with patch.object(
        integration, "async_setup_entry", wraps=integration.async_setup_entry
    ) as setup:
        await _reauth(hass, modern_entry, key)

    assert setup.call_count == 1
    assert modern_entry.options[CONF_API_KEY] == key
    assert modern_entry.state is ConfigEntryState.LOADED


async def test_entry_that_failed_setup_is_reloaded(
    hass: HomeAssistant, modern_entry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(LATEST_URL, status=403)
    modern_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(modern_entry.entry_id)
    await hass.async_block_till_done()

    aioclient_mock.clear_requests()
    _mock_api(aioclient_mock)
    await _reauth(hass, modern_entry, "NEW_KEY")

    assert modern_entry.state is ConfigEntryState.LOADED
