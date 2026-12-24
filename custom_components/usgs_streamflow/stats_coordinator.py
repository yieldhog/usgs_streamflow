"""Coordinator for the opt-in percent-of-normal / condition statistics.

This sits beside the main polling coordinator and owns the *slow-moving* half of
the statistics feature: the day-of-year percentile envelopes built from each
gauge's long-term daily record.  Those envelopes are expensive to fetch (~30
years of daily values) but barely change, so they are:

* persisted to disk via a Home Assistant :class:`Store` (so a restart reuses the
  cache instead of re-fetching), and
* rebuilt only when missing or older than ``STATS_REFRESH_DAYS``.

The *fast-moving* half — placing the current reading against its day's envelope —
is cheap and pure, so it is recomputed in-process on every source poll via a
listener, keeping the Condition / Percentile / %-of-Normal sensors in step with
the live value without any extra network traffic.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import streamflow_stats as stats
from .client import UsgsClient, UsgsClientError
from .const import (
    DOMAIN,
    STAT_DAILY_MEAN,
    STATS_MIN_SAMPLES,
    STATS_RECORD_YEARS,
    STATS_REFRESH_DAYS,
    STATS_WINDOW_DAYS,
    StatsParamConfig,
)
from .coordinator import USGSStreamflowCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# How often to wake and check whether any envelope needs rebuilding.  The actual
# rebuild is still gated on STATS_REFRESH_DAYS; this just bounds how stale a
# cache can get before the check runs.
_REFRESH_CHECK_INTERVAL = timedelta(hours=12)


def stats_store(hass: HomeAssistant, site_id: str) -> Store:
    """The persisted percent-of-normal cache Store for one gauge.

    Single source of truth for the store key so the coordinator and entry-removal
    cleanup (``async_remove_entry``) always target the same file.
    """
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}_stats_{site_id}")


def _is_stale(envelope: stats.Envelope, now: datetime) -> bool:
    """True when an envelope is missing its build time or older than the refresh window."""
    return _older_than_refresh(envelope.built, now)


def _older_than_refresh(stamp: str | None, now: datetime) -> bool:
    """True when an ISO timestamp is missing, unparseable, or past the refresh window."""
    if not stamp:
        return True
    parsed = dt_util.parse_datetime(stamp)
    if parsed is None:
        return True
    return (now - parsed) > timedelta(days=STATS_REFRESH_DAYS)


def _observation_date(reading_dt: datetime) -> date:
    """The calendar day whose statistics a reading should be ranked against.

    Daily records are keyed by the gauge's local day.  Legacy timestamps carry
    the gauge's own offset, but the modern API reports UTC, where an evening
    reading already has tomorrow's date; convert those to Home Assistant's time
    zone, the best stand-in available for the gauge's.
    """
    if reading_dt.utcoffset() == timedelta(0):
        reading_dt = dt_util.as_local(reading_dt)
    return reading_dt.date()


class USGSStatsCoordinator(DataUpdateCoordinator[dict[str, stats.StatsResult]]):
    """Owns the cached envelopes and computes per-parameter statistics."""

    def __init__(
        self,
        hass: HomeAssistant,
        source: USGSStreamflowCoordinator,
        client: UsgsClient,
        params: dict[str, StatsParamConfig],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"USGS Stats {source.site_name}",
            update_interval=_REFRESH_CHECK_INTERVAL,
        )
        self._source = source
        self._client = client
        # Mirror the source's site id so entities bound to this coordinator can
        # read it the same way they do on the main coordinator.
        self.site_id = source.site_id
        # param_cd -> StatsParamConfig, limited to what this station serves.
        self.params = params
        self._store: Store = stats_store(hass, source.site_id)
        self.envelopes: dict[str, stats.Envelope] = {}
        self._cache_loaded = False
        # Params whose most recent rebuild failed and has already been logged.
        # Keeps the rebuild warning to log-once-until-recovery instead of
        # repeating every refresh check; an entry is cleared on the next
        # successful rebuild so a later failure logs afresh.
        self._warned: set[str] = set()
        # param_cd -> ISO time USGS last answered a daily-means query for it
        # with zero records.  Many gauges publish instantaneous values for a
        # parameter (often gauge height) without ever computing a daily mean,
        # so an empty answer is a stable property of the station rather than a
        # transient failure.  Persisted with the envelopes so neither a restart
        # nor the 12-hour check re-downloads an empty record; re-checked once
        # per STATS_REFRESH_DAYS in case USGS starts publishing one.
        self.no_record: dict[str, str] = {}

    # -- coordinator update ------------------------------------------------ #
    async def _async_update_data(self) -> dict[str, stats.StatsResult]:
        """Ensure envelopes are present/fresh, then compute current statistics."""
        await self._ensure_envelopes()
        return self._compute()

    async def _ensure_envelopes(self) -> None:
        """Load the cache once, then (re)build any missing or stale envelope."""
        if not self._cache_loaded:
            await self._load_cache()
            self._cache_loaded = True

        now = dt_util.utcnow()
        for param in self.params:
            existing = self.envelopes.get(param)
            if existing is not None and not _is_stale(existing, now):
                continue
            if param in self.no_record and not _older_than_refresh(
                self.no_record[param], now
            ):
                # USGS recently confirmed there is no daily record to fetch.
                # (A stale envelope from before, if any, is kept meanwhile.)
                continue
            no_record_before = self.no_record.get(param)
            rebuilt = await self._rebuild(param)
            # Save as we go: a build interrupted by an unload or restart keeps
            # the downloads it already finished.
            if rebuilt or self.no_record.get(param) != no_record_before:
                await self._save_cache()

    async def _rebuild(self, param: str) -> bool:
        """Fetch the long-term record for ``param`` and rebuild its envelope.

        Returns ``True`` when a usable envelope was produced.  A fetch failure is
        logged and swallowed so it never breaks setup or the polling cycle; the
        previous cached envelope (if any) is kept and the rebuild retried later.

        A *successful* fetch that returns no records at all means the station
        has no daily-mean series for ``param``.  That is recorded in
        ``no_record`` (and persisted by the caller) instead of being treated as
        a failure, so it is logged once at info level and not re-fetched until
        the refresh window passes.
        """
        end = dt_util.utcnow().date()
        start = date(end.year - STATS_RECORD_YEARS, 1, 1)
        try:
            records = await self._client.get_daily_means(
                self._source.site_id, param, STAT_DAILY_MEAN,
                start.isoformat(), end.isoformat(),
            )
        except UsgsClientError as err:
            if param not in self._warned:
                _LOGGER.warning(
                    "Could not fetch daily history for %s param %s: %s",
                    self._source.site_id, param, err,
                )
                self._warned.add(param)
            return False

        if not records:
            first_time = param not in self.no_record
            self.no_record[param] = dt_util.utcnow().isoformat()
            self._warned.discard(param)
            if first_time:
                _LOGGER.info(
                    "USGS publishes no daily-mean record for %s param %s; "
                    "condition / percentile statistics are not available for it "
                    "(re-checked every %d days)",
                    self._source.site_id, param, STATS_REFRESH_DAYS,
                )
            return False
        # Records exist again, so any earlier "no record" finding is obsolete.
        self.no_record.pop(param, None)

        envelope = stats.build_envelope(
            records,
            param_cd=param,
            statistic_id=STAT_DAILY_MEAN,
            window_days=STATS_WINDOW_DAYS,
            min_samples=STATS_MIN_SAMPLES,
            built=dt_util.utcnow(),
        )
        if envelope is None or not envelope.days:
            if param not in self._warned:
                _LOGGER.warning(
                    "No usable daily history to build a stats envelope for %s param %s",
                    self._source.site_id, param,
                )
                self._warned.add(param)
            return False

        self.envelopes[param] = envelope
        # Rebuild succeeded — allow a future failure to warn again.
        self._warned.discard(param)
        _LOGGER.debug(
            "Built stats envelope for %s param %s: %d days, %d years (%s..%s)",
            self._source.site_id, param, len(envelope.days), envelope.years,
            envelope.record_start, envelope.record_end,
        )
        return True

    # -- pure computation -------------------------------------------------- #
    def _compute(self) -> dict[str, stats.StatsResult]:
        """Place the latest source reading against each envelope (no network)."""
        results: dict[str, stats.StatsResult] = {}
        source_data = self._source.data
        # A failed poll or an offline station leaves the last values in place;
        # ranking them would present old data as the current condition.
        if (
            source_data is None
            or not self._source.last_update_success
            or source_data.station_offline
        ):
            return results
        today = dt_util.as_local(dt_util.utcnow()).date()
        for param, cfg in self.params.items():
            envelope = self.envelopes.get(param)
            if envelope is None:
                continue
            value = source_data.values.get(param)
            if value is None:
                continue
            reading_dt = source_data.reading_times.get(param)
            observation_date = _observation_date(reading_dt) if reading_dt else today
            result = envelope.evaluate(observation_date, value, cfg.invert)
            if result is not None:
                results[param] = result
        return results

    # -- live recompute on each source poll -------------------------------- #
    @callback
    def _handle_source_update(self) -> None:
        """Recompute (cheaply) whenever the source coordinator gets fresh values."""
        # Not async_set_updated_data: that restarts the refresh timer, and the
        # source polls far more often than the timer's 12 hours, so envelopes
        # would never be rebuilt.
        self.data = self._compute()
        self.async_update_listeners()

    def attach_source(self) -> Callable[[], None]:
        """Subscribe to the source coordinator; returns the unsubscribe callback."""
        return self._source.async_add_listener(self._handle_source_update)

    # -- persistence ------------------------------------------------------- #
    async def _load_cache(self) -> None:
        try:
            data = await self._store.async_load()
        except Exception as err:  # noqa: BLE001 - cache is best-effort; rebuild on any read error
            _LOGGER.debug(
                "Could not load stats cache for %s: %s", self._source.site_id, err
            )
            return
        if not data:
            return
        for param, raw in (data.get("envelopes") or {}).items():
            if param not in self.params:
                continue
            try:
                self.envelopes[param] = stats.Envelope.from_dict(raw)
            except (KeyError, ValueError, TypeError):
                # A corrupt or out-of-schema cache entry is simply rebuilt.
                _LOGGER.debug("Discarding unreadable stats cache for %s", param)
        # Additive key: caches written before it existed simply lack it, and an
        # older version of the integration ignores it, so no store migration.
        no_record = data.get("no_record")
        if isinstance(no_record, dict):
            for param, stamp in no_record.items():
                if param in self.params and isinstance(stamp, str):
                    self.no_record[param] = stamp

    async def _save_cache(self) -> None:
        try:
            await self._store.async_save(
                {
                    "envelopes": {
                        p: e.to_dict() for p, e in self.envelopes.items()
                    },
                    "no_record": dict(self.no_record),
                }
            )
        except Exception as err:  # noqa: BLE001 - a failed write must not disrupt stats
            # The envelope is already held in memory; a persistence failure just
            # means it will be rebuilt next time rather than loaded from disk.
            _LOGGER.warning(
                "Could not persist stats cache for %s: %s",
                self._source.site_id, err,
            )
