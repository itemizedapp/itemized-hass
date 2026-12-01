# Design

## Context

See `proposal.md` for motivation and the `inventory-actions` / `server-connection` delta specs for behavior contracts. The integration already has a shared-session `ItemizedClient`, strict payload parsers, typed runtime data, and summary/shopping-list coordinators. The todo entity establishes the concurrent-refresh pattern and default category/location options used here.

The itemized API reference and backend handlers verify these contracts:

| Operation | Request | Success response used |
| --- | --- | --- |
| Resolve | `GET /api/resolve?q=...&limit=...` | `query`, `exact_match`, `ambiguous`, `candidates` |
| Direct target | `GET /api/products/{id}` | `product`, `variants`, unconsumed `items` in next-due order |
| Consume | bodyless `POST /api/items/{id}/consume` | `item`, `previous`, `already_consumed` |
| Add stock | `POST /api/items` | `items`, `print_warnings`, `pdf_urls` |
| Product label | bodyless `POST /api/products/{id}/print-label` | `ok`, `print_warnings`, `pdf_urls` |
| Item label | bodyless `POST /api/items/{id}/print-label` | `ok`, `print_warnings`, `pdf_urls` |

`POST /api/items` accepts `product_id`, `variant_id`, `location_id`, `purchased_on_date`, `due_on_date`, `notes`, `quantity`, and `label_print_mode`. Quantity is 1–500. Omitted location defaults to the product location, omitted purchase date to today UTC, and omitted/blank due date to the product calculation. The action exposes the requested location/quantity/due-date/notes subset; the client also accepts purchase date for API completeness, while neither layer overrides the product's label-print mode.

Direct product responses deliberately omit `next_item_id`, but their default item list contains only unconsumed units in the same due-date/ID order as resolution. The first item therefore supplies the direct target's next item ID. Summary data is not a substitute because it omits many ordinary in-stock products.

## Goals / Non-Goals

**Goals:**

- Reuse the existing client, model, runtime-data, and coordinator seams without changing entry data or entity behavior.
- Make name-based mutations fail closed and make direct-ID operations equally well-defined.
- Keep action registration independent of any one entry while supporting deterministic multi-entry calls.
- Return small, JSON-safe response objects and translated, actionable failures.
- Exercise all mutations through mocked HTTP and public Home Assistant service calls.

**Non-Goals:**

- No backend changes, barcode/variant resolution, intent handlers, custom conversation agents, optimistic entity state, or automatic fuzzy-match selection.
- No product creation through `add_item`, shopping-list put-away, bulk operations, or action-level purchase-date/label-mode fields.
- No persistent service registry or config-entry migration.

## Decisions

### 1. Add narrow immutable API models and typed not-found errors

Add frozen, slotted models in `models.py`:

- `ItemizedResolveCandidate` with every documented candidate field.
- `ItemizedResolveResult` with `query`, `exact_match`, `ambiguous`, and a candidate tuple.
- `ItemizedProductDetails` with the direct target's ID, name, stock count, next item/due state, and shopping-list fields needed by actions.
- `ItemizedConsumeResult` with consumed item ID and `already_consumed`.
- `ItemizedAddItemsResult` with a created-item-ID tuple.
- `ItemizedPrintResult` with warning and PDF-URL tuples.
- `ItemizedShoppingListRemoval` with `still_on_list` and optional `reason`, replacing the client's boolean-only removal return while leaving the todo caller compatible because it ignores that return value.

Reuse the existing strict mapping/list/scalar helpers. Require all resolution fields so a malformed payload cannot be mistaken for a safe match. Direct lookup parses the `product` envelope and only the item IDs needed to select the first unconsumed item; it does not reuse the integration's `ItemizedItem`, whose read projection differs from the catalog item shape. Null printer collections normalize to empty tuples. Service-response conversion explicitly turns tuples into JSON arrays.

Add `ItemizedNotFoundError(ItemizedApiError)` for HTTP 404 in the shared request helper. Existing broad `ItemizedApiError` catches remain valid. Preserve the existing 401/403, 422, transport, timeout, and JSON-error behavior.

**Alternative considered:** Using summary products or `consume-next` for direct IDs would respectively lose products absent from summary arrays and fragment the consume contract. A direct product lookup gives every action the same target fields and still uses the required item-specific consume endpoint.

### 2. Keep endpoint methods small and explicit

Extend `ItemizedClient` with:

- `async_resolve_product(query, limit=10)` using `urlencode` and returning `ItemizedResolveResult`.
- `async_get_product(product_id)` returning `ItemizedProductDetails`.
- `async_consume_item(item_id)` returning `ItemizedConsumeResult`.
- `async_add_item(product_id, quantity=1, location_id=None, purchased_on_date=None, due_on_date=None, notes=None)` returning created IDs and omitting unset optional keys.
- `async_print_product_label(product_id)` and `async_print_item_label(item_id)` returning `ItemizedPrintResult`.
- `async_pin_shopping_list_product(product_id)` for the exact `{"product_id": ...}` body, sharing the existing shopping-list item parser.

Change `async_delete_shopping_list_item` to return `ItemizedShoppingListRemoval`. Add `CAPABILITY_PRODUCTS_RESOLVE = "products.resolve"`; do not add resolution to `REQUIRED_CAPABILITIES`, because existing summary/calendar/todo installations must continue to load on older servers.

**Alternative considered:** Overloading the existing add-by-name shopping-list method with two targeting modes would make its required arguments and defaults less clear. A separate pin-by-ID method preserves the todo API and makes each request body exact.

### 3. Resolve service targets through one fail-closed path

In `services.py`, use a common target resolver for `consume_item`, `add_item`, `toggle_shopping_list`, and `print_label`:

1. Validate that exactly one of `name` or `product_id` is present. Trim names and reject blank values.
2. For `product_id`, call `async_get_product`; this path does not require `products.resolve`.
3. For `name`, require the capability, call `async_resolve_product` with the normal limit, and require a top candidate, `candidate.match_type == "exact"`, `result.exact_match`, and `not result.ambiguous` before returning the candidate as the target.
4. Never fall back to candidate position alone, fuzzy similarity, summary sensors, or a different config entry.

The two target models expose the same fields consumed by actions, so handlers can share stock, next-item, and shopping-list logic without manufacturing a fake resolution match for direct IDs. An explicit `item_id` remains an exact unit selection; the product target supplies the required safety/context checks and response identity, while the backend's item endpoint supplies idempotent consume behavior.

`resolve_product` uses the same client method but returns all candidates and flags instead of applying the mutation guard. Its no-match result is a successful read-only response.

**Alternative considered:** Returning candidate lists as structured mutation errors would create two failure contracts and could let automation flows continue after a rejected mutation. Raising translated `ServiceValidationError` consistently is safer; callers that need candidates can explicitly call `resolve_product` first.

### 4. Select loaded entries at call time and track registrations separately

Add a call-time entry resolver:

- With `config_entry_id`, fetch the entry, require `entry.domain == DOMAIN`, `entry.state is ConfigEntryState.LOADED`, and initialized runtime data.
- Without it, filter `hass.config_entries.async_entries(DOMAIN)` to loaded entries. Use the sole result or raise distinct no-entry/multiple-entry validation errors.

For lifecycle, keep a `hass.data[DOMAIN]` set of entry IDs whose setup completed. At the end of successful `async_setup_entry`, add the ID and register all five handlers only when transitioning from an empty set. After a successful unload, discard the ID; when the set becomes empty, remove all five services and the tracking data. Failed platform unloads leave registration untouched. A one-entry reload may unregister and re-register actions, while other entries keep them continuously available.

Handlers look up entries at invocation time rather than closing over a particular entry, preventing stale client/coordinator references after reloads.

**Alternative considered:** Registering in `async_setup` for the life of Home Assistant is simpler but violates the requested last-entry cleanup. Checking service existence alone cannot determine when the final entry has unloaded.

### 5. Use explicit schemas, optional responses, and translated failures

Define per-action Voluptuous schemas and matching `services.yaml` metadata:

- Every action has optional `config_entry_id` with a `config_entry` selector filtered to `integration: itemized`.
- `resolve_product` has `query` and `limit` (1–50, default 10).
- Product actions have optional `name` / `product_id`; consume and print add optional positive `item_id`.
- Add has `quantity` (1–500, default 1), positive `location_id`, `due_on_date` using HA date validation/selector, and multiline `notes`.
- Shopping list has `action` as an `add` / `remove` / `toggle` select, default `toggle`.

Register each with `SupportsResponse.OPTIONAL`. Handlers return a dictionary only when `call.return_response` is true, otherwise `None`, matching modern HA service behavior.

Use translation-backed `ServiceValidationError` for entry/target/capability/not-found/out-of-stock/disambiguation failures and for itemized 422 validation messages. Use translated `HomeAssistantError` for authentication, connection, and other API failures. Neither path includes tokens or raw payloads. This policy is unchanged by `return_response`: expected validation failures never become successful-looking response dictionaries.

### 6. Keep each action's mutation and response algorithm deterministic

- **Consume:** Reject targets with `in_stock_count == 0` or `next_item_id is None` before any consume request, as required even when an explicit item is supplied. Consume explicit `item_id` or `next_item_id`. Compute remaining stock from the pre-action count, subtracting one only when `already_consumed` is false. Refresh, then return `product_id`, `product_name`, `consumed_item_id`, and `remaining_stock`.
- **Add:** Create only under the resolved/direct product ID. Return the server-created `item_ids`, `created_count = len(item_ids)`, and product identity after refreshing. The action does not pass purchase date or label mode, so normal server defaults apply.
- **Shopping list:** Require `shopping_list.read`; after determining the effective operation, require `shopping_list.add` or `shopping_list.remove`. `toggle` uses the target's current `on_shopping_list`. Existing products are pinned by ID or removed by ID. Only explicit `add` with zero candidates may create by trimmed name with configured defaults; fuzzy, non-exact, ambiguous, remove, and toggle no-match cases fail closed. Add responses derive state from the returned item. Remove responses use `still_on_list` and `reason`, setting `on_shopping_list = still_on_list`; add responses set `still_on_list` to the returned membership state.
- **Print:** Use the item print endpoint only when `item_id` is present, otherwise the product endpoint. Return target identity, optional item ID, warnings, and PDF URLs. Do not check stock, refresh coordinators, or mutate inventory.

After consume, add, and shopping-list mutations, use `asyncio.gather` for summary refresh and shopping-list refresh when that coordinator exists. A server without shopping-list reads still gets the summary refresh without manufacturing a coordinator. Resolve and print never call this helper.

### 7. Package discovery metadata and document actual Assist usage

Add `services.yaml` to package data alongside the existing JSON assets. Add `services` entries to `strings.json` and `translations/en.json` for every action/field and `exceptions` entries for all validation/transport messages. Add a `services` section to `icons.json` with distinct icons for resolve, consume, add, shopping-list toggle, and print.

Update README feature/scope copy to remove the stale read-only claim and add concise YAML examples for response-consuming automations plus guidance for exposing actions to an LLM/Assist pipeline. Do not imply that spoken sentences work without an Assist intent, automation, or LLM tool configuration.

### 8. Test public service behavior and prove refresh concurrency

Extend `tests/test_api.py` and fixtures for exact, ambiguous, fuzzy-only, and empty resolution; URL encoding and limits; malformed payloads and HTTP 400; direct product lookup with/without items and 404; consume idempotence; add bodies including client-level purchase date and omitted keys; product/item print parsing; pin-by-ID; removal reason; and existing error classes.

Add `tests/test_services.py` using `hass.services.async_call(..., return_response=True)` and mocked HTTP/client methods:

- Registration, response support, single-entry auto-selection, explicit selection, multiple-entry ambiguity, unknown/wrong-domain/unloaded entries, and last-entry unregistration (with lifecycle coverage in `test_init.py` as appropriate).
- Resolve success/no-match/capability failure and every action's happy path by both name and product ID, including exact request bodies and response payloads.
- Fuzzy-only, non-exact, ambiguous (including `limit=1`), empty-match, and out-of-stock guards with assertions that no mutation endpoint was called.
- Explicit item consume, already-consumed stock accounting, add defaults, shopping-list add/remove/toggle, no-candidate creation with defaults, missing-default 422 guidance, low-stock removal, product/item printing, and warning/PDF responses.
- Capability and API/transport error mapping without token leakage.
- Coordinator refresh tests using correlated async doubles/events so both refreshes must start before either is allowed to finish, rather than merely asserting two sequential calls. Also cover entries without a shopping-list coordinator and verify resolve/print do not refresh.

Validate `services.yaml`, both localization files, and `icons.json` for matching action/field keys and selectors. Finish with `ruff check .`, `ruff format --check .`, and `.venv/bin/pytest`; all HTTP remains mocked.

## Risks / Trade-offs

- [Resolution state can become stale before mutation] → Treat consume as idempotent, map not-found/validation failures without retrying a different target, and refresh coordinators after success; never resolve a second fuzzy candidate automatically.
- [An explicit item ID can be mismatched with its product target] → Document that item IDs are exact advanced inputs and use the resolved product only for prechecks/response context; do not silently substitute another item. The backend remains authoritative for item existence and consumption state.
- [Direct lookup adds one read before product-ID mutations] → Accept the small request cost for consistent names, stock, next-item, and shopping-list state and to avoid incomplete summary lookups.
- [Add-item may print according to the product's server-side default] → Preserve normal itemized behavior rather than silently forcing labels off; use `print_label` for explicit reprints and keep stock responses focused on created IDs.
- [A one-entry reload briefly removes actions] → Register only after successful setup and clean up only after successful unload; multi-entry installations retain continuous availability.
- [Optional responses can make validation handling easy to overlook] → Always raise validation errors and test failures with `return_response=True` as well as ordinary calls.
- [Older servers lack `products.resolve`] → Keep it optional at setup, reject only name-based actions, and allow direct product-ID actions to continue.

## Migration Plan

No stored-data migration is needed. After upgrading, reload itemized entries or restart Home Assistant so the actions register and metadata loads. Existing entries without `products.resolve` retain all prior entities and can use direct-ID actions. Rolling back the integration and reloading removes the actions; it does not undo inventory mutations a user already requested, but upgrade and rollback themselves perform no mutations.
