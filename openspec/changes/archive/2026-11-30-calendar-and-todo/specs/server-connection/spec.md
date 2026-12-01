# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Read-only itemized API access`
- TO: `### Requirement: Itemized API access`

## MODIFIED Requirements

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

## ADDED Requirements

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
