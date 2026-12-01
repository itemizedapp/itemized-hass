# Design

## Context

See `proposal.md` for motivation and the delta specs for behavior contracts. The repository currently contains only OpenSpec metadata, so there is no existing integration architecture to preserve. The target is Home Assistant 2026.1.0 or newer on Python 3.13+, using itemized API v1 and its bearer-token authentication.

The backend contract fixes the four read endpoints and summary/envelope fields described in the proposal. Planning assumes category and location reads return lists of objects with numeric `id` and string `name` fields, and that summary product entries expose the lightweight fields needed by the sensors. Use MIT as the initial repository license. These assumptions affect fixtures and parsers, not the public scope.

## Goals / Non-Goals

**Goals:**

- Keep HTTP, config-entry lifecycle, polling, and entity presentation separated so later platforms can reuse the same client and runtime data.
- Follow current Home Assistant runtime-data, entity naming, shared-session, and localization conventions.
- Fail predictably for authentication, connectivity, compatibility, and malformed-response cases.
- Make all network-facing behavior testable without a live itemized server.

**Non-Goals:**

- Do not add write operations or platforms beyond `sensor`, even where the backend advertises their capabilities.
- Do not support itemized API versions other than `1` or maintain compatibility with earlier Home Assistant/Python versions.
- Do not introduce a standalone runtime package or a separately managed HTTP session.

## Decisions

### 1. Use a small, typed integration module layout

Create `custom_components/itemized/` with:

- `__init__.py` for setup, unload, options-update reload, `ItemizedRuntimeData`, and `type ItemizedConfigEntry = ConfigEntry[ItemizedRuntimeData]`.
- `api.py` for URL normalization, HTTP transport, endpoint methods, and typed exceptions.
- `models.py` for immutable integration, summary, product, category, and location data structures.
- `config_flow.py` for user, options, and reauthentication flows.
- `coordinator.py` for summary polling and cached integration metadata.
- `sensor.py` for coordinator-backed entity descriptions and entities.
- `const.py`, `manifest.json`, `strings.json`, and `translations/en.json` for shared constants, discovery metadata, and localization.

`ItemizedRuntimeData` holds the client and coordinator; the coordinator owns the validated integrations metadata. Setup stores runtime data only after metadata validation and the first successful refresh, forwards only the sensor platform, and clears the runtime reference after successful unload. An update listener reloads the entry when options change.

**Alternative considered:** A single module or `hass.data[DOMAIN]` registry would reduce file count but would mix boundaries and conflict with current typed config-entry practices, so it is rejected.

### 2. Inject Home Assistant's shared HTTP session into the client

Construct the client with a normalized base URL, token, and the result of `async_get_clientsession(hass, verify_ssl=verify_ssl)`. Config, options, reauthentication, and setup all use this helper; no method creates a `ClientSession`. A private request helper centralizes bearer headers, JSON decoding, status handling, and a bounded request timeout.

Normalize by trimming whitespace and trailing slashes, then require an HTTP(S) scheme and network host. Preserve any path prefix in the server URL. Reject invalid input before making a request.

Map errors as follows:

- HTTP 401/403 → `ItemizedAuthError`.
- `aiohttp` client errors and timeouts → `ItemizedConnectionError`.
- Unsupported integration version, missing required capabilities, or invalid integration metadata → `ItemizedCompatibilityError`.
- Other non-2xx responses, invalid JSON, and malformed summary/category/location payloads → `ItemizedApiError`.

`async_get_integrations()` requires `api_version == "1"` and the `summary.read` and `summary.next_item_id` capabilities. Those are the capabilities consumed by Change #1; `items.list` and shopping-list mutation capabilities are deliberately not prerequisites yet. The client exposes only `async_get_integrations()`, `async_get_summary()`, `async_get_categories()`, and `async_get_locations()` now, while keeping endpoint parsing independent so later methods can be added without changing transport.

**Alternative considered:** Requiring every advertised capability would make the core integration unavailable on servers that can satisfy summary reads, while per-call sessions would waste resources; both are rejected.

### 3. Parse responses into narrow immutable models

Use frozen, slotted dataclasses for integration metadata, summary data, lightweight products, and named category/location resources. `ItemizedData` contains the four integer counts and tuples for due-soon, overdue, and shopping-list products. Validate required container types and counts at the API boundary so malformed data becomes `ItemizedApiError` rather than an entity-time exception.

Project every summary product to `id`, `name`, `next_due_on_date`, and `next_item_id`, using nullable values where the API legitimately omits optional product data. Sensors expose dictionaries made from this projection rather than raw response objects. Category/location models retain their numeric IDs for options storage.

**Alternative considered:** Passing raw dictionaries throughout would be shorter initially but would spread schema checks across the coordinator and entities and make later API additions less safe.

### 4. Keep all credential and options behavior in the flows

The user flow uses a password selector for `api_token`, a boolean selector for `verify_ssl`, validates through `async_get_integrations()`, sets the unique ID to the normalized URL, and aborts duplicates. Form errors are `invalid_url`, `invalid_auth`, `cannot_connect`, `incompatible_version`, and `api_error`; unexpected validation failures use `unknown` without logging the token.

The options flow reads the existing runtime client to fetch categories and locations concurrently. It presents `scan_interval` as a number in the 30–3600 range with default 300, plus optional select dropdowns. Select values are strings as required by Home Assistant selectors, but submissions are mapped back to numeric `default_category_id` and `default_location_id` values before storage. Existing selections remain the defaults. Metadata authentication/connection/API failures redisplay the form with the corresponding error and do not overwrite saved options.

Reauthentication retains the entry's URL and SSL setting, requests only a replacement token, validates it with the integrations read, and uses Home Assistant's update-reload-and-abort helper. It never changes the unique ID or recreates entities.

**Alternative considered:** Hard-coded category/location lists or saving selector strings would simplify the form but would become stale or change the backend ID types, so both are rejected.

### 5. Make the coordinator the sole polling owner

`ItemizedCoordinator` extends `DataUpdateCoordinator[ItemizedData]`, receives the client and validated integrations metadata, and derives `update_interval` from `entry.options` with a 300-second fallback. Its update method calls only `async_get_summary()`:

- `ItemizedAuthError` → `ConfigEntryAuthFailed`, allowing Home Assistant to start reauthentication.
- `ItemizedConnectionError` or `ItemizedApiError` → `UpdateFailed` with a non-sensitive message.

During setup, integrations authentication failures also become `ConfigEntryAuthFailed`; transient metadata failures become `ConfigEntryNotReady`; compatibility failures remain a permanent setup error. Categories and locations are fetched only for the options form, not on every poll.

**Alternative considered:** Entity-driven polling or refreshing all endpoints together would duplicate requests and make options-only metadata part of the availability path, so it is rejected.

### 6. Drive all sensors from shared entity descriptions

Define four `SensorEntityDescription`-based descriptions with keys and translation keys `due_soon`, `overdue`, `shopping_list`, and `in_stock_items`, each using `SensorStateClass.MEASUREMENT`. Description callbacks select the native count and, for the first three, the corresponding `products` attribute. The in-stock description has no product-attribute callback.

Each entity is a `CoordinatorEntity` and `SensorEntity`, sets `has_entity_name = True`, and uses `f"{entry.entry_id}_{description.key}"` as its unique ID. A shared device-info factory returns one `DeviceInfo` keyed by the entry ID, named for itemized, with `configuration_url` set to the normalized base URL and `sw_version` set to cached `app_version`.

**Alternative considered:** Separate hand-written entity classes would duplicate identity and device behavior; raw product dictionaries would leak unstable response details into Home Assistant attributes.

### 7. Package and validate as a HACS integration with no runtime dependencies

Set `manifest.json` to domain `itemized`, name `Itemized`, config flow enabled, `local_polling`, `service`, version `0.1.0`, and an empty requirements list. Set `hacs.json` to name `Itemized`, `render_readme: true`, and minimum Home Assistant `2026.1.0`. Document HACS/Marketplace installation, manual custom-repository installation, restart/setup, token creation, SSL behavior, and a `my.home-assistant.io` placeholder link in `README.md`.

Provide matching English config, options, reauth, abort/error, and entity-name entries in both `strings.json` and `translations/en.json`. Add MIT `LICENSE` and a Python 3.13+ `pyproject.toml` with Ruff and pytest configuration; runtime dependencies remain empty.

Use `pytest`, `pytest-asyncio`, and `pytest-homeassistant-custom-component` for development tests. GitHub Actions runs `ruff check`, `ruff format --check`, and `pytest` on pushes and pull requests. A separate validation workflow runs `home-assistant/actions/hassfest@master` and `hacs/action@main` with category `integration`.

**Alternative considered:** A lightweight hand-built Home Assistant harness would reduce development dependencies but would not exercise real flow, entity-registry, reauth, and unload behavior faithfully enough for this foundation.

### 8. Test through public behavior and mocked transport

Use Home Assistant's mocked client session/transport fixtures rather than live network access. Cover URL normalization and rejection, request authorization, every typed exception, version/capability checks, and summary parsing in client tests. Exercise user flow success and all specified errors, normalized duplicate abort, options defaults/range/metadata/save/reload, and reauth success/failure in flow tests.

Coordinator tests cover successful data, `ConfigEntryAuthFailed`, and `UpdateFailed`. Integration/sensor tests cover all four states, product projections, translated registry identity, shared device metadata, options interval use, and runtime cleanup after unload. Keep backend fixtures minimal and explicit so later changes can extend them without rewriting Change #1 tests.

## Risks / Trade-offs

- [Category/location response shape is assumed rather than fully specified] → Isolate parsing in two client methods, use explicit `id`/`name` fixtures, and surface malformed payloads as API errors instead of breaking options silently.
- [Requiring `summary.next_item_id` can reject an otherwise readable summary] → Treat it as required because Change #1 exposes that field; revisit only through a spec change if backend compatibility requirements evolve.
- [Disabling SSL verification can expose bearer tokens] → Default to verification, require an explicit user choice, and never log credentials or authorization headers.
- [Options metadata may be temporarily unavailable] → Redisplay the options form with a typed error and preserve existing options; summary polling remains independent.
- [Home Assistant test APIs can change across releases] → Target the declared 2026.1 minimum, select a compatible `pytest-homeassistant-custom-component` release in development dependencies, and run the full matrix on every pull request.
- [Strict response models may reject new backend fields] → Ignore unknown fields while validating only the fields consumed by this change, preserving forward compatibility without exposing raw payloads.

## Migration Plan

This is the initial release, so no existing entries or entities require migration. Install through HACS, restart Home Assistant, and add the integration with an itemized base URL and personal token. Rolling back before later changes only requires removing the config entry and custom integration; no backend data is modified by this change.
