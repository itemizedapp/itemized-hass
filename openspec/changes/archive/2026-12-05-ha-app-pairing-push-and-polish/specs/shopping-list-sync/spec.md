## ADDED Requirements

### Requirement: Real-time shopping-list event refresh
When the connected server supports `events.stream`, the shopping-list coordinator SHALL request a debounced refresh whenever `GET /api/events` emits a `shopping_list.changed` or `inventory.changed` event, while retaining scheduled polling as fallback.

#### Scenario: Shopping list updates immediately after UI edit
- **WHEN** a user checks off or adds an item in the itemized web UI and `GET /api/events` emits `shopping_list.changed`
- **THEN** the shopping-list coordinator refreshes `GET /api/shopping-list` immediately and updates `todo.itemized_shopping_list` without waiting for the polling interval
