# Proposal

## Why

Change #1 made itemized's pantry summary visible in Home Assistant, but users still cannot see upcoming expirations on a calendar or manage the shopping list without leaving Home Assistant. This change turns the established connection into two interactive surfaces: an expiration calendar and a two-way shopping-list todo entity.

## What Changes

- Extend the itemized API client with expiration-item reads (`GET /api/items` with status and inclusive date bounds), shopping-list reads (`GET /api/shopping-list`), and the shopping-list mutations already advertised by the server: check/uncheck (`PUT`), add by name (`POST`), and remove (`DELETE`).
- Add immutable models for expiration items and shopping-list items, plus a typed validation error for HTTP 422 responses that carries the server's actionable message.
- Add a shopping-list coordinator that polls `GET /api/shopping-list` on the configured scan interval and is only created when the server advertises `shopping_list.read`, storing it on the config-entry runtime data.
- Add one expiration calendar entity per config entry, gated on `items.list`, whose `event` property derives the soonest due-soon/overdue date from cached summary data and whose `async_get_events` queries the date-bounded items endpoint.
- Add one two-way shopping-list `todo` entity per config entry, gated on `shopping_list.read`, with create, update, and delete features enabled per advertised capability; entity mutations refresh both shopping-list and summary coordinators so count sensors stay consistent.
- Add `icons.json` with distinct icons for all sensors, the calendar, and the todo list, plus calendar/todo entity translations and updated options help text that no longer calls add-by-name behavior "future".
- Keep custom Assist actions, `services.yaml`, and any product/item resolution workflows out of this change; those belong to Change #3 (`assist-actions`).

## Capabilities

### New Capabilities

- `expiration-calendar`: Exposes upcoming itemized expirations as a Home Assistant calendar entity with all-day due-date events and a summary-derived next event.
- `shopping-list-sync`: Exposes the itemized shopping list as a two-way Home Assistant todo entity, including capability-gated creation, completion, and removal backed by the shopping-list API.

### Modified Capabilities

- `server-connection`: API access expands beyond read-only summary/category/location data to include item listing, shopping-list reads, and capability-gated shopping-list mutations with validation-error reporting.

## Impact

- Extends `custom_components/itemized/api.py`, `models.py`, `coordinator.py`, and `__init__.py`; adds `calendar.py`, `todo.py`, and `icons.json`.
- Updates `strings.json` and `translations/en.json` with calendar/todo entities and revised options descriptions.
- Consumes itemized API v1 endpoints `GET /api/items`, `GET /api/shopping-list`, `PUT /api/shopping-list/{id}`, `POST /api/shopping-list`, and `DELETE /api/shopping-list/{id}`; no backend changes are required.
- Adds test modules `tests/test_calendar.py` and `tests/test_todo.py`, plus API, fixture, and helper extensions; no new runtime Python dependencies.
- Requires no config-entry migration: existing entries gain the new entities on reload when their server advertises the relevant capabilities.
