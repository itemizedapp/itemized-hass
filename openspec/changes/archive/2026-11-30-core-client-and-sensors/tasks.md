# Tasks

## 1. Repository and package scaffold

- [x] 1.1 Create `custom_components/itemized/manifest.json`, root `hacs.json`, MIT `LICENSE`, and `README.md` with the required integration metadata, HACS/Marketplace and manual installation steps, token/SSL setup guidance, and `my.home-assistant.io` placeholder; verify both JSON files parse and contain every specified field.
- [x] 1.2 Add Python 3.13+ `pyproject.toml` with empty runtime dependencies, Ruff configuration, pytest async configuration, and development dependencies for `ruff`, `pytest`, `pytest-asyncio`, and a Home Assistant 2026.1-compatible `pytest-homeassistant-custom-component`; verify the development environment installs and `ruff --version` and `pytest --version` succeed.
- [x] 1.3 Add `.github/workflows/ci.yml` for `ruff check`, `ruff format --check`, and `pytest`, plus `.github/workflows/validate.yml` for `home-assistant/actions/hassfest@master` and `hacs/action@main` with category `integration`; verify the workflow YAML parses and triggers on pushes and pull requests.

## 2. Typed API client and response models

- [x] 2.1 Add reusable API fixtures and implement base-URL normalization, typed exceptions, immutable models, and the shared-session request helper in `api.py`/`models.py`; verify `tests/test_api.py` covers valid/invalid URLs, bearer authorization, 401/403, network/timeout, other HTTP, and invalid JSON failures without creating a raw session.
- [x] 2.2 Implement `async_get_integrations()` with API v1, `summary.read`, and `summary.next_item_id` validation and application-version parsing; verify client tests cover success, unsupported versions, each missing required capability, and malformed integration metadata.
- [x] 2.3 Implement `async_get_summary()`, `async_get_categories()`, and `async_get_locations()` with narrow immutable parsing and lightweight product projection; verify client tests cover endpoint paths, all counts, product fields, category/location IDs and names, unknown-field tolerance, and malformed payloads.

## 3. User config flow

- [x] 3.1 Implement the user config flow with normalized URL identity, masked token input, SSL verification defaulting to true, integrations validation, duplicate abort, and all specified form errors, together with matching user-flow strings in `strings.json` and `translations/en.json`; verify `tests/test_config_flow.py` covers happy path, invalid URL/auth, connection failure, incompatible version/capability, general API failure, and normalized duplicate setup.

## 4. Summary coordinator

- [x] 4.1 Implement `ItemizedCoordinator(DataUpdateCoordinator[ItemizedData])` with cached integrations metadata, options-driven polling interval, summary-only refreshes, `ConfigEntryAuthFailed`, and `UpdateFailed` mapping; verify `tests/test_coordinator.py` covers initial/scheduled data updates, default and custom intervals, revoked authentication, connection/API failures, and confirmation that category/location endpoints are not polled.

## 5. Runtime lifecycle and sensor platform

- [x] 5.1 Implement the four description-driven coordinator sensors with measurement state class, translated names, entry-prefixed unique IDs, count states, lightweight `products` attributes, and one shared itemized server `DeviceInfo`; add entity translations and verify `tests/test_sensor.py` covers every state, all product projections, absent in-stock attributes, registry identity, configuration URL, and software version.
- [x] 5.2 Implement typed `ItemizedConfigEntry`/`ItemizedRuntimeData`, shared-session setup, metadata error mapping, first refresh, sensor-only platform forwarding, options-update reload, and clean unload; verify integration tests cover successful setup, transient/permanent setup failures, client/coordinator runtime access, reload after an options update, and runtime/entity cleanup after unload.

## 6. Options and reauthentication flows

- [x] 6.1 Implement the options flow with a 30–3600 second interval defaulting to 300, concurrently loaded optional category/location dropdowns, numeric default-ID storage, preserved selections, metadata error handling, and matching localization; verify `tests/test_options_flow.py` covers defaults, bounds, populated selections, clearing/saving IDs, metadata failures without option loss, and entry reload with the new interval.
- [x] 6.2 Implement token-only reauthentication using the existing URL and SSL setting, validation, update/reload/abort behavior, and matching localization; verify `tests/test_reauth_flow.py` covers coordinator-triggered reauth, valid replacement, invalid auth, connection/incompatibility errors, unchanged unique ID/entities, and no token disclosure in logged errors.

## 7. Repository-wide verification

- [x] 7.1 Run `ruff check .`, `ruff format --check .`, and the complete `pytest` suite; verify all checks pass and the tests contain no live network dependency.
- [x] 7.2 Run the hassfest and HACS validation checks through the validation workflow or equivalent local runners and inspect the final package against the manifest, HACS, localization, and Change #1 scope requirements; verify both validators pass and no calendar, todo, mutation, or custom-action implementation is present.
