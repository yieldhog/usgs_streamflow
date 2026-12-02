#!/usr/bin/env python3
"""Live canary: confirm both USGS backends still answer the way our client expects.

The integration polls two USGS APIs: legacy WaterServices (being retired) and the
modern Water Data OGC API (still pre-1.0). Either can change or disappear without
notice. This runs the integration's *real* clients — request building and
parsing — against a long-running, year-round gauge, so a breaking change turns
the scheduled workflow red before users notice.

Outcomes:
  * BREAK (exit 1): the API answered but the client got nothing usable — a
    parse/format error, an empty result, or a non-transient HTTP status such as
    404/410 (an endpoint retired).
  * SKIP (exit 0): transport errors, HTTP 5xx and 429 after one retry, so a USGS
    outage or the shared DEMO_KEY's rate limit can't raise a false alarm.

The modern backend uses ``USGS_API_KEY`` (an api.data.gov key) when set, else
the shared ``DEMO_KEY``.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, timedelta
from pathlib import Path
from typing import Any

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from custom_components.usgs_streamflow import client as usgs  # noqa: E402
from custom_components.usgs_streamflow.const import (  # noqa: E402
    PARAM_DISCHARGE,
    PARAM_GAUGE_HEIGHT,
    STAT_DAILY_MEAN,
)

# Potomac River near Washington DC (Little Falls): a flagship gauge with a
# continuous record since 1930, reporting discharge and gage height year-round.
SITE = "01646500"


class Break(Exception):
    """The API answered, but not in a shape the client can use."""


class Skip(Exception):
    """Transient: USGS unreachable, erroring or rate-limiting."""


async def _call(label: str, fn: Callable[[], Awaitable[Any]]) -> Any:
    for attempt in range(2):
        try:
            return await fn()
        except usgs.UsgsHttpStatusError as err:
            if err.status != 429 and err.status < 500:
                raise Break(f"{label}: HTTP {err.status}") from err
            last: Exception = err
        except usgs.UsgsResponseFormatError as err:
            raise Break(f"{label}: unexpected response shape ({err})") from err
        except usgs.UsgsCommunicationError as err:
            last = err
        if attempt == 0:
            await asyncio.sleep(10)
    raise Skip(f"{label}: {last!r}")


async def _check(name: str, api: Any) -> None:
    hits = await _call(f"{name} search", lambda: api.search_sites(SITE))
    if not any(hit.site_id == SITE for hit in hits):
        raise Break(f"{name} search: {SITE} not found in {hits!r}")

    latest = await _call(
        f"{name} latest",
        lambda: api.get_latest_values(SITE, [PARAM_DISCHARGE, PARAM_GAUGE_HEIGHT]),
    )
    reading = latest.readings.get(PARAM_DISCHARGE)
    if not latest.station_reporting or reading is None or reading.value is None:
        raise Break(f"{name} latest: no discharge reading in {latest!r}")
    if reading.reading_time is None:
        raise Break(f"{name} latest: discharge reading has no timestamp")

    end = date.today()
    start = end - timedelta(days=14)
    daily = await _call(
        f"{name} daily",
        lambda: api.get_daily_means(
            SITE, PARAM_DISCHARGE, STAT_DAILY_MEAN, start.isoformat(), end.isoformat()
        ),
    )
    if not daily:
        raise Break(f"{name} daily: no daily means for {start}..{end}")

    print(
        f"OK: {name} — {reading.value} cfs at "
        f"{reading.reading_time.astimezone(UTC):%Y-%m-%d %H:%M}Z, "
        f"{len(daily)} daily means"
    )


async def main() -> int:
    api_key = os.environ.get("USGS_API_KEY") or None
    async with aiohttp.ClientSession() as session:
        # The clients fetch Home Assistant's shared session; hand them ours.
        usgs.async_get_clientsession = lambda _hass: session  # type: ignore[assignment]
        backends = {
            "legacy": usgs.LegacyClient(None, api_key=api_key),  # type: ignore[arg-type]
            "modern": usgs.ModernClient(None, api_key=api_key),  # type: ignore[arg-type]
        }
        broken = False
        for name, api in backends.items():
            try:
                await _check(name, api)
            except Break as err:
                print(f"BREAK: {err}")
                broken = True
            except Skip as err:
                print(f"SKIP: {err} (transient; not a client break)")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
