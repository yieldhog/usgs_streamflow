"""An emptied API key field must clear the key.

The frontend omits an emptied optional field, so these submit without it.
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.usgs_streamflow.const import CONF_API_KEY, CONF_BACKEND


async def test_options_key_can_be_cleared(hass: HomeAssistant, modern_entry) -> None:
    modern_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(modern_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval_minutes": 30}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert modern_entry.options[CONF_API_KEY] == ""
    assert modern_entry.options[CONF_BACKEND] == "modern"


async def test_options_form_still_shows_the_saved_key(
    hass: HomeAssistant, modern_entry
) -> None:
    modern_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(modern_entry.entry_id)

    field = next(k for k in result["data_schema"].schema if k == CONF_API_KEY)
    assert field.description == {"suggested_value": "OLD_KEY"}
