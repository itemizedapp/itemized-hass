# Tasks

## 1. Product resolution and direct-target API

- [x] 1.1 Add `CAPABILITY_PRODUCTS_RESOLVE`, frozen slotted resolve candidate/result and direct-product models, and strict parsers for every required field; add representative resolve/product fixtures and verify `tests/test_api.py` covers exact, ambiguous, fuzzy-only, empty, out-of-stock, and malformed payloads.
- [x] 1.2 Add `ItemizedNotFoundError` for HTTP 404 without disturbing existing auth/validation/transport handling, implement `async_resolve_product(query, limit=10)` and `async_get_product(product_id)`, and verify client tests assert URL encoding, default/custom limits, first-unconsumed-item selection, empty items, HTTP 400/404 behavior, and no mutation requests.
- [x] 1.3 Verify the resolution capability remains optional during entry setup by extending `tests/test_init.py` for a server without `products.resolve`; confirm existing sensors/calendar/todo still load and no resolve request occurs.

## 2. Inventory and shopping-list mutation API

- [x] 2.1 Add immutable consume/add result models and implement bodyless `async_consume_item` plus `async_add_item` with quantity, location, client-level purchase date, due date, notes, and omitted unset keys; verify `tests/test_api.py` covers exact paths/bodies, created IDs, `already_consumed`, HTTP 422 messages, and malformed responses.
- [x] 2.2 Add the immutable print result model and implement product/item print-label methods; verify client tests cover bodyless POSTs, `ok`, warnings/PDF URLs, null-to-empty collection normalization, not-found handling, and no inventory mutation.
- [x] 2.3 Implement `async_pin_shopping_list_product(product_id)` and return an immutable `still_on_list`/`reason` removal result from `async_delete_shopping_list_item`; verify API tests cover pin-by-ID and low-stock/null removal reasons, and existing todo tests confirm the richer return type does not change todo behavior.

## 3. Service infrastructure and read-only resolution action

- [x] 3.1 Create `services.py` with per-action schemas, positive-ID/quantity validation, call-time loaded-entry selection, common direct/name target resolution, strict exact/unambiguous guards, JSON-safe response conversion, and translated validation/API error mapping; verify `tests/test_services.py` covers missing/conflicting targets, invalid numbers, unknown/wrong-domain/unloaded entries, single-entry auto-selection, multi-entry ambiguity, missing resolve capability, and fuzzy/non-exact/ambiguous/no-match rejection without mutation.
- [x] 3.2 Implement `itemized.resolve_product` with `SupportsResponse.OPTIONAL`, query/limit handling, complete candidate responses, and no-match success; verify public service-call tests cover requested and unrequested responses, default/custom limits, capability/API failures, and absence of mutations or coordinator refreshes.
- [x] 3.3 Add `hass.data` entry-ID tracking and service setup/teardown helpers, wire them into successful entry setup/unload without capturing stale entry runtime data, and verify initial lifecycle tests cover idempotent setup, failed unload preservation, reload behavior, and cleanup when no tracked entries remain.

## 4. Consume and add-item actions

- [x] 4.1 Implement and register `itemized.consume_item` with explicit-or-next item selection, pre-mutation out-of-stock guards, idempotent remaining-stock accounting, and structured responses; verify public service tests cover happy paths by name and product ID, explicit items, already-consumed responses, zero-stock/null-next-item rejection, strict disambiguation, not-found/API errors, and no mutation on rejected calls.
- [x] 4.2 Implement and register `itemized.add_item` with quantity default 1, location/due-date/notes fields, existing-product-only creation, and created-ID/count responses; verify public service tests cover happy paths by name and product ID, full and default bodies, quantity bounds, unknown products, strict disambiguation, 422 guidance, and no product-creation fallback.
- [x] 4.3 Add the shared concurrent summary/shopping-list refresh helper and use it after successful consume/add mutations; verify correlated async tests prove both available refreshes start before either completes, summary-only entries refresh once, failed mutations do not refresh, and responses are returned only after refresh completion.

## 5. Shopping-list and label actions

- [x] 5.1 Implement and register `itemized.toggle_shopping_list` with add/remove/toggle selection, capability checks, pin/remove by ID, no-candidate-only add-by-name fallback using configured defaults, and structured membership/reason responses; verify tests cover existing and new products by name, direct product IDs, default toggle, manual removal, low-stock persistence, missing defaults, fuzzy/ambiguous rejection, missing capabilities, concurrent refreshes, and no unintended mutation.
- [x] 5.2 Implement and register `itemized.print_label` with product-versus-item endpoint selection and warning/PDF responses; verify public service tests cover name and product-ID targets, explicit item IDs, strict disambiguation, nonfatal warnings, empty/null collections, API errors, and absence of stock mutations or coordinator refreshes.
- [x] 5.3 Complete lifecycle and failure-contract coverage for all five actions; verify `tests/test_services.py` and `tests/test_init.py` show one registration per action across multiple entries, retention after partial unload, removal after the last unload, and `ServiceValidationError` rather than structured error/success payloads when rejected calls use `return_response=True`.

## 6. Action metadata and documentation

- [x] 6.1 Add `services.yaml` with every action/field, defaults, examples, and appropriate selectors including itemized-filtered config entries; add matching service and exception keys to `strings.json` and `translations/en.json`, distinct service icons to `icons.json`, and `services.yaml` to package data, then verify metadata tests check key parity, selector constraints, localization placeholders, and JSON/YAML validity.
- [x] 6.2 Update `README.md` with current calendar/todo/action capabilities, a concise action table, structured-response and strict-disambiguation behavior, multi-entry selection, and YAML/Assist usage examples; verify the documented action names/fields match `services.yaml` and the stale read-only/future-action statements are gone.

## 7. Integration verification

- [x] 7.1 Run `ruff check .`, `ruff format --check .`, and `.venv/bin/pytest`; verify all checks pass, all HTTP is mocked, and the pre-existing sensor/calendar/todo/config-flow tests remain green.
- [x] 7.2 Run `git diff --check` and audit the final diff against the delta specs and design; verify no backend files, entry migrations, new runtime dependencies, fuzzy fallback, intent handlers, or out-of-scope inventory workflows were introduced.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived specs and task completion state.
