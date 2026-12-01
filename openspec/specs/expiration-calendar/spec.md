# expiration-calendar Specification

## Purpose

Presents itemized expiration dates as a Home Assistant calendar so users can see and plan around upcoming due dates without querying the server directly.

## Requirements

### Requirement: Expiration calendar availability
The integration SHALL expose one expiration calendar entity per config entry when the server advertises the `items.list` capability, and MUST NOT expose it otherwise. The entity MUST use a translated name, belong to the entry's shared itemized server device, and have a stable entry-prefixed unique ID.

#### Scenario: Server supports item listing
- **WHEN** a configured entry whose server advertises `items.list` is set up
- **THEN** exactly one expiration calendar entity is registered for that entry with the translated expiration name and the shared server device

#### Scenario: Server does not support item listing
- **WHEN** a configured entry whose server does not advertise `items.list` is set up
- **THEN** no expiration calendar entity is registered for that entry

### Requirement: Next expiration event
The calendar `event` property SHALL report the all-day event for the earliest `next_due_on_date` among the summary coordinator's cached due-soon and overdue products, without performing an additional HTTP request. It MUST report no event when none of those products has a due date.

#### Scenario: Cached products include due dates
- **WHEN** the cached summary contains due-soon or overdue products with `next_due_on_date` values
- **THEN** the calendar reports the earliest of those dates as an all-day event with the product name as its summary

#### Scenario: Cached products have no due dates
- **WHEN** the cached summary contains no due-soon or overdue product with a due date
- **THEN** the calendar reports no current event

### Requirement: Expiration event retrieval
`async_get_events` SHALL query in-stock items whose due dates fall within the requested range using inclusive `due_after` and `due_before` date bounds, and SHALL convert every returned item that has a `due_on_date` into an all-day calendar event. Items without a due date MUST be omitted.

#### Scenario: Requested range contains due items
- **WHEN** Home Assistant requests events for a date range and the server returns in-stock items with due dates inside that range
- **THEN** the integration requests only `status=in_stock` items with the range start and end as inclusive due-date bounds and returns one event per item that has a due date

#### Scenario: Requested range contains no due items
- **WHEN** the server returns no in-stock items with due dates for the requested range
- **THEN** the calendar returns an empty event list

### Requirement: All-day event content
Each expiration event SHALL use the item's due date as its inclusive start and the following date as its exclusive end. Its summary MUST be the product name, and its location and description MUST identify the stored location and due/status context when that information is available.

#### Scenario: Item with a due date becomes an all-day event
- **WHEN** an item has `due_on_date` equal to a calendar date
- **THEN** the event starts on that date and ends on the next date, is flagged as all-day, and uses the product name as its summary

#### Scenario: Item has a stored location
- **WHEN** an item includes a location name
- **THEN** the event location is that name and its description includes the location and due context

### Requirement: Calendar retrieval failure reporting
When retrieving events fails because of rejected credentials, an unreachable server, or another API error, the integration SHALL raise a Home Assistant error that does not expose the API token.

#### Scenario: Event retrieval fails
- **WHEN** the item listing request is rejected, cannot connect, or returns an invalid or unsuccessful response
- **THEN** the calendar raises a Home Assistant error describing the failure without disclosing credentials
