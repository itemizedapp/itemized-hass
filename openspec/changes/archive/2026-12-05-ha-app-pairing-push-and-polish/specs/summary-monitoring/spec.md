## MODIFIED Requirements

### Requirement: Summary polling
The integration SHALL retrieve `GET /api/summary` after setup and at the configured polling interval, and SHALL trigger an immediate debounced summary refresh whenever `GET /api/events` delivers an `inventory.changed` or `shopping_list.changed` signal, retaining integration metadata obtained during setup for server identification.

#### Scenario: Initial refresh succeeds
- **WHEN** a configured entry is set up and the summary request succeeds
- **THEN** the integration makes the parsed counts and product lists available to its sensors

#### Scenario: Scheduled refresh succeeds
- **WHEN** the configured polling interval elapses
- **THEN** the integration requests current summary data and updates all summary sensors from the same result

#### Scenario: Real-time SSE signal triggers summary refresh
- **WHEN** the background `GET /api/events` listener receives an `inventory.changed` or `shopping_list.changed` event
- **THEN** the integration requests an immediate summary refresh without waiting for the next scheduled polling interval

### Requirement: Itemized server device
All entities for a config entry SHALL belong to one device representing the itemized server, with `homeassistant://app/<addon_slug>` as `configuration_url` when paired with the local Home Assistant App (falling back to the normalized base URL otherwise) and the reported itemized application version as its software version.

#### Scenario: Server metadata is available
- **WHEN** setup has validated integration metadata containing an application version and no `addon_slug` is configured
- **THEN** the server device exposes that application version and links to the normalized itemized base URL

#### Scenario: Entry is paired with the local Home Assistant App
- **WHEN** an entry has `addon_slug` set (for example `727c692a_itemized`)
- **THEN** the server device sets `configuration_url` to `homeassistant://app/727c692a_itemized` so clicking **Visit** opens the Itemized sidebar panel instead of an internal Docker hostname
