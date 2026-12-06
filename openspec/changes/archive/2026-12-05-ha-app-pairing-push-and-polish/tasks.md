# Tasks

## 1. API Client Extensions and Supervisor App Discovery

- [x] 1.1 Extend `custom_components/itemized/api.py`, `models.py`, and `const.py` with `async_start_pairing`, `async_poll_pairing`, `async_patch_item_due_date`, `CONF_ADDON_SLUG`, and `CAPABILITY_EVENTS_STREAM`; verify with unit tests in `tests/test_api.py`.
- [x] 1.2 Create `custom_components/itemized/hassio.py` to detect an installed Itemized Supervisor App via `is_hassio` and `get_supervisor_client` and resolve its internal `http://<hostname>:<ingress_port>` URL, `state`, and `slug`, gracefully returning `None` outside HA OS / Supervised; verify with unit tests covering running App, stopped App, absent App, and non-Supervised environments.

## 2. Config Flow, Reconfigure, Reauth, and Diagnostics

- [x] 2.1 Update `custom_components/itemized/config_flow.py`, `strings.json`, and `translations/en.json` to offer **Connect to local Itemized App** when detected, enforce the `/api/hassio_ingress/` and `/app/` URL guardrail (`ingress_url_not_supported`), implement the `async_show_progress` browser pairing flow with automatic manual-token fallback, and support `async_step_reconfigure` and pairing/App-aware `reauth`; verify with tests in `tests/test_config_flow.py` and `tests/test_reauth_flow.py`.
- [x] 2.2 Update `custom_components/itemized/entity.py` so `itemized_device_info` sets `configuration_url` to `homeassistant://app/<addon_slug>` when `CONF_ADDON_SLUG` is set, and add redacted `custom_components/itemized/diagnostics.py`; verify with tests in `tests/test_init.py` and diagnostics tests asserting `api_token` redaction.

## 3. Real-Time Event Stream and `snooze_item` Action

- [x] 3.1 Implement `custom_components/itemized/events.py` and wire it into `custom_components/itemized/__init__.py` when `capabilities["events.stream"]` is true so `inventory.changed` and `shopping_list.changed` trigger debounced coordinator refreshes with exponential backoff reconnect, `ConfigEntryAuthFailed` / reauth on 401/403, and clean cancellation on unload; verify with async stream and lifecycle tests.
- [x] 3.2 Add `itemized.snooze_item` to `custom_components/itemized/services.py`, `services.yaml`, `strings.json`, `translations/en.json`, and `icons.json` (supporting single-item and `all_overdue` product snoozing plus concurrent coordinator refresh); verify with service unit tests in `tests/test_services.py`.

## 4. Integration-Native Blueprints, Docs, and HACS Default Readiness

- [x] 4.1 Create `blueprints/automation/itemized/expiration_actions.yaml` and `blueprints/automation/itemized/shopping_reminder.yaml` backed by `itemized-hass` sensors and actions (`itemized.consume_item`, `itemized.snooze_item`) with configurable panel/URL prefix and zero `rest_command` YAML or secrets; verify YAML structure and referenced entity/action fields via tests.
- [x] 4.2 Update `README.md` (documenting one-click local App pairing, `reconfigure`, `itemized.snooze_item`, real-time SSE updates, and integration-native blueprints) and verify HACS Default submission requirements (`hacs.json`, `manifest.json`, `brand/icon.png`, `brand/icon@2x.png`).

## 5. Verification

- [x] 5.1 Run `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, and `.venv/bin/pytest` (plus `hassfest` / HACS validation checks if available) and confirm all checks pass.
