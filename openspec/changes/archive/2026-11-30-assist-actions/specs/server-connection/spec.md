# Spec Delta

## ADDED Requirements

### Requirement: Product resolution API access
The integration SHALL provide authenticated asynchronous product-name resolution through `GET /api/resolve`, with a default limit of 10 and support for limits 1 through 50, and MUST treat the operation as read-only.

#### Scenario: Product name is resolved
- **WHEN** the integration resolves a query with a default or explicit valid limit
- **THEN** it URL-encodes `q` and `limit`, returns the query, exact-match and ambiguity flags, and parses every documented candidate field

#### Scenario: Resolution has no matches
- **WHEN** the server returns an empty candidates array
- **THEN** the integration returns a result with `exact_match: false`, `ambiguous: false`, and no candidates

#### Scenario: Resolution request is invalid
- **WHEN** the server returns HTTP 400 for a blank query, punctuation-only query, or invalid limit
- **THEN** the integration raises an API error and performs no mutation

#### Scenario: Resolution payload is malformed
- **WHEN** a required resolution flag or candidate field has an invalid type or shape
- **THEN** the integration raises an API error instead of returning a partially trusted match

### Requirement: Direct product lookup API access
The integration SHALL provide authenticated asynchronous direct product lookup through `GET /api/products/{id}`, returning exact product state and the first next-due unconsumed item identity without requiring name resolution.

#### Scenario: Product has unconsumed items
- **WHEN** a product lookup returns product details and unconsumed items ordered by due date and item ID
- **THEN** the integration returns the product name, stock and shopping-list state, and the first item ID as the next item to consume

#### Scenario: Product is out of stock
- **WHEN** a product lookup returns no unconsumed items
- **THEN** the integration returns zero stock and no next item ID

#### Scenario: Product is not found
- **WHEN** direct lookup receives HTTP 404
- **THEN** the integration raises a typed not-found API error that callers can distinguish from authentication, connection, validation, and other API failures

### Requirement: Inventory item mutation API access
The integration SHALL provide authenticated asynchronous consumption through `POST /api/items/{id}/consume` and creation through `POST /api/items`, including quantity, location, purchase/due dates, and notes supported by API v1.

#### Scenario: Specific item is consumed
- **WHEN** the integration consumes an item ID
- **THEN** it sends a bodyless POST to that item's consume endpoint and parses the updated item plus the server's already-consumed flag

#### Scenario: Already consumed item is returned
- **WHEN** the consume endpoint reports `already_consumed: true`
- **THEN** the integration preserves that fact so callers do not treat the request as a second consumption

#### Scenario: Inventory items are created
- **WHEN** the integration creates stock for a product
- **THEN** it sends `product_id`, `quantity`, and only supplied optional location, purchase-date, due-date, and notes fields, then parses all created item IDs

#### Scenario: Item creation is rejected
- **WHEN** item creation receives HTTP 422 with an `error` message
- **THEN** the integration raises its typed validation error with the server-provided message

### Requirement: Label printing API access
The integration SHALL provide authenticated asynchronous product and item label printing through `POST /api/products/{id}/print-label` and `POST /api/items/{id}/print-label`, returning nonfatal warnings and PDF URLs without changing inventory.

#### Scenario: Product label is printed
- **WHEN** the integration requests a product label
- **THEN** it sends a bodyless POST to the product print-label endpoint and parses `ok`, `print_warnings`, and `pdf_urls`

#### Scenario: Item label is printed
- **WHEN** the integration requests an item label
- **THEN** it sends a bodyless POST to the item print-label endpoint and parses the same result fields

#### Scenario: Printer response has no warnings or URLs
- **WHEN** the server returns null or empty warning and PDF collections
- **THEN** the integration normalizes them to empty immutable collections for callers

### Requirement: Shopping-list product ID mutation access
The integration SHALL support pinning an existing product through `POST /api/shopping-list` with exactly `product_id`, and SHALL expose both `still_on_list` and `reason` from shopping-list removal responses.

#### Scenario: Existing product is pinned by ID
- **WHEN** the integration pins a resolved or directly looked-up product
- **THEN** it sends only the product ID in the mutation body and parses the returned shopping-list item

#### Scenario: Removal leaves low-stock membership
- **WHEN** a removal response reports `still_on_list: true` and `reason: low_stock`
- **THEN** the integration returns both values to the caller

#### Scenario: Removal clears membership
- **WHEN** a removal response reports `still_on_list: false` and a null reason
- **THEN** the integration returns both values to the caller
