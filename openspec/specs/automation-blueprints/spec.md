# automation-blueprints Specification

## Purpose

Provides importable, zero-YAML Home Assistant automation blueprints powered directly by `itemized-hass` sensors and native actions without requiring `rest_command` packages or manual token secrets.

## Requirements

### Requirement: Integration-native blueprint distribution
The repository SHALL ship two importable Home Assistant automation blueprints at `blueprints/automation/itemized/expiration_actions.yaml` and `blueprints/automation/itemized/shopping_reminder.yaml`, each declaring `blueprint.domain` as `automation` and requiring no `rest_command` YAML or `secrets.yaml` configuration.

#### Scenario: Blueprints require no REST commands or secrets
- **WHEN** a user imports `expiration_actions.yaml` or `shopping_reminder.yaml` from `itemized-hass`
- **THEN** the blueprint uses `itemized` integration sensors and actions exclusively and contains no `rest_command` calls or `itm_` secret placeholders

### Requirement: Native actionable expiration notifications blueprint
The `expiration_actions.yaml` blueprint SHALL read the configured itemized overdue and due-soon sensors daily at the chosen time, send up to `max_notifications` actionable Companion App notifications (prioritizing overdue products), and handle `Consumed` via `itemized.consume_item` and `Snooze` via `itemized.snooze_item`, clearing the notification afterward.

#### Scenario: Overdue notification snoozes or consumes all overdue units
- **WHEN** a user taps **Consumed** or **Snooze** on an overdue notification produced by `expiration_actions.yaml`
- **THEN** the blueprint invokes `itemized.consume_item` or `itemized.snooze_item` (with `all_overdue: true` for overdue notifications) using `product_id` and clears the tagged notification

#### Scenario: Notification tap-through links work with the local App or custom URL
- **WHEN** `expiration_actions.yaml` sends a product notification with an optional app path prefix (defaulting to `/app/local_itemized` or user-provided HA panel/server path)
- **THEN** the notification `url` opens `/products/<product_id>` beneath that configured path

### Requirement: Native store-zone shopping reminder blueprint
The `shopping_reminder.yaml` blueprint SHALL trigger when a selected person enters a selected store zone, read the itemized shopping-list sensor's count and `products` attribute, and send one notification capped at `max_items` names (with `and N more` when truncated) when the list is non-empty.

#### Scenario: Person enters store zone with non-empty shopping list
- **WHEN** the configured person enters the configured store zone while `sensor.itemized_shopping_list` has a positive count
- **THEN** the blueprint sends one notification listing up to `max_items` product names and linking to `<base_path>/shopping`
