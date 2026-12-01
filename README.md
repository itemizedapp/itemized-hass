# Itemized for Home Assistant

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=itemized)

A custom Home Assistant integration for [itemized](https://github.com/itemizedapp/itemized), the self-hosted household inventory and expiration tracker.

## Features

- Connects to one itemized server per config entry.
- Validates the itemized API version and required summary capabilities before setup.
- Exposes four summary sensors: due soon, overdue, shopping list, and in-stock items.
- Includes lightweight product attributes on the due-soon, overdue, and shopping-list sensors.
- Adds a calendar of expiration dates and a two-way shopping-list todo entity.
- Provides five native actions for product resolution, consumption, stock creation, shopping-list membership, and label printing.
- Supports a configurable polling interval from 30 to 3600 seconds.
- Offers optional default category and location selections for new products added to the shopping list.
- Recovers from revoked API tokens with a token-only reauthentication flow.

Actions return structured data when requested, refresh inventory after successful mutations, and require an exact, unambiguous product match for every name-based mutation. Direct product IDs are supported for servers and automations that already know the target.

## Requirements

- Home Assistant 2026.1.0 or newer.
- A reachable itemized server using API v1 with the `summary.read` and `summary.next_item_id` capabilities.
- A personal itemized API token beginning with `itm_`.

## Installation

### HACS or Home Assistant Marketplace

1. Add this repository as a custom integration repository in HACS, or install it from the Home Assistant Marketplace when available.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Itemized**.

### Manual installation

1. Copy the `custom_components/itemized` directory into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Itemized**.

## Configuration

1. In itemized, open **Settings > API Tokens** and create a personal token. The token starts with `itm_`.
2. In Home Assistant, add the **Itemized** integration and enter:
   - **Server URL**: the base URL of your itemized server, for example `https://itemized.example.com`. A path prefix such as `https://example.com/itemized` is preserved.
   - **Personal API Token**: the token created in itemized.
   - **Verify SSL certificate**: leave enabled unless you are using a self-signed certificate you explicitly trust.
3. Submit the form. Home Assistant validates the connection and creates one device for the itemized server.

The server URL is normalized by trimming surrounding whitespace and trailing slashes. The normalized URL is the unique identity of the config entry, so the same server cannot be added twice.

### SSL guidance

SSL verification is enabled by default. Disabling it allows Home Assistant to connect to a server with a certificate it cannot verify, but it also exposes the personal API token to interception. Prefer installing a trusted certificate. If you must use a self-signed certificate, disable verification only on a trusted local network.

### Options

Open the integration's **Configure** action to change the polling interval or select optional default category and location values used when `itemized.toggle_shopping_list` creates a new product. Saving options reloads the config entry so the new interval applies immediately.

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
| `itemized.toggle_shopping_list` | Add, remove, or toggle shopping-list membership. | `name` or `product_id`, `action`, `config_entry_id` |
| `itemized.print_label` | Print a product label or an exact item label. | `name` or `product_id`, `item_id`, `config_entry_id` |

Every product action accepts exactly one of `name` or `product_id`. A name must resolve to one unambiguous `exact` candidate; prefix, substring, fuzzy, and ambiguous matches are rejected before any mutation. Use `itemized.resolve_product` first when a caller needs to present candidates. Direct product-ID actions do not require the server's `products.resolve` capability.

All five actions support optional response data. Consume returns `product_id`, `product_name`, `consumed_item_id`, and `remaining_stock`; add returns `product_id`, `product_name`, `item_ids`, and `created_count`; shopping-list actions return `product_id`, `product_name`, `on_shopping_list`, `still_on_list`, and `reason`; printing returns `product_id`, `product_name`, optional `item_id`, `print_warnings`, and `pdf_urls`. Validation failures raise an error even when a response is requested.

`config_entry_id` may be omitted when exactly one itemized entry is loaded. With multiple servers, select the intended entry explicitly.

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

## Troubleshooting

- **Invalid authentication**: confirm the token was copied completely and has not been revoked.
- **Cannot connect**: confirm Home Assistant can reach the configured URL and that the certificate is trusted.
- **Incompatible server**: update itemized to a release that provides API v1 with `summary.read` and `summary.next_item_id`.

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
