# Tasks

## 1. API client, models, and fixtures

- [x] 1.1 Refactor the private request helper in `api.py` to accept HTTP methods and optional JSON bodies, and add `ItemizedValidationError` for HTTP 422 with server-message extraction and a generic fallback; verify `tests/test_api.py` covers JSON and non-JSON 422 responses plus existing 401/403, connection, and other-status behavior.
- [x] 1.2 Add the frozen slotted `ItemizedItem` model and parser, implement `async_get_items(status="in_stock", due_after=None, due_before=None)` with inclusive date query parameters, and add a minimal `tests/fixtures/items.json`; verify client tests cover default and filtered query URLs, item fields, ignored timestamps, and malformed item payloads.
- [x] 1.3 Add the frozen slotted `ItemizedShoppingListItem` model and parser, implement `async_get_shopping_list()`, and add `tests/fixtures/shopping_list.json`; verify client tests cover optional reason/quantities/dates, boolean state fields, and malformed shopping-list payloads.
- [x] 1.4 Implement `async_set_shopping_list_checked`, `async_add_shopping_list_item` (trimmed name, conditional default identifiers), and `async_delete_shopping_list_item` (returns `still_on_list`); verify client tests assert PUT/POST/DELETE methods, exact JSON bodies and omitted keys, parsed item envelopes, and auth/connection/API failures.
- [x] 1.5 Register `/api/shopping-list` in `tests/helpers.py` and expose the new fixtures through `mock_api_payloads`; verify the helper still returns the existing integration, summary, category, and location fixtures and that every registered path is reachable in a client test.

## 2. Coordination, runtime data, and platform setup

- [x] 2.1 Add `ItemizedShoppingListCoordinator` polling `async_get_shopping_list` on the options-derived interval with `ConfigEntryAuthFailed` for auth errors and `UpdateFailed` for connection/API failures; verify `tests/test_coordinator.py` covers successful refresh, custom intervals, revoked authentication, and transient failure.
- [x] 2.2 Add capability constants for item listing and shopping-list read/check/add/remove, extend `PLATFORMS` with `calendar` and `todo`, add the optional shopping-list coordinator to `ItemizedRuntimeData`, and create/first-refresh it only when `shopping_list.read` is advertised; verify `tests/test_init.py` asserts full-capability setup requests `/api/integrations`, `/api/summary`, and `/api/shopping-list`, while a read-less server creates no coordinator and never requests the endpoint.

## 3. Shared entity identity and expiration calendar

- [x] 3.1 Move the shared `DeviceInfo` factory into `entity.py` and update `sensor.py` to use it; verify the existing sensor tests still pass and all registered entities report the same device, configuration URL, and software version.
- [x] 3.2 Implement `ItemizedExpirationCalendarEntity` registration gated on `items.list`, with the translated `expirations` name, entry-prefixed unique ID, shared device, and a cached-summary `event` property that selects the earliest due date and returns `None` when absent; add calendar entity translations and verify `tests/test_calendar.py` covers registration, gating, earliest-date selection, all-day start/end, and the empty case.
- [x] 3.3 Implement `async_get_events` to query `GET /api/items` with `status=in_stock` and inclusive start/end date bounds, convert dated items to all-day events with name, location, and due/status description, omit undated items, and map auth/connection/API failures to `HomeAssistantError`; verify tests cover query parameters, multiple events, empty results, event fields, and each failure class.

## 4. Two-way shopping-list todo

- [x] 4.1 Implement `ItemizedShoppingListTodoEntity` registration gated on `shopping_list.read`, with the translated `shopping_list` name, entry-prefixed unique ID, shared device, capability-derived features, and `todo_items` mapping for UID, summary, completed status, and concise reason/quantity descriptions; add todo entity translations and verify `tests/test_todo.py` covers registration, gating, each feature flag, and low-stock/manual/checked mappings.
- [x] 4.2 Implement `async_create_todo_item` with trimmed names, configured default category/location IDs, and actionable `HomeAssistantError` handling for 422 responses; verify tests cover existing-name success, new-name success with defaults, new-name rejection without defaults, and omitted identifier keys when options are unset.
- [x] 4.3 Implement `async_update_todo_item` completion mapping, same-status no-op, unknown-UID handling, and summary-edit rejection while ignoring description/due-only edits; verify tests cover check, uncheck, repeated status, rename rejection with no request, and description-only no-op.
- [x] 4.4 Implement `async_delete_todo_items` with per-UID deletion followed by concurrent shopping-list and summary coordinator refreshes, and map mutation auth/connection/API failures to `HomeAssistantError`; verify tests cover manual removal, low-stock persistence after refresh, multi-item deletion, both-coordinator refresh, and failed mutation leaving loaded entries intact.

## 5. Icons, options copy, and packaging

- [x] 5.1 Add `custom_components/itemized/icons.json` with distinct icons for the four sensors, `calendar.expirations`, and `todo.shopping_list`, and include `icons.json` in `pyproject.toml` package data; verify the JSON parses, every translation key resolves, and all six icon values are distinct.
- [x] 5.2 Update the default category/location option descriptions in `strings.json` and `translations/en.json` to remove "future", and verify both localization files remain structurally identical and every calendar/todo/entity key is present in both.

## 6. Integration verification

- [x] 6.1 Extend the integration lifecycle tests to cover calendar and todo registration with a full-capability server, absence when their capabilities are missing, and unload cleanup for all six entities; verify the entry unloads cleanly and every new entity becomes unavailable.
- [x] 6.2 Run `ruff check .`, `ruff format --check .`, and `.venv/bin/pytest`; verify all checks pass and no test reaches the network.
- [x] 6.3 Audit the change against the scope boundaries: confirm `calendar.py`, `todo.py`, `icons.json`, and the client/coordinator changes are present, while no Assist intent handlers, `services.yaml`, or product-resolution workflow were added.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived specs and task completion state.
