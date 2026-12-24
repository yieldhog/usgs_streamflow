"""Statistics envelopes: refresh timer, late arrival and retry.

These need the real DataUpdateCoordinator timer, which the stub suite does not
model.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.usgs_streamflow.const import (
    CONF_ENABLE_STATS,
    CONF_SITE_ID,
    CONF_SITE_NAME,
    DOMAIN,
    USGS_DV_URL,
    USGS_IV_URL,
)
from custom_components.usgs_streamflow.stats_coordinator import USGSStatsCoordinator

from .helpers import SITE_ID, SITE_NAME, dv_json_today, iv_json

CONDITION_ID = f"usgs_{SITE_ID}_00060_condition"


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"usgs_{SITE_ID}",
        title=SITE_NAME,
        data={CONF_SITE_ID: SITE_ID, CONF_SITE_NAME: SITE_NAME},
        options={CONF_ENABLE_STATS: True},
    )


def _has_condition_sensor(hass: HomeAssistant) -> bool:
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, CONDITION_ID) is not None


async def _advance(hass: HomeAssistant, freezer, hours: int) -> None:
    """Move time forward one poll interval at a time."""
    for _ in range(hours * 4):
        freezer.tick(timedelta(minutes=15))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)


async def test_source_polls_do_not_postpone_the_envelope_refresh(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    aioclient_mock.get(USGS_IV_URL, json=iv_json("00060"))
    aioclient_mock.get(USGS_DV_URL, json=dv_json_today())
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    original = USGSStatsCoordinator._ensure_envelopes
    checks = 0

    async def counting(self):
        nonlocal checks
        checks += 1
        await original(self)

    with patch.object(USGSStatsCoordinator, "_ensure_envelopes", counting):
        await _advance(hass, freezer, 13)

    assert checks >= 1


async def test_sensors_added_when_a_slow_build_finishes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    release = asyncio.Event()

    async def slow_dv(method, url, data):
        await release.wait()
        return AiohttpClientMockResponse(method, url, json=dv_json_today())

    aioclient_mock.get(USGS_IV_URL, json=iv_json("00060"))
    aioclient_mock.get(USGS_DV_URL, side_effect=slow_dv)
    entry = _entry()
    entry.add_to_hass(hass)
    with patch("custom_components.usgs_streamflow.STATS_SETUP_TIMEOUT_SECONDS", 0.01):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not _has_condition_sensor(hass)

    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert _has_condition_sensor(hass)


async def test_failed_first_download_is_retried_without_a_reload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    calls = 0

    async def flaky_dv(method, url, data):
        nonlocal calls
        calls += 1
        if calls == 1:
            return AiohttpClientMockResponse(method, url, status=500)
        return AiohttpClientMockResponse(method, url, json=dv_json_today())

    aioclient_mock.get(USGS_IV_URL, json=iv_json("00060"))
    aioclient_mock.get(USGS_DV_URL, side_effect=flaky_dv)
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not _has_condition_sensor(hass)

    await _advance(hass, freezer, 13)

    assert _has_condition_sensor(hass)
