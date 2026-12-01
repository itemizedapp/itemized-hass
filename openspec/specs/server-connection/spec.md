# server-connection Specification

## Purpose

Establishes a secure, validated, and maintainable connection between one Home Assistant config entry and one self-hosted itemized server.

## Requirements

### Requirement: Server connection setup
The integration SHALL collect a server base URL, an `itm_...` personal API token, and an SSL verification choice. The token input MUST be masked, and SSL verification MUST default to enabled.

#### Scenario: User opens the setup form
- **WHEN** a user starts adding the itemized integration
- **THEN** the integration requests the base URL, masked API token, and SSL verification choice with verification enabled by default

#### Scenario: User submits an invalid base URL
- **WHEN** a user submits an empty base URL or one whose scheme is not HTTP or HTTPS
- **THEN** the integration rejects the input without creating a config entry

### Requirement: Server URL normalization
The integration SHALL trim surrounding whitespace and trailing slashes from the base URL and use the normalized HTTP(S) URL consistently for API requests and server identity.

#### Scenario: Base URL contains trailing slashes
- **WHEN** a user submits a valid server URL with surrounding whitespace or one or more trailing slashes
- **THEN** the integration stores and uses the normalized URL without those whitespace characters or trailing slashes

### Requirement: Connection and compatibility validation
Before creating an entry, the integration SHALL authenticate to `GET /api/integrations` with the supplied bearer token and require API version `1` plus the capabilities needed for summary monitoring.

#### Scenario: Server is valid and compatible
- **WHEN** the server accepts the token and reports API version `1` and all required summary capabilities
- **THEN** the integration creates a config entry for the normalized server URL

#### Scenario: Server reports an unsupported API version
- **WHEN** the server responds successfully but reports an API version other than `1`
- **THEN** the integration reports `incompatible_version` and does not create a config entry

#### Scenario: Server omits a required capability
- **WHEN** the server responds successfully but omits a capability required for summary monitoring
- **THEN** the integration reports `incompatible_version` and does not create a config entry

### Requirement: Setup error reporting
The integration SHALL distinguish rejected credentials, unreachable servers, incompatible servers, and other unsuccessful API responses during connection validation.

#### Scenario: Credentials are rejected
- **WHEN** connection validation receives HTTP 401 or 403
- **THEN** the integration reports `invalid_auth` and allows the user to retry

#### Scenario: Server cannot be reached
- **WHEN** connection validation encounters a network failure or timeout
- **THEN** the integration reports `cannot_connect` and allows the user to retry

#### Scenario: Server returns another unsuccessful response
- **WHEN** connection validation receives a non-2xx response other than 401 or 403
- **THEN** the integration reports an API failure without creating a config entry

### Requirement: Duplicate server prevention
The integration SHALL use the normalized base URL as the config entry's unique server identity and MUST prevent multiple entries for the same server.

#### Scenario: User adds an already configured server
- **WHEN** a submitted base URL normalizes to the unique identity of an existing config entry
- **THEN** the integration aborts setup as already configured and preserves the existing entry

### Requirement: Itemized API access
The integration SHALL provide authenticated asynchronous reads for integration metadata, summary data, categories, locations, in-stock expiration items, and the shopping list. Read operations MUST NOT mutate server data.

#### Scenario: Integration data is requested
- **WHEN** the integration requests integrations, summary, categories, locations, expiration items, or the shopping list
- **THEN** it sends the configured bearer token to the corresponding itemized API v1 endpoint and returns the parsed response data

#### Scenario: Expiration items are requested
- **WHEN** the integration requests in-stock items with optional `due_after` and `due_before` dates
- **THEN** it sends those dates as inclusive bounds and returns the matching item records

#### Scenario: API read fails
- **WHEN** a read receives rejected credentials, a network failure, an incompatible integration response, or another non-2xx response
- **THEN** the integration raises the corresponding typed authentication, connection, compatibility, or general API error

### Requirement: Shopping-list mutation access
The integration SHALL provide authenticated shopping-list operations to set checked state, add a product by name with optional default category and location identifiers, and remove a product. Setting checked state MUST be idempotent.

#### Scenario: Checked state is set
- **WHEN** the integration sets a shopping-list entry to checked or unchecked
- **THEN** it sends the requested checked value for that product and the server returns the updated entry

#### Scenario: Product is added by name
- **WHEN** the integration adds a product by name with optional default category and location identifiers
- **THEN** it sends the trimmed name plus any supplied identifiers and the server returns the added entry

#### Scenario: Product is removed
- **WHEN** the integration removes a product from the shopping list
- **THEN** the server clears the manual pin and pending row and reports whether the product is still on the list and why

### Requirement: Validation error reporting
The integration SHALL distinguish HTTP 422 shopping-list validation failures from other API errors and MUST preserve the server-provided error message so callers can present actionable guidance.

#### Scenario: Mutation is rejected as invalid
- **WHEN** a shopping-list mutation receives HTTP 422 with an `error` message
- **THEN** the integration raises a validation error that carries that message and remains distinguishable from authentication, connection, and general API errors

#### Scenario: Mutation fails for another reason
- **WHEN** a shopping-list mutation receives rejected credentials, a network failure, or another non-2xx response
- **THEN** the integration raises the corresponding authentication, connection, or general API error without turning it into a validation error

### Requirement: Polling options
The integration SHALL provide a polling interval option in seconds, defaulting to 300 with an allowed range of 30 through 3600, and SHALL apply changed options by reloading the config entry.

#### Scenario: User saves a valid polling interval
- **WHEN** a user saves a polling interval from 30 through 3600 seconds
- **THEN** the integration stores the value and reloads the entry so subsequent polling uses it

#### Scenario: Options form uses existing defaults
- **WHEN** a user opens the options form without a previously saved polling interval
- **THEN** the integration displays 300 seconds as the polling interval

### Requirement: Default category and location options
The integration SHALL offer optional default category and location selections populated from `GET /api/categories` and `GET /api/locations`, storing their IDs for later add-by-name functionality.

#### Scenario: Category and location metadata is available
- **WHEN** a user opens options and both metadata reads succeed
- **THEN** the integration displays selectable category and location names and retains any previously saved defaults

#### Scenario: User clears or saves defaults
- **WHEN** a user saves options with a category or location selected or left unselected
- **THEN** the integration stores or omits the corresponding default ID without contacting any mutation endpoint

### Requirement: Reauthentication
When stored credentials are rejected, the integration SHALL start reauthentication and allow the user to replace only the API token while preserving the server entry and its entities.

#### Scenario: Replacement token is valid
- **WHEN** a user submits a new token that passes validation against the existing server URL and SSL setting
- **THEN** the integration updates the entry, reloads it, and completes reauthentication without changing its unique identity

#### Scenario: Replacement token is rejected
- **WHEN** reauthentication receives HTTP 401 or 403 for the replacement token
- **THEN** the integration reports `invalid_auth` and keeps the existing entry available for another attempt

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
