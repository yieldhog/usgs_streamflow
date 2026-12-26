# Tests

The project has **two** suites, both run in CI via
`.github/workflows/tests.yml`:

- **`tests/`** — dependency-free logic tests (this directory), run with the
  standard-library `unittest` runner:

  ```bash
  python -m unittest discover -s tests -t . -v
  ```

  No `homeassistant` install is required. `tests/_ha.py` registers small
  stand-ins for the slice of Home Assistant (plus `aiohttp` and `voluptuous`)
  that the integration imports, so the tests exercise pure logic quickly and
  without pinning a Home Assistant version.

- **`tests_ha/`** — Home Assistant harness tests (config/reauth/options flows,
  setup/unload lifecycle, diagnostics), run against a real HA via
  [`pytest-homeassistant-custom-component`](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component):

  ```bash
  pip install -r requirements_test.txt && pytest
  ```

Combined coverage across both suites is enforced at **≥95%** in CI.

## What's covered

| File | Focus |
|------|-------|
| `test_legacy_client.py` | WaterServices IV parsing (values, sentinel, empty series) and RDB site parsing |
| `test_modern_client.py` | OGC API request building, response parsing, multi-series dedupe, CQL2 search bodies, 429 backoff, pagination, auth/DEMO_KEY |
| `test_coordinator.py` | Backend-independent offline detection and per-reading attribute mapping |
| `test_backend_and_options.py` | Backend factory (with safe default) and the options flow (data source always shown, merge-on-save) |
| `test_api_key_plumbing.py` | API key reaches the client (ignored by legacy); config-flow prefill |
| `test_sensor_coverage.py` | Every supported parameter has exactly one well-formed sensor description; the setup fallback (`_params_to_create`) and the `provisional` attribute |
| `test_history_seed.py` | Rate/trend warm-start seeding, incl. skipping disabled parameters |
| `test_diagnostics.py` | Redaction + the fields the diagnostics dump surfaces |
| `test_client_edges.py` | Client parse helpers and HTTP failure paths, both backends |
| `test_reauth.py` | 401/403 on the authenticated backend triggers reauth |
| `test_seasonal.py` | USGS's seasonal qualifier drives offline status |
| `test_stats_client.py` | Daily-history fetch and parsing, both backends |
| `test_stats_coordinator.py` | Envelope build/refresh gating, caching, and computation |
| `test_streamflow_stats.py` | Envelope build, percentile, and condition logic |
| `test_fix_legacy_multi_sensor.py` | Legacy: picking the current sensor when USGS returns several |
| `test_fix_stale_parameter.py` | A parameter's own old reading isn't shown as current |
| `test_fix_stale_rate.py` | Rate/trend go unknown when readings stop |
| `test_fix_stats_offline.py` | No statistics for an offline station or failed poll |
| `test_fix_percentile_ties.py` | Tied values rank at the middle of their range |
| `test_fix_retry_after_cap.py` | A long `Retry-After` fails the request instead of stalling |
| `test_fix_backend_selector.py` | The data source option and repair notice don't need Advanced Mode |
| `test_fix_search_live_sites.py` | Search only offers sites with continuous data |

(`tests/` is the logic half; the Home Assistant flow/lifecycle tests live in
`tests_ha/`.)
