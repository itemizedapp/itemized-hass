# Itemized Home Assistant Integration

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=itemized)

A custom Home Assistant integration for [itemized](https://github.com/itemizedapp/itemized), the self-hosted household inventory and expiration tracker.

## Features

- **One-click local Itemized App setup**: Automatically detects an installed Home Assistant Supervisor App (`itemizedapp/itemized`) and resolves its internal container URL with no manual hostname guessing.
- **Browser-mediated pairing**: Approves a short `XXXX-XXXX` verification code directly in Itemized (with automatic fallback to manual `itm_...` Personal API Token entry on older servers).
- **Real-time SSE updates**: Subscribes to `GET /api/events` when the server advertises `events.stream`, triggering immediate debounced updates on `inventory.changed` and `shopping_list.changed` while retaining scheduled polling as a fallback.
- **Summary sensors, calendar, and todo list**: Exposes due soon, overdue, shopping list, and in-stock item sensors (with `products` attributes), an expiration calendar, and a two-way shopping-list `todo` entity.
- **Six native Home Assistant actions**: `itemized.resolve_product`, `itemized.consume_item`, `itemized.add_item`, `itemized.snooze_item`, `itemized.toggle_shopping_list`, and `itemized.print_label`.
- **Non-destructive Reconfigure & Reauthentication**: Switch between the local Itemized App and an external server URL (or replace a revoked token via browser pairing or manual entry) without losing entities.
- **Integration-native automation blueprints**: Ready-to-import blueprints for actionable expiration notifications and store-zone shopping reminders without `rest_command` packages or `secrets.yaml`.
- **Redacted diagnostics**: Downloadable config-entry diagnostics with `api_token` automatically redacted.

Actions return structured data when requested, refresh inventory after successful mutations, and require an exact, unambiguous product match for every name-based mutation. Direct product IDs are supported for servers and automations that already know the target.

## Requirements

- Home Assistant 2026.1.0 or newer.
- A reachable itemized server using API v1 with the `summary.read` and `summary.next_item_id` capabilities (or the [Itemized Home Assistant App](https://github.com/itemizedapp/itemized-ha-app)).

## Installation

### HACS

1. Search for **Itemized** in HACS (or add `https://github.com/itemizedapp/itemized-hass` as a custom integration repository if not yet in the default store).
2. Download the integration and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Itemized**.

### Manual installation

1. Copy the `custom_components/itemized` directory into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Itemized**.

## Configuration

### Local Home Assistant App (Supervised / HA OS)

1. Ensure the **Itemized** App is installed and running in **Settings > Apps**.
2. Add the **Itemized** integration in **Settings > Devices & services > Add integration**.
3. Choose **Connect to local Itemized App**.
4. Click the approval link shown in the pairing dialog (or open Itemized and approve the displayed `XXXX-XXXX` code). Home Assistant receives a Personal API Token automatically and links the integration device's **Visit** button directly to the Itemized sidebar panel (`homeassistant://app/<addon_slug>`).

### External Itemized server

1. Choose **Connect to an external itemized server** (shown directly if no local App is installed).
2. Enter:
   - **Server URL**: the direct base URL of your itemized server, for example `https://itemized.example.com` or `https://example.com/itemized`. Do **not** paste a Home Assistant `/api/hassio_ingress/...` or `/app/...` panel URL—those cannot be used for API access and are rejected during validation.
   - **Verify SSL certificate**: leave enabled unless you are using a self-signed certificate you explicitly trust.
3. If your server supports browser pairing, approve the `XXXX-XXXX` code in Itemized. On older servers (or if you choose manual entry after a failed pairing), enter a Personal API Token beginning with `itm_` from itemized **Settings > API Tokens**.

The server URL is normalized by trimming surrounding whitespace and trailing slashes. The normalized URL is the unique identity of the config entry, so the same server cannot be added twice.

### Reconfigure & Reauthentication

- **Reconfigure**: Open the integration entry's menu (**Reconfigure**) to switch between the detected local Itemized App and an external server URL/SSL configuration without deleting the entry or losing entity IDs.
- **Reauthenticate**: If a token is revoked, Home Assistant starts a reauthentication flow offering browser pairing (linking `/app/<addon_slug>/pair/<code>` for App-paired entries) or manual `itm_...` token entry.

### SSL guidance

SSL verification is enabled by default. Disabling it allows Home Assistant to connect to a server with a certificate it cannot verify, but it also exposes the personal API token to interception. Prefer installing a trusted certificate. If you must use a self-signed certificate, disable verification only on a trusted local network.

### Options

Open the integration's **Configure** action to change the fallback polling interval (30–3600 seconds) or select optional default category and location values used when `itemized.toggle_shopping_list` creates a new product. Saving options reloads the config entry so the new interval applies immediately.

## Real-Time Updates & Polling

When the server's `GET /api/integrations` response advertises `events.stream: true`, the integration opens an authenticated background SSE stream (`GET /api/events`). `inventory.changed` and `shopping_list.changed` events trigger debounced coordinator refreshes immediately, while the configured polling interval remains active as a safety net.

## Sensors

| Sensor | Description |
| --- | --- |
| Due soon | Products with items approaching their due date. |
| Overdue | Products with overdue items. |
| Shopping list | Products on the shopping list. |
| In stock items | Total number of in-stock item units. |

The due-soon, overdue, and shopping-list sensors expose a `products` attribute with each product's `id`, `name`, `next_due_on_date`, and `next_item_id`.

## Calendar and todo

- `calendar.itemized_expirations` lists upcoming item expiration dates.
- `todo.itemized_shopping_list` provides a two-way view of the itemized shopping list when the server supports `shopping_list.read`. Add, check, and remove actions follow the server's advertised capabilities.

## Actions

| Action | Purpose | Fields |
| --- | --- | --- |
| `itemized.resolve_product` | Resolve a product name into ranked candidates. | `query`, `limit`, `config_entry_id` |
| `itemized.consume_item` | Consume an explicit item or the product's next item. | `name` or `product_id`, `item_id`, `config_entry_id` |
| `itemized.add_item` | Add stock to an existing product. | `name` or `product_id`, `quantity`, `location_id`, `due_on_date`, `notes`, `config_entry_id` |
| `itemized.snooze_item` | Advance the due date for one item or all overdue units. | `name` or `product_id`, `item_id`, `days`, `all_overdue`, `config_entry_id` |
| `itemized.toggle_shopping_list` | Add, remove, or toggle shopping-list membership. | `name` or `product_id`, `action`, `config_entry_id` |
| `itemized.print_label` | Print a product label or an exact item label. | `name` or `product_id`, `item_id`, `config_entry_id` |

Every product action accepts exactly one of `name` or `product_id`. A name must resolve to one unambiguous `exact` candidate; prefix, substring, fuzzy, and ambiguous matches are rejected before any mutation. Use `itemized.resolve_product` first when a caller needs to present candidates. Direct product-ID actions do not require the server's `products.resolve` capability.

All six actions support optional response data:
- `itemized.consume_item` returns `product_id`, `product_name`, `consumed_item_id`, and `remaining_stock`.
- `itemized.add_item` returns `product_id`, `product_name`, `item_ids`, and `created_count`.
- `itemized.snooze_item` returns `product_id`, `product_name`, `snoozed_item_ids`, `due_on_date`, and `updated_count`.
- `itemized.toggle_shopping_list` returns `product_id`, `product_name`, `on_shopping_list`, `still_on_list`, and `reason`.
- `itemized.print_label` returns `product_id`, `product_name`, optional `item_id`, `print_warnings`, and `pdf_urls`.

Validation failures raise an error even when a response is requested. `config_entry_id` may be omitted when exactly one itemized entry is loaded.

### Automation example

```yaml
script:
  consume_exact_product:
    alias: Consume an exactly resolved product
    fields:
      product_name:
        selector:
          text:
    sequence:
      - action: itemized.resolve_product
        data:
          query: "{{ product_name }}"
        response_variable: resolution
      - condition: template
        value_template: >-
          {{ resolution.exact_match and not resolution.ambiguous
             and resolution.candidates[0].match_type == 'exact' }}
      - action: itemized.consume_item
        data:
          product_id: "{{ resolution.candidates[0].product_id }}"
        response_variable: consumed
      - action: persistent_notification.create
        data:
          title: Consumed {{ consumed.product_name }}
          message: "{{ consumed.remaining_stock }} remaining"
```

### Assist and LLM usage

The actions can be exposed as tools to an LLM conversation agent or called from Assist scripts. The integration does not add sentence triggers or intents, so spoken commands require an Assist pipeline, automation, or LLM tool configuration that calls these actions. Prefer `itemized.resolve_product` for read-only candidate lookup and require an exact match before any mutation.

## Automation Blueprints

This repository includes two integration-native blueprints under `blueprints/automation/itemized/` that work directly with `itemized-hass` sensors and native actions—no `rest_command` YAML or `secrets.yaml` tokens required:

- [`blueprints/automation/itemized/expiration_actions.yaml`](blueprints/automation/itemized/expiration_actions.yaml): Daily actionable Companion App notifications for overdue and due-soon products with **Consumed** (`itemized.consume_item`) and **Snooze** (`itemized.snooze_item`, including `all_overdue: true` for overdue items) buttons, plus configurable app panel/URL tap-through links.
- [`blueprints/automation/itemized/shopping_reminder.yaml`](blueprints/automation/itemized/shopping_reminder.yaml): Sends one shopping-list summary notification when a person enters a configured store zone and the shopping-list sensor count is positive.

## Troubleshooting

- **Local App stopped**: Start the Itemized App under **Settings > Apps** before selecting **Connect to local Itemized App**.
- **Ingress or `/app/` URL rejected**: External server setup requires the direct itemized server URL (not `/api/hassio_ingress/...` or `/app/...`).
- **Invalid authentication**: Reauthenticate from **Settings > Devices & services** using browser pairing or a valid `itm_...` token.
- **Cannot connect**: Confirm Home Assistant can reach the configured URL and that the certificate is trusted.
- **Incompatible server**: Update itemized to a release that provides API v1 with `summary.read` and `summary.next_item_id`.
- **Diagnostics**: Download redacted integration diagnostics from the Itemized device or integration entry menu to inspect capabilities, coordinator status, and SSE stream state without exposing your `api_token`.

## Development

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
```

CI runs Ruff, pytest, hassfest, and HACS validation on pushes and pull requests.

## License

MIT
