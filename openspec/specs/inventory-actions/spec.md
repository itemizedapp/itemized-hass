# inventory-actions Specification

## Purpose

Provides native Home Assistant actions that let Assist, dashboards, and automations resolve product names and act on itemized inventory without ambiguous mutations.

## Requirements

### Requirement: Action registration and lifecycle
The integration SHALL register `resolve_product`, `consume_item`, `add_item`, `snooze_item`, `toggle_shopping_list`, and `print_label` once in the `itemized` domain, with optional response support, and SHALL remove them when the last loaded itemized entry unloads.

#### Scenario: Multiple entries are loaded
- **WHEN** more than one itemized config entry is set up
- **THEN** each action remains registered once and can serve either loaded entry

#### Scenario: One of multiple entries unloads
- **WHEN** an itemized entry unloads while another remains loaded
- **THEN** all six actions remain registered and usable by the remaining entry

#### Scenario: Last entry unloads
- **WHEN** the final loaded itemized entry unloads
- **THEN** all six actions are unregistered without affecting other integrations' actions

### Requirement: Config entry selection
Each action SHALL accept an optional itemized config-entry selector. If omitted, the action SHALL use the sole loaded itemized entry and MUST reject calls when zero or multiple entries are loaded.

#### Scenario: Single entry is selected automatically
- **WHEN** an action omits `config_entry_id` and exactly one itemized entry is loaded
- **THEN** the action uses that entry's client, capabilities, options, and coordinators

#### Scenario: Entry selection is ambiguous
- **WHEN** an action omits `config_entry_id` and multiple itemized entries are loaded
- **THEN** it raises `ServiceValidationError` before contacting or mutating a server

#### Scenario: Selected entry is unavailable
- **WHEN** `config_entry_id` is unknown, belongs to another integration, or is not loaded
- **THEN** the action raises `ServiceValidationError` before contacting or mutating a server

#### Scenario: No entry is loaded
- **WHEN** an action omits `config_entry_id` and no itemized entry is loaded
- **THEN** it raises `ServiceValidationError` with guidance to configure or load itemized

### Requirement: Product target validation
Product-targeted actions SHALL require exactly one of `name` or `product_id`; item IDs and quantities MUST be positive integers, and add quantity MUST be from 1 through 500.

#### Scenario: Name targets a product
- **WHEN** a product-targeted action supplies a nonblank `name` and no `product_id`
- **THEN** it resolves that name before performing the requested operation

#### Scenario: Product ID targets a product directly
- **WHEN** an action supplies a positive `product_id` and no `name`
- **THEN** it looks up that exact product without requiring name resolution or the `products.resolve` capability

#### Scenario: Target is missing or conflicting
- **WHEN** an action supplies neither target or supplies both `name` and `product_id`
- **THEN** it raises `ServiceValidationError` before any itemized mutation

#### Scenario: Numeric input is invalid
- **WHEN** an ID is not positive or add quantity is outside 1 through 500
- **THEN** the action call is rejected before any itemized mutation

### Requirement: Read-only product resolution
The `itemized.resolve_product` action SHALL resolve a nonblank query with an optional limit from 1 through 50, defaulting to 10, and return the query, exact-match and ambiguity flags, and ranked candidates without mutating inventory.

#### Scenario: Candidates are returned
- **WHEN** resolution succeeds with one or more candidates
- **THEN** the response includes each candidate's product identity, name, match type, stock and next-item state, shopping-list state, stock thresholds, category, and default location

#### Scenario: No candidates match
- **WHEN** resolution succeeds with no matches
- **THEN** the action returns `exact_match: false`, `ambiguous: false`, and an empty candidates list rather than raising an error

#### Scenario: Resolution capability is unavailable
- **WHEN** the selected server does not advertise `products.resolve`
- **THEN** the action raises `ServiceValidationError` and makes no resolve request or mutation

### Requirement: Strict name matching for mutations
Every name-based mutation SHALL require a nonempty top candidate with `match_type: exact`, `exact_match: true`, and `ambiguous: false`; otherwise it MUST raise `ServiceValidationError` before mutation.

#### Scenario: Exact unambiguous match is accepted
- **WHEN** the top candidate is exact and the result is neither inexact nor ambiguous
- **THEN** the action uses that candidate's product ID and current product state

#### Scenario: Only fuzzy or other non-exact candidates match
- **WHEN** resolution returns candidates but no unambiguous exact top match
- **THEN** the action rejects the request and sends no consume, create, shopping-list, or print mutation

#### Scenario: Exact matches are ambiguous
- **WHEN** resolution reports `ambiguous: true`, including when the requested limit is one
- **THEN** the action rejects the request and sends no mutation

#### Scenario: Name has no matches
- **WHEN** a mutation other than permitted new shopping-list creation receives no candidates
- **THEN** it raises `ServiceValidationError` and sends no mutation

### Requirement: Item consumption
The `itemized.consume_item` action SHALL consume an explicitly supplied `item_id` or the resolved product's `next_item_id`, reject an out-of-stock target, refresh current state, and return the consumed item and remaining stock.

#### Scenario: Next item is consumed by name
- **WHEN** an exact unambiguous product has stock and a next item ID and no explicit item ID is supplied
- **THEN** the action consumes that next item and returns `product_id`, `product_name`, `consumed_item_id`, and `remaining_stock`

#### Scenario: Specific item is consumed by product ID
- **WHEN** a direct product target has stock and an explicit in-stock `item_id` is supplied
- **THEN** the action consumes that item and returns the same structured success fields

#### Scenario: Product is out of stock
- **WHEN** the target has zero in-stock units or no next item ID
- **THEN** the action raises `ServiceValidationError` stating that the product is out of stock and sends no consume request

#### Scenario: Consume request is repeated for an item
- **WHEN** the server reports that the requested item was already consumed
- **THEN** the action reports the item ID without subtracting another unit from remaining stock

### Requirement: Inventory item creation
The `itemized.add_item` action SHALL add stock only to an exactly targeted existing product, with quantity defaulting to one and optional location, due date, and notes, and SHALL return the created item IDs and count.

#### Scenario: Items are added by name
- **WHEN** an exact unambiguous product is supplied with quantity, location, due date, or notes
- **THEN** the action creates the requested units and returns `product_id`, `product_name`, `item_ids`, and `created_count`

#### Scenario: Defaults are used
- **WHEN** quantity, location, due date, or notes are omitted for a valid direct product target
- **THEN** quantity defaults to one and the server applies its normal product location, purchase-date, and due-date behavior

#### Scenario: Product does not exist
- **WHEN** a direct product ID is unknown or a name has no acceptable exact match
- **THEN** the action raises `ServiceValidationError` and does not create a product or inventory item

### Requirement: Shopping-list action targeting
The `itemized.toggle_shopping_list` action SHALL support `add`, `remove`, and `toggle`, defaulting to `toggle`, using strict exact matching for existing products and permitting new-product creation only for an explicit `add` with no candidates.

#### Scenario: Existing product is added
- **WHEN** `add` targets an exact unambiguous existing product
- **THEN** the action pins that product by ID without creating a duplicate product

#### Scenario: New product is added
- **WHEN** `add` receives no resolution candidates and configured default category and location are available
- **THEN** the action adds the trimmed name with those defaults and returns the resulting product state

#### Scenario: New product defaults are missing
- **WHEN** `add` receives no candidates but the server rejects creation because default category or location is unavailable
- **THEN** the action raises an actionable `ServiceValidationError` directing the user to the integration options

#### Scenario: Fuzzy or ambiguous name is not recreated
- **WHEN** `add` receives fuzzy-only, other non-exact, or ambiguous candidates instead of an unambiguous exact match
- **THEN** the action rejects the request without pinning a candidate or creating a product

#### Scenario: Toggle chooses the inverse state
- **WHEN** `toggle` targets an existing product
- **THEN** it removes membership when currently on the list and adds membership when currently off the list

### Requirement: Shopping-list action result
A successful shopping-list action SHALL refresh current state and return `product_id`, `product_name`, `on_shopping_list`, `still_on_list`, and `reason`, including low-stock membership that survives removal.

#### Scenario: Manual membership is removed
- **WHEN** removal clears the manual pin and no other membership reason remains
- **THEN** the response reports that the product is no longer on the list with a null reason

#### Scenario: Low-stock membership survives removal
- **WHEN** removal clears manual and pending state but the product remains low stock
- **THEN** the response reports `on_shopping_list: true`, `still_on_list: true`, and `reason: low_stock`

#### Scenario: Required shopping-list capability is unavailable
- **WHEN** the selected server lacks the read or mutation capability required by the requested operation
- **THEN** the action raises `ServiceValidationError` before mutation

### Requirement: Label printing
The `itemized.print_label` action SHALL print a product label by default, print an item label when `item_id` is supplied, return printer warnings and PDF URLs, and MUST NOT change stock or shopping-list state.

#### Scenario: Product label is printed
- **WHEN** an exact product target is supplied without `item_id`
- **THEN** the action requests a product label and returns product identity, `print_warnings`, and `pdf_urls`

#### Scenario: Item label is printed
- **WHEN** an exact product target and positive `item_id` are supplied
- **THEN** the action requests that item's label and includes the item ID, warnings, and PDF URLs in the response

#### Scenario: Printer reports warnings or browser PDFs
- **WHEN** the print request succeeds with warnings or PDF URLs
- **THEN** the action returns those values without treating nonfatal printer warnings as a failed action

### Requirement: Mutation synchronization and read-only actions
After every successful consume, add-item, snooze-item, or shopping-list mutation, the integration SHALL refresh summary and available shopping-list coordinators concurrently; resolution and label printing SHALL NOT trigger inventory refreshes.

#### Scenario: Inventory mutation completes
- **WHEN** consume, add-item, or snooze-item succeeds
- **THEN** summary and available shopping-list data are refreshed together before the action returns

#### Scenario: Shopping-list mutation completes
- **WHEN** add, remove, or toggle succeeds
- **THEN** summary and shopping-list data are refreshed together before the action returns

#### Scenario: Read-only action completes
- **WHEN** product resolution or label printing returns
- **THEN** no coordinator refresh is initiated and no inventory mutation endpoint is called by resolution

### Requirement: Action responses and failures
All six actions SHALL return their documented structured data when response data is requested, while validation failures MUST raise `ServiceValidationError` regardless of whether a response was requested.

#### Scenario: Mutation validation fails with response requested
- **WHEN** a caller requests response data but the target is missing, inexact, ambiguous, unavailable, or out of stock
- **THEN** the action raises `ServiceValidationError` and returns no structured success or error payload

#### Scenario: Server or transport operation fails
- **WHEN** authentication, connection, or another API operation fails
- **THEN** the action raises a Home Assistant error without exposing the API token or fabricating success data

#### Scenario: Caller does not request response data
- **WHEN** a successful action is invoked without `return_response`
- **THEN** the requested operation completes normally and no response payload is required by the caller

### Requirement: Action discovery and localization
The integration SHALL provide action and field names, descriptions, selectors, examples, exception translations, and distinct service icons so Developer Tools and Assist expose the actions clearly.

#### Scenario: Actions are inspected in Developer Tools
- **WHEN** a user opens an itemized action in Developer Tools
- **THEN** its fields show appropriate config-entry, text, integer, date, notes, limit, and shopping-list action selectors with localized guidance

#### Scenario: Action validation error is presented
- **WHEN** an action raises a translated validation failure
- **THEN** Home Assistant presents a clear reason and relevant safe placeholders without credentials or raw response payloads

### Requirement: Item due-date snoozing
The `itemized.snooze_item` action SHALL advance the due date by `days` (1 through 365, defaulting to 7) from today for an explicit `item_id`, the product's next in-stock item, or all overdue items of the targeted product when `all_overdue` is true, and SHALL return the updated product and item IDs.

#### Scenario: Specific or next item is snoozed
- **WHEN** `itemized.snooze_item` is called with an exact unambiguous product (or `product_id`), optional `item_id`, and `days: 7`
- **THEN** the action calls `PATCH /api/items/{id}` with `due_on_date` set to 7 days from today, refreshes coordinators, and returns `product_id`, `product_name`, `snoozed_item_ids`, `due_on_date`, and `updated_count`

#### Scenario: All overdue units of a product are snoozed
- **WHEN** `itemized.snooze_item` is called with `all_overdue: true` for a product having multiple overdue items
- **THEN** the action fetches overdue items for that product via `GET /api/items` and patches each overdue unit's `due_on_date` to today plus `days`, rejecting the call if no overdue units exist

#### Scenario: Out-of-stock target cannot be snoozed
- **WHEN** `itemized.snooze_item` targets a product with no in-stock items (or an `item_id` not in stock)
- **THEN** the action raises `ServiceValidationError` before calling `PATCH /api/items/{id}`
