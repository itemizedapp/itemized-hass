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

### Requirement: Read-only itemized API access
The integration SHALL provide authenticated asynchronous reads for integration metadata, summary data, categories, and locations without mutating server data.

#### Scenario: Integration data is requested
- **WHEN** the integration requests integrations, summary, categories, or locations
- **THEN** it sends the configured bearer token to the corresponding itemized API v1 endpoint and returns the parsed response data

#### Scenario: API read fails
- **WHEN** a read receives rejected credentials, a network failure, an incompatible integration response, or another non-2xx response
- **THEN** the integration raises the corresponding typed authentication, connection, compatibility, or general API error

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
