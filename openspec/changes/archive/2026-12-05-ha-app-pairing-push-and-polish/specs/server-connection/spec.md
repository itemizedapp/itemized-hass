## MODIFIED Requirements

### Requirement: Reauthentication
When stored credentials are rejected, the integration SHALL start reauthentication and allow the user to replace the API token via browser pairing (when supported by the server) or manual token entry while preserving the server entry and its entities, linking App-paired entries to the Home Assistant App panel rather than an internal Docker hostname.

#### Scenario: Replacement token is valid
- **WHEN** a user submits a new token (via browser pairing or manual entry) that passes validation against the existing server URL and SSL setting
- **THEN** the integration updates the entry, reloads it, and completes reauthentication without changing its unique identity

#### Scenario: Replacement token is rejected
- **WHEN** reauthentication receives HTTP 401 or 403 for a manually submitted token
- **THEN** the integration reports `invalid_auth` and keeps the existing entry available for another attempt

## ADDED Requirements

### Requirement: Local Home Assistant App auto-detection
When running on Home Assistant OS or Supervised, the config flow SHALL inspect installed Supervisor apps for the Itemized App (`itemizedapp/itemized` or `*_itemized` slug) and offer a one-click local App connection option derived from its internal hostname and ingress port, alongside manual external server entry.

#### Scenario: Running Itemized App is detected on setup
- **WHEN** the user starts adding the integration on a Supervised host where the Itemized App is installed and running
- **THEN** the config flow offers **Connect to local Itemized App** targeting `http://<hostname>:<ingress_port>` with SSL verification disabled and stores `addon_slug` on the resulting config entry

#### Scenario: Installed Itemized App is stopped
- **WHEN** the user selects the detected local Itemized App while its Supervisor state is not `started`
- **THEN** the config flow reports an actionable stopped-App error without attempting a failing HTTP connection

#### Scenario: No Supervisor or App is absent
- **WHEN** Home Assistant is not Supervised or no Itemized App is installed
- **THEN** the config flow proceeds directly to the external server setup form without extra menu steps

### Requirement: Ingress and panel URL guardrail
When a user enters a manual server URL containing `/api/hassio_ingress/` or `/app/`, the config flow SHALL reject it with an explicit error explaining that Ingress and panel URLs cannot be used for API access.

#### Scenario: User pastes a Home Assistant Ingress or app-panel URL
- **WHEN** a user submits `https://ha.example.com/api/hassio_ingress/abc123` or `https://ha.example.com/app/727c692a_itemized`
- **THEN** the config flow rejects the input with `ingress_url_not_supported` before making any network request

### Requirement: Browser-mediated pairing setup with manual fallback
After selecting the local App or entering a server URL, the config flow SHALL attempt `POST /api/auth/pairing`; when supported, it SHALL display the verification code and a direct approval link (`/app/<addon_slug>/pair/<code>` for the local App, or `<base_url>/pair/<code>` otherwise) while polling `POST /api/auth/pairing/poll`, and SHALL fall back to the manual `itm_...` token form if pairing is unavailable or declined.

#### Scenario: User completes browser pairing for the local App
- **WHEN** the user selects the local Itemized App, `POST /api/auth/pairing` succeeds, and the user approves code `ABCD-1234` at `/app/<addon_slug>/pair/ABCD-1234`
- **THEN** polling receives the `itm_...` token, validates `GET /api/integrations`, and creates the config entry with no manual token copy-paste

#### Scenario: Server does not support pairing or pairing is disabled
- **WHEN** `POST /api/auth/pairing` returns HTTP 404 or HTTP 403
- **THEN** the config flow automatically falls back to the manual API token form without failing setup

#### Scenario: User denies or pairing expires
- **WHEN** the pairing request is denied or times out before approval
- **THEN** the config flow surfaces an actionable error and lets the user retry pairing or switch to manual token entry

### Requirement: Non-destructive entry reconfiguration
The integration SHALL provide a `reconfigure` config-flow step that allows migrating a config entry between a manual server URL and the detected local Itemized App (updating `url`, `verify_ssl`, and `addon_slug`) while preserving the entry ID and all entities.

#### Scenario: User migrates an existing entry to the local App
- **WHEN** a user runs **Reconfigure** on an existing itemized entry, selects the local Itemized App (or enters a new URL), and validation succeeds
- **THEN** the integration updates `url`, `verify_ssl`, `addon_slug`, and the entry unique ID (if not conflicting) and reloads the entry without deleting entities

### Requirement: Redacted integration diagnostics
The integration SHALL provide config-entry diagnostics that return entry configuration, options, integration metadata, coordinator health, and event-stream connection state with the `api_token` redacted.

#### Scenario: Diagnostics download redacts credentials
- **WHEN** a user downloads diagnostics for an itemized config entry
- **THEN** `api_token` is replaced with `**REDACTED**` while server URL, `addon_slug`, capabilities, and coordinator status are included

### Requirement: Item due-date update API access
The integration SHALL provide authenticated asynchronous item due-date updates through `PATCH /api/items/{id}` with `{"due_on_date": "<YYYY-MM-DD>"}`, distinguishing validation, auth, connection, and not-found errors.

#### Scenario: Item due date is updated
- **WHEN** the integration updates an item's due date
- **THEN** it sends `PATCH /api/items/{id}` with the target ISO date and parses the updated item record

### Requirement: Server-Sent Events invalidation subscription
When `GET /api/integrations` advertises `events.stream: true`, the integration SHALL maintain a background `GET /api/events` SSE client that reconnects with bounded exponential backoff, triggers reauthentication on HTTP 401/403, and stops cleanly on unload.

#### Scenario: Server advertises event streaming
- **WHEN** an entry is set up against a server reporting `capabilities["events.stream"] == true`
- **THEN** the integration opens an authenticated `GET /api/events` stream in the background and tears it down when the config entry unloads
