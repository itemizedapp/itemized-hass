# summary-monitoring Specification

## Purpose

Keeps Home Assistant's view of itemized summary counts current and exposes that state through consistently identified server sensors.

## Requirements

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

### Requirement: Refresh failure handling
The integration SHALL distinguish revoked credentials from temporary polling failures and expose those conditions through Home Assistant's standard config-entry and coordinator behavior.

#### Scenario: Stored token is revoked
- **WHEN** a summary refresh receives HTTP 401 or 403
- **THEN** the integration marks authentication as failed and starts the reauthentication workflow

#### Scenario: Summary refresh is temporarily unsuccessful
- **WHEN** a summary refresh encounters a network failure, timeout, malformed response, or non-authentication API error
- **THEN** the integration marks the refresh unsuccessful while retaining the config entry for later retries

### Requirement: Itemized server device
All entities for a config entry SHALL belong to one device representing the itemized server, with `homeassistant://app/<addon_slug>` as `configuration_url` when paired with the local Home Assistant App (falling back to the normalized base URL otherwise) and the reported itemized application version as its software version.

#### Scenario: Server metadata is available
- **WHEN** setup has validated integration metadata containing an application version and no `addon_slug` is configured
- **THEN** the server device exposes that application version and links to the normalized itemized base URL

#### Scenario: Entry is paired with the local Home Assistant App
- **WHEN** an entry has `addon_slug` set (for example `727c692a_itemized`)
- **THEN** the server device sets `configuration_url` to `homeassistant://app/727c692a_itemized` so clicking **Visit** opens the Itemized sidebar panel instead of an internal Docker hostname

### Requirement: Sensor identity and naming
Each summary sensor SHALL have a translated entity name, measurement state semantics, and a stable unique ID prefixed by its config entry ID.

#### Scenario: Sensors are registered
- **WHEN** the sensor platform is set up for a config entry
- **THEN** it registers four distinctly identified sensors whose names come from integration translations and whose state class is measurement

### Requirement: Summary count sensors
The integration SHALL expose due-soon, overdue, shopping-list, and in-stock-item sensors whose states are the corresponding numeric values from the summary counts.

#### Scenario: Due-soon count is reported
- **WHEN** summary data contains `counts.due_soon`
- **THEN** the due-soon sensor state equals that count

#### Scenario: Overdue count is reported
- **WHEN** summary data contains `counts.overdue`
- **THEN** the overdue sensor state equals that count

#### Scenario: Shopping-list count is reported
- **WHEN** summary data contains `counts.shopping_list`
- **THEN** the shopping-list sensor state equals that count

#### Scenario: In-stock-item count is reported
- **WHEN** summary data contains `counts.in_stock_items`
- **THEN** the in-stock-item sensor state equals that count

### Requirement: Summary product attributes
The due-soon, overdue, and shopping-list sensors SHALL expose a `products` attribute containing the corresponding summary product list without including unrelated API response data.

#### Scenario: Expiration product attributes are reported
- **WHEN** due-soon or overdue summary products are available
- **THEN** the corresponding sensor exposes each product's lightweight `id`, `name`, `next_due_on_date`, and `next_item_id` fields

#### Scenario: Shopping-list product attributes are reported
- **WHEN** shopping-list summary products are available
- **THEN** the shopping-list sensor exposes lightweight product entries based on the returned summary products

#### Scenario: In-stock sensor has no product list
- **WHEN** the in-stock-item sensor renders its state
- **THEN** it exposes the count without a summary `products` attribute

### Requirement: Config entry lifecycle
The integration SHALL keep its client and coordinator in typed config-entry runtime data and MUST release entry-specific runtime resources when the entry is unloaded.

#### Scenario: Entry is unloaded
- **WHEN** Home Assistant unloads a configured itemized entry
- **THEN** its sensor platform is removed and its runtime data no longer retains the entry's client or coordinator
