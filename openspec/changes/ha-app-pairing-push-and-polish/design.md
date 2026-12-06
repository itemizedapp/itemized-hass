# Design

## Context

See [proposal.md](./proposal.md) for motivation. Currently:
- `custom_components/itemized/config_flow.py` collects raw `url`, `api_token`, and `verify_ssl` on every install, has no `reconfigure` step, and has no Supervisor App awareness.
- `custom_components/itemized/entity.py` sets `configuration_url=entry.data[CONF_URL]`, which resolves to an unreachable Docker-internal hostname when `url` is `http://<slug-with-dashes>:8080`.
- `custom_components/itemized/coordinator.py` updates strictly on a 300-second polling loop.
- `custom_components/itemized/api.py` has zero Home Assistant dependencies (only `aiohttp` and stdlib), making future PyPI extraction straightforward, and already exposes typed error classes (`ItemizedAuthError`, `ItemizedConnectionError`, `ItemizedValidationError`, `ItemizedNotFoundError`).

## Goals / Non-Goals

**Goals:**
- Reduce local HA App integration setup to: select local App -> click Approve in Itemized -> done.
- Maintain full compatibility with standalone Docker `itemized` servers and older `itemized` versions that lack pairing or `GET /api/events`.
- Keep all credentials redacted in logs and diagnostics and preserve unique entry IDs across `reconfigure` and `reauth`.

**Non-Goals:**
- Bundling `custom_components/itemized` inside `itemized-ha-app` (distribution stays via HACS Default).
- Removing scheduled polling when SSE is active (polling stays as a low-frequency safety net).
- Splitting `api.py` into a separate PyPI package in this change (can be done cleanly later if submitting to HA Core).

## Decisions

### 1. Supervisor App discovery (`custom_components/itemized/hassio.py`)
- **Choice**: Use `homeassistant.helpers.hassio.is_hassio(hass)` and `homeassistant.components.hassio.get_supervisor_client(hass)` (wrapped defensively so environments without `hassio` loaded fall back cleanly to `None`).
- **Detection**: Call `await client.addons.list()`, identify candidate add-ons whose `slug == "itemized"` or `slug.endswith("_itemized")` (verifying `url` matches `itemizedapp/itemized` when present), then call `await client.addons.addon_info(slug)` to read `hostname` (falling back to `hostname_from_addon_slug(slug)`), `ingress_port` (default `8080`), `state`, and `slug`.
- **URL & SSL**: Construct `http://{hostname}:{ingress_port}` with `verify_ssl=False` (plain HTTP over internal hassio Docker bridge) and store `addon_slug` in entry data (`CONF_ADDON_SLUG = "addon_slug"`).

### 2. Config flow state machine (`config_flow.py`)
- **Choice**:
  - `async_step_user`: If a local Itemized App is detected, show `async_show_menu(menu_options=["local_app", "manual"])`; otherwise proceed directly to `async_step_manual`.
  - `async_step_local_app`: Check `info.state == "started"` (abort/error with `addon_not_running` if stopped), check unique ID on normalized URL, then enter `_async_start_pairing(...)`.
  - `async_step_manual`: Validate URL via `normalize_base_url` plus guardrail rejecting `/api/hassio_ingress/` or `/app/` paths (`ingress_url_not_supported`), check unique ID, then enter `_async_start_pairing(...)`.
  - Pairing step (`async_step_pair` + `async_step_pair_fallback`): Try `client.async_start_pairing("Home Assistant")`. If unsupported (404/403) or `pairing_enabled` is false, transition directly to manual `api_token` input step. Otherwise launch background polling task via `self.hass.async_create_background_task` and render `async_show_progress(progress_action="wait_for_pairing", description_placeholders={"code": user_code, "url": approval_url}, progress_task=...)` where `approval_url` is `/app/{addon_slug}/pair/{user_code}` for local App entries or `{base_url}/pair/{user_code}` for external servers. Include a clean fallback/retry path if denied, expired, or cancelled.
  - `async_step_reconfigure`: Lets users re-select the detected local App or update `url` / `verify_ssl`, validates against `GET /api/integrations` using the stored `api_token` (or starts `reauth`/token prompt if rejected), updates `entry.data` (including `addon_slug`), updates `unique_id` when non-conflicting, and reloads the entry.

### 3. Device `configuration_url`, `reauth`, and `diagnostics.py`
- **Choice**:
  - `itemized_device_info` in `entity.py` sets `configuration_url=f"homeassistant://app/{addon_slug}"` when `entry.data.get(CONF_ADDON_SLUG)` is non-empty, otherwise `entry.data[CONF_URL]`.
  - `reauth` offers browser pairing when supported (linking `/app/{addon_slug}/pair/{code}` when `addon_slug` is present) plus manual token replacement.
  - `diagnostics.py` implements `async_get_config_entry_diagnostics` using `homeassistant.components.diagnostics.async_redact_data(entry.data, {CONF_API_TOKEN})`, returning entry options, `integration` info/capabilities, coordinator `last_update_success`, and SSE stream connection status.

### 4. `itemized.snooze_item` action (`api.py`, `services.py`, `services.yaml`)
- **Choice**: Add `ItemizedClient.async_patch_item_due_date(item_id: int, due_on_date: str)` calling `PATCH /api/items/{item_id}` with `{"due_on_date": due_on_date}` (reusing the existing server endpoint rather than requiring a brand-new server endpoint).
- **Behavior**: `itemized.snooze_item` accepts `name` or `product_id`, optional `item_id`, `days` (1..365, default 7), and optional `all_overdue` (bool, default `False`). When `all_overdue` is true, it queries `async_get_items(status="in_stock", due_before=yesterday)` filtered to `product_id` and patches each overdue item; otherwise it patches `item_id` or `product.next_item_id`. Refreshes coordinators afterward.

### 5. SSE push updates (`custom_components/itemized/events.py`)
- **Choice**: When `integration.capabilities.get("events.stream")` is true, `async_setup_entry` spawns an entry-scoped background task reading `GET /api/events` with `aiohttp` (`timeout=aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=90)` so 25s server keepalives prevent premature reads while still detecting dead TCP sockets).
- **Debounce & backoff**: Debounce bursts of SSE events within ~0.5s before calling `coordinator.async_request_refresh()` and `shopping_list_coordinator.async_request_refresh()`. Reconnect with jittered exponential backoff (`2s -> 4s -> ... -> 60s`). On HTTP 401/403, call `entry.async_start_reauth(hass)` and stop the listener until reloaded. Keep `manifest.json` `iot_class` compatible with HACS/hassfest (`local_push` if always supported, or verify whether `local_polling` vs `local_push` is preferred; both pass hassfest).

### 6. Integration-native blueprints & HACS Default readiness
- **Choice**: Ship `blueprints/automation/itemized/expiration_actions.yaml` and `blueprints/automation/itemized/shopping_reminder.yaml` inside `itemized-hass` using entity selectors for the itemized sensors and `itemized.consume_item` / `itemized.snooze_item`, with configurable notification action and panel/URL prefix (`app_path` input) so Companion App tap-through opens `/app/<slug>/products/<id>` or `/app/<slug>/shopping`.
- **HACS Default**: Verify `hacs.json`, `manifest.json`, `custom_components/itemized/brand/icon.png` + `icon@2x.png`, `README.md`, and CI `validate.yml` (`hassfest` + `hacs/action`) pass with zero warnings.

## Risks / Trade-offs

- **[Relative `/app/...` link behavior in HA mobile WebView vs browser]** -> Provide both the clickable markdown link and the short `XXXX-XXXX` code (plus `/pair` fallback link) in `description_placeholders`, and use `async_show_progress` so returning to the integration flow resumes cleanly even if the user opened Itemized in the same tab or another device.
- **[`homeassistant://app/<slug>` deep-link availability]** -> Supported by modern Home Assistant Frontend for App panels; if `addon_slug` is absent (manual/external server), `configuration_url` continues to use `CONF_URL`.
- **[SSE connection drop behind aggressive proxies]** -> `sock_read=90` with 25s server `: ping` comments detects silent disconnects within ~90s, bounded backoff avoids thundering herds, and existing scheduled polling remains active as fallback.
