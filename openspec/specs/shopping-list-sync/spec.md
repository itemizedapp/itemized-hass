# shopping-list-sync Specification

## Purpose

Keeps Home Assistant's todo list and itemized's shopping list in sync so users can see what is needed, check items off, add items by name, and remove items without leaving Home Assistant.

## Requirements

### Requirement: Shopping list todo availability
The integration SHALL expose one shopping-list todo entity per config entry when the server advertises `shopping_list.read`, and MUST NOT expose it otherwise. The entity MUST use a translated name, belong to the entry's shared itemized server device, and have a stable entry-prefixed unique ID.

#### Scenario: Server supports shopping-list reads
- **WHEN** a configured entry whose server advertises `shopping_list.read` is set up
- **THEN** exactly one shopping-list todo entity is registered for that entry with the translated shopping-list name and the shared server device

#### Scenario: Server does not support shopping-list reads
- **WHEN** a configured entry whose server does not advertise `shopping_list.read` is set up
- **THEN** no shopping-list todo entity or shopping-list coordinator is created for that entry

### Requirement: Capability-driven todo features
The todo entity SHALL advertise item creation, completion updates, and deletion only when the server advertises `shopping_list.add`, `shopping_list.check`, and `shopping_list.remove` respectively.

#### Scenario: All shopping-list capabilities are advertised
- **WHEN** the server advertises add, check, and remove capabilities
- **THEN** the todo entity advertises create, update, and delete features

#### Scenario: A capability is missing
- **WHEN** the server does not advertise one of the add, check, or remove capabilities
- **THEN** the corresponding create, update, or delete feature is not advertised while the remaining features continue to work

### Requirement: Shopping-list item representation
Each shopping-list entry SHALL become a todo item whose UID is the product identifier, whose summary is the product name, and whose status is completed when the entry is checked and needs action otherwise. Its description MUST concisely convey the reason and quantities when present, without exposing raw API payloads.

#### Scenario: Low-stock entry is represented
- **WHEN** a shopping-list entry has reason `low_stock` and a needed quantity
- **THEN** its todo item has the product name as summary, needs-action status when unchecked, and a description such as `Low stock · need 2`

#### Scenario: Manually pinned entry is represented
- **WHEN** a shopping-list entry has reason `manual` with pending quantity
- **THEN** its todo item has a description such as `Manual · 1 ready to put away`

#### Scenario: Checked entry is represented
- **WHEN** a shopping-list entry has `checked` set to true
- **THEN** its todo item status is completed

### Requirement: Item creation
Creating a todo item SHALL add the trimmed summary as a product name through the shopping-list API, including the configured default category and default location when options define them. A successful creation MUST refresh the shopping list and summary data.

#### Scenario: Existing product name is added
- **WHEN** a user creates a todo item whose name matches an existing product case-insensitively, with or without configured defaults
- **THEN** the server accepts the request and the refreshed todo list shows the resulting entry

#### Scenario: New product name is added with defaults
- **WHEN** a user creates a todo item for a new product name while default category and location options are configured
- **THEN** the integration sends those default identifiers with the trimmed name and the refreshed todo list shows the new entry

#### Scenario: New product name is added without defaults
- **WHEN** the server rejects a new product name with HTTP 422 because category or location is missing
- **THEN** the integration raises an actionable Home Assistant error directing the user to set Default Category and Default Location in the integration options

### Requirement: Completion updates
Updating a todo item SHALL check it when its status becomes completed and uncheck it when its status becomes needs action, using the idempotent shopping-list checked endpoint. Repeating the same status MUST succeed without changing other entries.

#### Scenario: Item is checked
- **WHEN** a user marks an unchecked todo item as completed
- **THEN** the integration sends `checked` true for that product and the refreshed todo item remains completed

#### Scenario: Item is unchecked
- **WHEN** a user marks a checked todo item as needing action
- **THEN** the integration sends `checked` false for that product and the refreshed todo item remains unchecked

#### Scenario: Same status is applied twice
- **WHEN** a user applies the current completion status to an item
- **THEN** the request succeeds and no other shopping-list entry changes

### Requirement: Unsupported item edits
Shopping-list products cannot be renamed through Home Assistant. An update that changes an item's summary MUST be rejected with a clear Home Assistant error, while description or due-date-only changes MUST be ignored without mutating the server.

#### Scenario: Summary edit is attempted
- **WHEN** a todo update changes an item's summary instead of only its completion status
- **THEN** the integration raises a Home Assistant error explaining that products must be renamed in itemized and leaves the server unchanged

#### Scenario: Description-only edit is attempted
- **WHEN** a todo update changes only an item's description or due date
- **THEN** the integration makes no shopping-list mutation and the item keeps its server-provided description

### Requirement: Item deletion
Deleting todo items SHALL request removal of each listed product UID. After a successful deletion the integration MUST refresh shopping-list and summary data so entries that remain on the list because of low stock are still visible.

#### Scenario: Manual entry is deleted
- **WHEN** a user deletes a todo item that is only manually pinned
- **THEN** the removal request succeeds and the refreshed todo list no longer contains that product

#### Scenario: Low-stock entry is deleted
- **WHEN** a user deletes a todo item that remains on the list because of low stock
- **THEN** the removal request clears the manual pin while the refreshed todo list still contains the low-stock product

#### Scenario: Multiple items are deleted
- **WHEN** a user deletes more than one todo item at once
- **THEN** the integration requests removal for every selected product and refreshes the displayed list once complete

### Requirement: Mutation synchronization
After every successful shopping-list mutation the integration SHALL refresh both the shopping-list data and the summary data so todo entries and summary count sensors reflect the same server state.

#### Scenario: Mutation completes
- **WHEN** a create, completion update, or deletion succeeds
- **THEN** the shopping-list todo entity and the summary count sensors update from freshly requested server data

### Requirement: Mutation failure reporting
When a shopping-list mutation fails because of rejected credentials, an unreachable server, or another API error, the integration SHALL raise a Home Assistant error without disclosing credentials, and MUST leave the existing todo entries unchanged.

#### Scenario: Mutation request fails
- **WHEN** a shopping-list create, update, or delete request is rejected or cannot reach the server
- **THEN** the todo action raises a Home Assistant error and the previously loaded shopping-list entries remain available

### Requirement: Real-time shopping-list event refresh
When the connected server supports `events.stream`, the shopping-list coordinator SHALL request a debounced refresh whenever `GET /api/events` emits a `shopping_list.changed` or `inventory.changed` event, while retaining scheduled polling as fallback.

#### Scenario: Shopping list updates immediately after UI edit
- **WHEN** a user checks off or adds an item in the itemized web UI and `GET /api/events` emits `shopping_list.changed`
- **THEN** the shopping-list coordinator refreshes `GET /api/shopping-list` immediately and updates `todo.itemized_shopping_list` without waiting for the polling interval
