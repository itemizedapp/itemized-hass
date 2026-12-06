## MODIFIED Requirements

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

## ADDED Requirements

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
