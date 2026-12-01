# Proposal

## Why

The integration can display inventory and synchronize the shopping list, but Assist pipelines, dashboards, and automations still cannot safely act on a spoken product name. Native actions are needed now to consume or add stock, manage shopping-list membership, and print labels without fuzzy matches silently mutating the wrong product.

## What Changes

- Extend the itemized API client and immutable models with product-name resolution, direct product lookup, item consumption and creation, and product/item label printing using itemized API v1.
- Add five native Home Assistant actions with optional structured responses: `itemized.resolve_product`, `itemized.consume_item`, `itemized.add_item`, `itemized.toggle_shopping_list`, and `itemized.print_label`.
- Require exactly one of `name` or `product_id` for product-targeted actions. Name-based mutations must produce one unambiguous exact resolve match; unsuccessful, fuzzy-only, ambiguous, and out-of-stock mutation requests raise `ServiceValidationError` before mutation rather than returning apparently successful response data.
- Support an optional itemized `config_entry_id`, automatically select the only loaded entry when unambiguous, and reject missing, ambiguous, unknown, or unloaded entry selections.
- Register the actions once across config entries, refresh summary and shopping-list coordinators concurrently after inventory or shopping-list mutations, and unregister the actions when the last itemized entry unloads.
- Add `services.yaml`, action translations and exception messages, service icons, README action/Assist examples, and comprehensive client/service tests. Replace the README's stale read-only scope statement while documenting the new behavior.
- No backend changes, new runtime dependencies, config-entry migration, barcode resolution, product creation through `add_item`, or automatic selection among fuzzy/ambiguous candidates.

## Capabilities

### New Capabilities

- `inventory-actions`: Exposes native Home Assistant actions for read-only product resolution and strictly targeted inventory, shopping-list, and label-printing operations with config-entry selection, structured responses, synchronized refreshes, and safe service lifecycle behavior.

### Modified Capabilities

- `server-connection`: API access expands with product resolution and direct product lookup reads plus item consume/create and product/item label-printing mutations, while preserving the existing authentication, error, and shared-session contracts.

## Impact

- Extends `custom_components/itemized/api.py`, `models.py`, `const.py`, and `__init__.py`; adds `services.py` and `services.yaml`.
- Updates `strings.json`, `translations/en.json`, `icons.json`, `pyproject.toml` package data if required for `services.yaml`, and `README.md`.
- Consumes verified itemized API v1 endpoints: `GET /api/resolve`, `GET /api/products/{id}`, `POST /api/items/{id}/consume`, `POST /api/items`, `POST /api/products/{id}/print-label`, `POST /api/items/{id}/print-label`, and the existing shopping-list add/remove endpoints.
- Adds `tests/test_services.py` and action fixtures; extends `tests/test_api.py`, lifecycle tests, and HTTP helpers. Verification uses Ruff and the existing pytest suite with no live-network dependency.
- Existing sensors, calendar, todo entity, entry data, and options remain compatible; servers without `products.resolve` retain existing entities and reject only name-based resolution/actions that require that capability.
