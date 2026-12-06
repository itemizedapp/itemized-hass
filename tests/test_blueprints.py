"""Tests for the itemized integration-native automation blueprints."""

from __future__ import annotations

from pathlib import Path

import yaml

BLUEPRINTS_DIR = Path(__file__).parent.parent / "blueprints" / "automation" / "itemized"


class _BlueprintYamlLoader(yaml.SafeLoader):
    """YAML loader supporting Home Assistant !input tags."""


def _construct_input(loader: yaml.SafeLoader, node: yaml.Node) -> str:
    return f"!input {loader.construct_scalar(node)}"  # type: ignore[arg-type]


_BlueprintYamlLoader.add_constructor("!input", _construct_input)


def _load_blueprint(filename: str) -> tuple[str, dict]:
    path = BLUEPRINTS_DIR / filename
    assert path.is_file(), f"Missing blueprint: {path}"
    raw = path.read_text()
    parsed = yaml.load(raw, Loader=_BlueprintYamlLoader)
    assert isinstance(parsed, dict)
    return raw, parsed


def test_blueprints_contain_no_rest_commands_or_secrets() -> None:
    """Blueprints must use itemized integration entities/actions with zero secrets."""
    for filename in ("expiration_actions.yaml", "shopping_reminder.yaml"):
        raw, parsed = _load_blueprint(filename)
        assert parsed["blueprint"]["domain"] == "automation"
        assert "rest_command" not in raw
        assert "secrets.yaml" not in raw
        assert "itm_" not in raw


def test_expiration_actions_blueprint_structure_and_actions() -> None:
    """expiration_actions.yaml wires itemized sensors and consume/snooze actions."""
    raw, parsed = _load_blueprint("expiration_actions.yaml")
    inputs = parsed["blueprint"]["input"]

    assert set(inputs) == {
        "overdue_sensor",
        "due_soon_sensor",
        "notify_action",
        "notify_time",
        "snooze_days",
        "max_notifications",
        "app_path",
    }
    assert inputs["overdue_sensor"]["selector"] == {
        "entity": {"domain": "sensor", "integration": "itemized"}
    }
    assert inputs["due_soon_sensor"]["selector"] == {
        "entity": {"domain": "sensor", "integration": "itemized"}
    }
    assert inputs["snooze_days"]["default"] == 7
    assert inputs["max_notifications"]["default"] == 5
    assert inputs["app_path"]["default"] == "/app/local_itemized"

    assert "itemized.consume_item" in raw
    assert "itemized.snooze_item" in raw
    assert "all_overdue: true" in raw
    assert "product_id:" in raw
    assert "clear_notification" in raw
    assert "/products/{{ product.id }}" in raw


def test_shopping_reminder_blueprint_structure_and_fields() -> None:
    """shopping_reminder.yaml watches person/zone and reads the itemized sensor."""
    raw, parsed = _load_blueprint("shopping_reminder.yaml")
    inputs = parsed["blueprint"]["input"]

    assert set(inputs) == {
        "person",
        "zone",
        "shopping_list_sensor",
        "notify_action",
        "max_items",
        "app_path",
    }
    assert inputs["person"]["selector"] == {"entity": {"domain": "person"}}
    assert inputs["zone"]["selector"] == {"entity": {"domain": "zone"}}
    assert inputs["shopping_list_sensor"]["selector"] == {
        "entity": {"domain": "sensor", "integration": "itemized"}
    }
    assert inputs["max_items"]["default"] == 8
    assert inputs["app_path"]["default"] == "/app/local_itemized"

    triggers = parsed["triggers"]
    assert triggers[0]["trigger"] == "zone"
    assert triggers[0]["event"] == "enter"
    assert "state_attr(shopping_list_sensor, 'products')" in raw
    assert "remaining_count" in raw
    assert "more" in raw
    assert "{{ base_path }}/shopping" in raw
