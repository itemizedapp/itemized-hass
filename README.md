# Itemized for Home Assistant

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=itemized)

A custom Home Assistant integration for [itemized](https://github.com/itemizedapp/itemized), the self-hosted household inventory and expiration tracker.

## Features

- Connects to one itemized server per config entry.
- Validates the itemized API version and required summary capabilities before setup.
- Exposes four summary sensors: due soon, overdue, shopping list, and in-stock items.
- Includes lightweight product attributes on the due-soon, overdue, and shopping-list sensors.
- Supports a configurable polling interval from 30 to 3600 seconds.
- Offers optional default category and location selections for future add-by-name actions.
- Recovers from revoked API tokens with a token-only reauthentication flow.

This release is read-only. Calendar entities, todo entities, shopping-list mutations, and custom Assist actions are intentionally out of scope.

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

Open the integration's **Configure** action to change the polling interval or select optional default category and location values. Saving options reloads the config entry so the new interval applies immediately.

## Sensors

| Sensor | Description |
| --- | --- |
| Due soon | Products with items approaching their due date. |
| Overdue | Products with overdue items. |
| Shopping list | Products on the shopping list. |
| In stock items | Total number of in-stock item units. |

The due-soon, overdue, and shopping-list sensors expose a `products` attribute with each product's `id`, `name`, `next_due_on_date`, and `next_item_id`.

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
