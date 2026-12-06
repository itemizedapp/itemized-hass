"""Metadata tests for itemized action discovery and localization."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

from custom_components.itemized.services import SERVICES

COMPONENT = Path(__file__).parent.parent / "custom_components" / "itemized"
ACTION_NAMES = set(SERVICES)


def _load_json(name: str) -> dict:
    return json.loads((COMPONENT / name).read_text())


def _load_services() -> dict:
    return yaml.safe_load((COMPONENT / "services.yaml").read_text())


def test_services_yaml_valid_and_complete() -> None:
    """services.yaml defines every action and field."""
    services = _load_services()

    assert set(services) == ACTION_NAMES
    for action, definition in services.items():
        assert definition["name"]
        assert definition["description"]
        # Response support is declared on registration and derived by hassfest.
        assert "response" not in definition
        assert definition["fields"]["config_entry_id"]["selector"] == {
            "config_entry": {"integration": "itemized"}
        }
        for field in ("name", "product_id"):
            if action != "resolve_product":
                assert field in definition["fields"]
                assert definition["fields"][field]["required"] is False


def test_services_yaml_selectors_and_defaults() -> None:
    """Selectors and defaults match the service schemas."""
    services = _load_services()

    resolve = services["resolve_product"]["fields"]
    assert resolve["query"]["required"] is True
    assert resolve["limit"]["default"] == 10
    assert resolve["limit"]["selector"]["number"] == {
        "min": 1,
        "max": 50,
        "mode": "box",
    }

    add = services["add_item"]["fields"]
    assert add["quantity"]["default"] == 1
    assert add["quantity"]["selector"]["number"]["min"] == 1
    assert add["quantity"]["selector"]["number"]["max"] == 500
    assert add["location_id"]["selector"]["number"]["min"] == 1
    assert "date" in add["due_on_date"]["selector"]
    assert add["notes"]["selector"] == {"text": {"multiline": True}}

    shopping = services["toggle_shopping_list"]["fields"]
    assert shopping["action"]["default"] == "toggle"
    assert shopping["action"]["selector"] == {
        "select": {"options": ["add", "remove", "toggle"]}
    }

    for action in ("consume_item", "print_label", "snooze_item"):
        assert services[action]["fields"]["item_id"]["selector"]["number"]["min"] == 1

    snooze = services["snooze_item"]["fields"]
    assert snooze["days"]["default"] == 7
    assert snooze["days"]["selector"]["number"] == {
        "min": 1,
        "max": 365,
        "mode": "box",
    }
    assert snooze["all_overdue"]["default"] is False
    assert snooze["all_overdue"]["selector"] == {"boolean": None}


def test_strings_and_english_translation_parity() -> None:
    """Both localization files expose matching action and exception keys."""
    strings = _load_json("strings.json")
    english = _load_json("translations/en.json")

    assert strings == english
    assert set(strings["services"]) == ACTION_NAMES
    services = _load_services()
    for action, definition in services.items():
        translated = strings["services"][action]
        assert set(translated["fields"]) == set(definition["fields"])
        assert translated["name"] == definition["name"]
        assert translated["description"] == definition["description"]

    assert strings["exceptions"]
    for value in strings["exceptions"].values():
        assert value["message"]


def test_exception_translation_placeholders() -> None:
    """Exception messages use only supported safe placeholders."""
    exceptions = _load_json("strings.json")["exceptions"]
    allowed = {"capability", "name", "error"}
    expected = {
        "capability_unavailable": {"capability"},
        "no_match": {"name"},
        "not_exact": {"name"},
        "ambiguous": {"name"},
        "out_of_stock": {"name"},
        "no_overdue_items": {"name"},
        "api_validation_error": {"error"},
        "shopping_list_defaults_required": {"name", "error"},
    }

    for key, value in exceptions.items():
        placeholders = set(re.findall(r"{(\w+)}", value["message"]))
        assert placeholders <= allowed
        assert placeholders == expected.get(key, set())


def test_icons_use_service_key_and_are_distinct() -> None:
    """Action icons use the service metadata shape and distinct icons."""
    icons = _load_json("icons.json")

    assert set(icons["services"]) == ACTION_NAMES
    values = []
    for definition in icons["services"].values():
        assert set(definition) == {"service"}
        assert definition["service"].startswith("mdi:")
        values.append(definition["service"])
    assert len(set(values)) == len(values)


def test_services_yaml_is_packaged() -> None:
    """services.yaml is included in package data."""
    pyproject = tomllib.loads((COMPONENT.parent.parent / "pyproject.toml").read_text())

    package_data = pyproject["tool"]["setuptools"]["package-data"][
        "custom_components.itemized"
    ]
    assert "services.yaml" in package_data


def test_hacs_default_and_manifest_metadata() -> None:
    """Repository contains valid HACS Default metadata, manifest, and brand icons."""
    root = COMPONENT.parent.parent
    hacs = json.loads((root / "hacs.json").read_text())
    manifest = json.loads((COMPONENT / "manifest.json").read_text())

    assert hacs["name"] == "Itemized"
    assert hacs["render_readme"] is True
    assert hacs["homeassistant"]
    assert manifest["domain"] == "itemized"
    assert manifest["name"] == "Itemized"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "local_push"
    assert manifest["documentation"]
    assert manifest["issue_tracker"]
    assert manifest["codeowners"]
    assert (COMPONENT / "brand" / "icon.png").is_file()
    assert (COMPONENT / "brand" / "icon@2x.png").is_file()
    assert (root / "README.md").is_file()
    assert (root / "LICENSE").is_file()
