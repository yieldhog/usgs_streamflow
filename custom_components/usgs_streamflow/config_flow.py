"""Config flow for USGS Streamflow integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import (
    ModernClient,
    SiteHit,
    UsgsClientError,
    UsgsHttpStatusError,
)
from .const import (
    API_SIGNUP_URL,
    BACKEND_LEGACY,
    BACKEND_MODERN,
    CONF_API_KEY,
    CONF_BACKEND,
    CONF_ENABLE_STATS,
    CONF_ENABLED_PARAMETERS,
    CONF_SCAN_INTERVAL,
    CONF_SITE_ID,
    CONF_SITE_NAME,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
    SITE_NUMBER_RE,
    SUPPORTED_PARAMETERS,
    normalize_site_number,
)

_LOGGER = logging.getLogger(__name__)

USGS_WATER_DATA_URL = "https://waterdata.usgs.gov/nwis/rt"


def _format_site_label(site: SiteHit) -> str:
    """Build the selector label for a search hit (name, number, optional state)."""
    label = f"{site.site_name} (#{site.site_id})"
    if site.state:
        label += f"  [{site.state}]"
    return label


class USGSStreamflowConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for USGS Streamflow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> USGSStreamflowOptionsFlow:
        """Return the options flow handler."""
        return USGSStreamflowOptionsFlow()

    def __init__(self) -> None:
        self._sites: list[SiteHit] = []
        # Saved keys USGS has refused during this flow.
        self._rejected_keys: set[str] = set()

    def _existing_api_key(self) -> str:
        """Return an api.data.gov key from any existing entry, for pre-fill.

        Lets a user who already configured one gauge avoid re-typing the key
        for each additional gauge.
        """
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            key = entry.options.get(CONF_API_KEY) or entry.data.get(CONF_API_KEY)
            if key and key not in self._rejected_keys:
                return str(key)
        return ""

    async def _async_search(self, term: str, state: str) -> list[SiteHit]:
        """Search for sites, getting past a saved key USGS no longer accepts.

        Falls back to another saved key, then the shared DEMO_KEY, so a revoked
        key can't block adding a gauge.  A refused key is also not pre-filled
        on the next step.
        """
        key = self._existing_api_key()
        client = ModernClient(self.hass, api_key=key or None)
        try:
            return await client.search_sites(term, state=state)
        except UsgsHttpStatusError as err:
            if not key or err.status not in (401, 403):
                raise
            self._rejected_keys.add(key)
            return await self._async_search(term, state)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Step 1 — Search for a gauge by name or site number."""
        errors: dict[str, str] = {}

        if user_input is not None:
            search_term = user_input.get("search_term", "").strip()
            state_code = user_input.get("state_code", "").strip()

            if not search_term:
                errors["search_term"] = "search_required"
            elif not SITE_NUMBER_RE.match(
                normalize_site_number(search_term)
            ) and not state_code:
                # Name searches without a state code return thousands of results
                # and can cause the API response to time out or be unparseable.
                errors["state_code"] = "state_required_for_name_search"
            else:
                try:
                    # Search runs on the modern OGC API (the legacy WaterServices
                    # service is being retired). It's keyless-friendly: an
                    # existing entry's key is reused if present, otherwise the
                    # shared DEMO_KEY covers the single search request. The
                    # personal key is collected when the site is added.
                    sites = await self._async_search(search_term, state_code)
                except UsgsClientError as err:
                    # Only treat genuine USGS client/transport failures as
                    # "cannot connect"; let unexpected errors surface as bugs
                    # instead of masking them behind a connection message.
                    _LOGGER.exception("Error contacting USGS site search API: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    if not sites:
                        errors["base"] = "no_sites_found"
                    else:
                        self._sites = sites
                        return await self.async_step_select_site()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("search_term"): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                    vol.Optional("state_code", default=""): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"usgs_url": USGS_WATER_DATA_URL},
        )

    async def async_step_select_site(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Step 2 — Pick a station from the results list."""
        errors: dict[str, str] = {}

        if user_input is not None:
            site_id = user_input["site_id"]
            api_key = user_input.get(CONF_API_KEY, "").strip()
            site = next((s for s in self._sites if s.site_id == site_id), None)
            if site:
                await self.async_set_unique_id(f"usgs_{site_id}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=site.site_name,
                    data={
                        CONF_SITE_ID: site_id,
                        CONF_SITE_NAME: site.site_name,
                    },
                    # New installs default to the modern OGC backend (legacy is
                    # being retired). Existing entries keep whatever they have —
                    # the runtime default stays legacy — so nothing migrates yet.
                    # Key lives in options so the options flow can edit it later.
                    options={
                        CONF_API_KEY: api_key,
                        CONF_BACKEND: BACKEND_MODERN,
                    },
                )
            errors["base"] = "unknown"

        options = [
            SelectOptionDict(value=s.site_id, label=_format_site_label(s))
            for s in self._sites
        ]

        return self.async_show_form(
            step_id="select_site",
            data_schema=vol.Schema(
                {
                    vol.Required("site_id"): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                    vol.Optional(
                        CONF_API_KEY,
                        description={"suggested_value": self._existing_api_key()},
                    ): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "count": str(len(self._sites)),
                "signup_url": API_SIGNUP_URL,
            },
        )

    # -- reauth (Modern backend api.data.gov key) -------------------------- #
    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Start reauth — the Modern backend rejected the api.data.gov key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Collect and validate a new api.data.gov key, then reload the entry."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = user_input.get(CONF_API_KEY, "").strip()
            client = ModernClient(self.hass, api_key=api_key)
            try:
                # A light authenticated call: rejected keys raise 401/403.
                await client.get_site_parameters(entry.data[CONF_SITE_ID])
            except UsgsHttpStatusError as err:
                errors["base"] = (
                    "invalid_auth" if err.status in (401, 403) else "cannot_connect"
                )
            except UsgsClientError:
                errors["base"] = "cannot_connect"
            else:
                # Checked before updating: the listener starts reloading (and is
                # removed) as soon as the entry changes.
                has_listener = bool(entry.update_listeners)
                changed = self.hass.config_entries.async_update_entry(
                    entry, options={**entry.options, CONF_API_KEY: api_key}
                )
                # A loaded entry's update listener reloads it on a change.  An
                # entry that failed setup has no listener, and an unchanged key
                # doesn't call one, so schedule the reload for those.
                if not (changed and has_listener):
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"signup_url": API_SIGNUP_URL},
        )


class USGSStreamflowOptionsFlow(config_entries.OptionsFlow):
    """Options: poll interval and which parameters create sensors."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Manage the integration options."""
        if user_input is not None:
            # Merge over existing options so a field not shown in this form
            # (e.g. the advanced backend selector when Advanced Mode is off) is
            # preserved rather than dropped.
            new_options = {**self.config_entry.options, **user_input}
            # Except the key: the frontend leaves out a field the user emptied,
            # so here a missing key means "clear it".
            new_options[CONF_API_KEY] = user_input.get(CONF_API_KEY, "")
            return self.async_create_entry(title="", data=new_options)

        options = self.config_entry.options
        fields: dict[Any, Any] = {
            # suggested_value, not default: a default would be filled back in
            # when the user empties the field.
            vol.Optional(
                CONF_API_KEY,
                description={"suggested_value": options.get(CONF_API_KEY, "")},
            ): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL_MINUTES,
                    max=MAX_SCAN_INTERVAL_MINUTES,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )
            ),
            vol.Optional(
                CONF_ENABLED_PARAMETERS,
                default=options.get(
                    CONF_ENABLED_PARAMETERS, list(SUPPORTED_PARAMETERS)
                ),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=code, label=label)
                        for code, label in SUPPORTED_PARAMETERS.items()
                    ],
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            vol.Optional(
                CONF_ENABLE_STATS,
                default=options.get(CONF_ENABLE_STATS, False),
            ): BooleanSelector(),
        }

        # API backend is an advanced choice (the modern API is still alpha), so
        # only expose it when Home Assistant Advanced Mode is enabled.
        if self.show_advanced_options:
            fields[
                vol.Optional(
                    CONF_BACKEND,
                    default=options.get(CONF_BACKEND, BACKEND_LEGACY),
                )
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(
                            value=BACKEND_LEGACY,
                            label="Legacy — WaterServices (current, stable)",
                        ),
                        SelectOptionDict(
                            value=BACKEND_MODERN,
                            label="Modern — Water Data OGC API (beta)",
                        ),
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(fields),
            description_placeholders={"signup_url": API_SIGNUP_URL},
        )
