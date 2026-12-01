# Design

## Context

See `proposal.md` for motivation and the delta specs for behavior contracts. Change #1 established the integration layout (`api.py`, `models.py`, `coordinator.py`, `config_flow.py`, `sensor.py`, `__init__.py`), a typed `ItemizedRuntimeData`, one summary coordinator, and one shared `DeviceInfo`. This change extends those seams rather than introducing a second architecture.

The server advertises capabilities through `GET /api/integrations`; existing installs may advertise only the summary capabilities. The itemized API v1 shopping-list contract includes a validation failure mode (HTTP 422 with an `error` message) that must reach the user as actionable guidance. Home Assistant's `CalendarEntity` treats date-based events as all-day with an exclusive end, and its `TodoListEntity` exposes create/update/delete only through declared features.

## Goals / Non-Goals

**Goals:**

- Add the two new platforms without changing the existing sensor contract or config-entry schema.
- Reuse the shared HTTP session, error taxonomy, polling interval, and device identity.
- Keep calendar state reads cheap by deriving the next event from cached summary data.
- Make every shopping-list mutation capability-driven and follow it with fresh list and summary state.
- Keep all new behavior testable through mocked HTTP and direct entity interaction.

**Non-Goals:**

- No custom Assist actions, `services.yaml`, product/item resolution flow, or shopping-list "put away" operation; those belong to Change #3.
- No new config or options fields beyond making the existing default category/location options effective for add-by-name.
- No optimistic local state: the todo entity always reflects the last server refresh.
- No migration of existing entries or renaming of existing sensors.

## Decisions

### 1. Extend the existing request helper for methods and validation errors

Refactor the private request helper in `api.py` to accept an HTTP method and an optional JSON body while preserving the existing bearer header, timeout, auth, connection, and decoding behavior. Add `ItemizedValidationError(ItemizedApiError)` for HTTP 422. On a 422 response, attempt to decode the payload and carry its `error` string as the exception message; if decoding fails or the message is absent, use a stable generic message. Other non-2xx responses remain `ItemizedApiError` with the generic status text so a validation failure is never confused with an auth, connection, or transport failure.

Add read methods `async_get_items(status="in_stock", due_after=None, due_before=None)` and `async_get_shopping_list()`, plus mutations `async_set_shopping_list_checked(product_id, checked)`, `async_add_shopping_list_item(name, category_id=None, default_location_id=None)`, and `async_delete_shopping_list_item(product_id)`.

- Items are requested with `urllib.parse.urlencode`, including only supplied date bounds, so `due_after` and `due_before` remain inclusive `YYYY-MM-DD` values.
- Add-by-name always trims the name and omits `category_id` / `default_location_id` keys when their options are unset, matching the server contract for existing-name acceptance and 422 rejection of unknown new names.
- Check/uncheck and add parse the returned `item` envelope; delete validates and returns the response's `still_on_list` boolean. Check is naturally idempotent because it sends only the desired boolean.
- `ItemizedValidationError` remains a subclass of `ItemizedApiError`, so coordinators that only care about transport failures continue to work unchanged.

**Alternative considered:** Separate `_async_get` and mutation helpers would duplicate status handling and make 422 mapping inconsistent; one method-aware helper keeps the error contract centralized.

### 2. Parse only consumed fields into narrow immutable models

Add two frozen, slotted dataclasses:

- `ItemizedItem`: `id`, `product_id`, `product_name`, `location_name`, `status`, `due_on_date`.
- `ItemizedShoppingListItem`: `id`, `name`, `reason`, `needed_quantity`, `pending_quantity`, `pending_purchased_on_date`, `checked`, `on_shopping_list`, `low_stock`.

Required strings, integers, and booleans use the existing strict parsers. `location_name`, `due_on_date`, `reason`, and `pending_purchased_on_date` are optional; quantities use optional-integer parsing and are treated as absent/zero by presentation. Unknown fields such as timestamps are ignored. Malformed payloads become `ItemizedApiError` at the API boundary rather than entity-time exceptions.

**Alternative considered:** Reusing the summary `ItemizedProduct` model would lose item IDs, locations, and shopping-list state needed for calendar and todo presentation.

### 3. Use a second coordinator for the shopping list

Add `ItemizedShoppingListCoordinator(DataUpdateCoordinator[tuple[ItemizedShoppingListItem, ...]])` in `coordinator.py` with the same options-derived scan interval and idempotent refresh semantics as the summary coordinator. It maps `ItemizedAuthError` to `ConfigEntryAuthFailed` and connection/API/compatibility failures to `UpdateFailed`.

`__init__.py` creates and first-refreshes the shopping-list coordinator only when `shopping_list.read` is advertised, then stores it on `ItemizedRuntimeData` as `shopping_list_coordinator: ItemizedShoppingListCoordinator | None`. Entries without the capability keep `None` and never call the endpoint. `Platform.CALENDAR` and `Platform.TODO` join `Platform.SENSOR` in `PLATFORMS`; each platform setup independently gates on its own capability.

**Alternative considered:** Folding shopping-list reads into the summary coordinator would couple independent capabilities and make a missing shopping list break the summary sensors. A second coordinator isolates failure, gating, and refresh cadence.

### 4. Extract shared device metadata instead of cross-importing platforms

Move the `DeviceInfo` factory from `sensor.py` into a small `entity.py` helper used by sensor, calendar, and todo entities. This avoids calendar/todo importing the sensor platform solely for metadata and keeps one device identity for the entry.

### 5. Derive calendar state from cached summary data and query items on demand

`ItemizedExpirationCalendarEntity` is a `CoordinatorEntity[ItemizedCoordinator]` plus `CalendarEntity`, constructed with the entry, client, summary coordinator, and integration metadata. It uses `has_entity_name`, `translation_key = "expirations"`, and `f"{entry.entry_id}_expirations"` as its unique ID.

- The `event` property concatenates the cached due-soon and overdue product tuples, filters products with a `next_due_on_date`, selects the earliest date, parses it defensively, and returns an all-day `CalendarEvent` with `start = due date`, `end = due date + 1 day`, and `summary = product name`. Invalid cached dates return no event instead of raising during state rendering.
- `async_get_events` converts the incoming datetimes to dates, calls `async_get_items("in_stock", start.isoformat(), end.isoformat())`, and converts each item with a `due_on_date` into an all-day event. Location is set from `location_name`; description includes the due date, location, and humanized status.
- `ItemizedAuthError`, `ItemizedConnectionError`, and `ItemizedApiError` are translated to `HomeAssistantError` without including the token.

**Alternative considered:** Polling `/api/items` in the summary coordinator would add HTTP traffic on every state read and duplicate state already present in the summary. Using only the summary for `async_get_events` would lose dates outside the due-soon window.

### 6. Make the todo entity capability-driven and server-authoritative

`ItemizedShoppingListTodoEntity` is a `CoordinatorEntity[ItemizedShoppingListCoordinator]` plus `TodoListEntity`, constructed with the entry, client, shopping-list coordinator, summary coordinator, and integration metadata. It uses `has_entity_name`, `translation_key = "shopping_list"`, and `f"{entry.entry_id}_shopping_list"` as its unique ID.

- `supported_features` is built from the integration capabilities: `CREATE_TODO_ITEM` for `shopping_list.add`, `UPDATE_TODO_ITEM` for `shopping_list.check`, and `DELETE_TODO_ITEM` for `shopping_list.remove`.
- `todo_items` maps every coordinator entry to `TodoItem(uid=str(item.id), summary=item.name, status=COMPLETED if item.checked else NEEDS_ACTION, description=...)`. Descriptions join a reason label (`Low stock`, `Manual`, `Pending`, or a humanized fallback), `need {n}` when a needed quantity is positive, and `{n} ready to put away` when a pending quantity is positive, producing values such as `Low stock · need 2` and `Manual · 1 ready to put away`.
- Create trims the summary, adds configured default IDs, calls `POST /api/shopping-list`, and converts a validation error into a `HomeAssistantError` that includes the server message and directs the user to set Default Category and Default Location in Configure options.
- Update resolves the current server entry by UID. A different summary is rejected with a `HomeAssistantError` explaining that products must be renamed in itemized. If the requested completion status differs from the stored `checked` value, the entity sends the idempotent `PUT`; if it matches, no mutation is sent, so description-only or due-date-only edits are no-ops.
- Delete parses each UID to the product ID, calls `DELETE /api/shopping-list/{id}`, ignores the returned `still_on_list` for presentation, and relies on the refresh to keep low-stock entries visible.
- Every successful mutation refreshes the shopping-list coordinator and the summary coordinator concurrently, so todo entries and count sensors converge on the same server state. Auth, connection, and API failures become `HomeAssistantError` without clearing the last successful data.

**Alternative considered:** Rejecting every update that includes a changed summary would make normal check/uncheck calls brittle if Home Assistant resends fields; comparing against the stored entry isolates only real rename attempts.

### 7. Publish icons and translations as package data

Add `custom_components/itemized/icons.json` with distinct `mdi` icons:

| Entity | Icon |
| --- | --- |
| `sensor.due_soon` | `mdi:calendar-clock` |
| `sensor.overdue` | `mdi:calendar-alert` |
| `sensor.shopping_list` | `mdi:format-list-checks` |
| `sensor.in_stock_items` | `mdi:package-variant-closed` |
| `calendar.expirations` | `mdi:calendar-month-outline` |
| `todo.shopping_list` | `mdi:cart-outline` |

Add `entity.calendar.expirations.name` and `entity.todo.shopping_list.name` to both `strings.json` and `translations/en.json`, and update the options descriptions to say the defaults are used when adding items by name rather than "future" actions. Add `icons.json` to the `pyproject.toml` package-data list so HACS and wheel installs include it.

### 8. Test through public behavior and mocked HTTP

Extend `tests/helpers.py` with `items.json` and `shopping_list.json` fixtures and register `/api/shopping-list` in the standard mock set; update the Change #1 setup path assertion to include the new initial shopping-list refresh. Keep `/api/items` solely for on-demand calendar calls.

- `tests/test_api.py`: item query construction and parsing, shopping-list parsing, PUT/POST/DELETE payloads and envelopes, 422 validation mapping (JSON and non-JSON), auth/connection/API failures, and malformed payloads.
- `tests/test_calendar.py`: entity registration and gating, `event` selection and empty state, all-day conversion with exclusive end, inclusive date query parameters, event fields, empty results, and error mapping.
- `tests/test_todo.py`: entity registration and gating, capability-derived features, item mapping and descriptions, create existing/new-with-defaults/new-without-defaults (422), check/uncheck and same-status no-op, summary-only edit rejection, delete manual versus low-stock, both-coordinator refresh, and mutation error mapping.
- `tests/test_init.py`: runtime shopping-list coordinator presence/absence, added platforms, and unload cleanup for the new entities.

Direct entity construction is used for mutation edge cases; integration setup plus the entity component is used for registry, state, and refresh behavior. No test requires a live server.

## Risks / Trade-offs

- [The shopping-list payload's quantity fields may be null or omitted] → Parse quantities as optional and treat absent values as zero in descriptions; malformed types still fail at the API boundary.
- [A server advertises `shopping_list.read` but the endpoint is broken] → The first refresh raises `UpdateFailed`, so entry setup retries rather than loading an incomplete integration; this matches Home Assistant's standard setup semantics.
- [Home Assistant may resend unchanged fields during a completion update] → Update compares the summary to the stored entry and only sends a mutation when the completion status actually changes.
- [Rejecting summary edits could surprise users who try to rename in the todo UI] → Raise a specific error explaining that renaming must happen in itemized, and document the behavior in README or entity help.
- [Calendar range boundaries may differ between Home Assistant's request semantics and the server's inclusive bounds] → Use the documented inclusive `due_after` / `due_before` contract and test exact query construction.
- [Refreshing both coordinators after each mutation doubles requests] → Accept the cost for consistency; both endpoints are already polled on the same interval and the todo list is small.
- [Capability changes require a reload] → Existing options updates already reload the entry; document that a server capability change is picked up on restart or reload.
- [422 bodies may not be JSON] → Fall back to a generic validation message while preserving the typed exception.

## Migration Plan

No config-entry migration or new fields are required. After upgrading, reload the integration (or restart Home Assistant) to register the calendar and todo entities. Entries whose server lacks `items.list` or `shopping_list.read` simply gain no corresponding entity. Rolling back requires reverting the integration files and reloading; no itemized server data is modified by merely loading the entities, and the new mutations only act when the user invokes them.
