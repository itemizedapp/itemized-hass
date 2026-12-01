"""Shared constants and helpers for the itemized tests."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
BASE_URL = "https://itemized.example.com"
API_TOKEN = "itm_test_token_123"


def load_json_fixture(name: str) -> dict:
    """Load a JSON fixture by file name."""
    return json.loads((FIXTURES / name).read_text())


def mock_api_payloads() -> dict[str, dict]:
    """Return the standard API fixtures keyed by endpoint."""
    return {
        "/api/integrations": load_json_fixture("integrations.json"),
        "/api/summary": load_json_fixture("summary.json"),
        "/api/categories": load_json_fixture("categories.json"),
        "/api/locations": load_json_fixture("locations.json"),
        "/api/shopping-list": load_json_fixture("shopping_list.json"),
    }


def register_api_mocks(aioclient_mock, base_url: str = BASE_URL) -> None:
    """Register the standard itemized GET responses."""
    for path, payload in mock_api_payloads().items():
        aioclient_mock.get(f"{base_url}{path}", json=payload)
