# Proposal

## Why

Setting up `itemized-hass` alongside the `itemized-ha-app` Home Assistant App currently requires guessing the App's internal Docker hostname (`http://<slug-with-dashes>:8080`), avoiding Ingress/panel URL traps, manually minting and copying an `itm_...` Personal API Token, and living with a dead **Visit** device URL and 5-minute polling lag. Adding local App auto-detection, browser-mediated pairing, real-time SSE updates, `reconfigure`, redacted diagnostics, `itemized.snooze_item`, and zero-YAML blueprints turns the App + integration pair into a seamless, HACS-Default-ready experience.

## What Changes

- Auto-detect an installed `itemized-ha-app` Supervisor App during config flow setup (`is_hassio` + `get_supervisor_client`), offering a one-click **Local Itemized App** option alongside external server setup, surfacing a clear error when the App is installed but stopped, and rejecting accidental `/api/hassio_ingress/` or `/app/` URLs.
- Add a browser-mediated pairing / device-code step in config flow (calling `POST /api/auth/pairing` and polling `POST /api/auth/pairing/poll` via `async_show_progress`) with a direct link to `/app/<slug>/pair/<code>` (or `<base_url>/pair/<code>`), falling back automatically to manual `itm_...` token entry on older servers or user choice.
- Store optional `addon_slug` on config entries linked to the local App, set device `configuration_url` to `homeassistant://app/<addon_slug>`, and use App-aware approval/settings links during reauthentication.
- Add `async_step_reconfigure` to migrate server URL/SSL settings (or switch to/from the local App) without deleting the entry, plus redacted `diagnostics.py` for troubleshooting.
- Add `itemized.snooze_item` action backed by `PATCH /api/items/{id}` to advance due dates by a configured number of days (for a single item or all overdue units of a product).
- Subscribe to `GET /api/events` in the background when the server advertises `events.stream: true`, triggering debounced coordinator refreshes on `inventory.changed` and `shopping_list.changed` while retaining scheduled polling as fallback.
- Ship integration-native Home Assistant blueprints (`blueprints/automation/itemized/expiration_actions.yaml` and `shopping_reminder.yaml`) backed by `itemized-hass` sensors and actions with zero `rest_command` YAML or `secrets.yaml`, and prepare repository metadata for HACS Default submission.

## Capabilities

### New Capabilities

- `automation-blueprints`: Integration-native Home Assistant automation blueprints for actionable expiration notifications and store-zone shopping reminders without `rest_command` packages or manual secrets.

### Modified Capabilities

- `server-connection`: Add local HA App auto-detection, browser pairing config flow with manual fallback, Ingress/panel URL rejection guardrail, `reconfigure` flow, redacted diagnostics, item due-date patch API (`PATCH /api/items/{id}`), SSE event stream subscription (`GET /api/events`), and App-aware reauthentication.
- `summary-monitoring`: Update device `configuration_url` to use `homeassistant://app/<addon_slug>` when paired with the local App and trigger immediate summary refreshes from `GET /api/events` while keeping polling as fallback.
- `shopping-list-sync`: Trigger immediate shopping-list refreshes from `shopping_list.changed` (and `inventory.changed`) events on `GET /api/events` while keeping polling as fallback.
- `inventory-actions`: Add `itemized.snooze_item` to the registered domain actions, error handling, and post-mutation refresh behavior.

## Impact

- Integration code (`custom_components/itemized/`): `config_flow.py`, `api.py`, `models.py`, `entity.py`, `services.py`, `services.yaml`, `strings.json`, `translations/en.json`, `__init__.py`, plus new `hassio.py`, `events.py`, and `diagnostics.py`.
- Blueprints and HACS metadata: `blueprints/automation/itemized/*.yaml`, `README.md`, `hacs.json`, `manifest.json` (ensure `iot_class` reflects local push/polling accurately or remains compatible with HACS/hassfest).
- Backward compatibility: All new `itemized` server capabilities (`pairing_enabled`, `events.stream`) degrade gracefully when connecting to older `itemized` servers.
