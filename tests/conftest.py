"""Shared pytest fixtures and helpers for the Allen Brain MCP test suite."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    """Load a recorded JSON fixture by file name (with or without .json)."""
    if not name.endswith(".json"):
        name += ".json"
    return json.loads((FIXTURES_DIR / name).read_text())


@pytest.fixture
def structures_envelope() -> dict:
    """The small recorded Structure ontology envelope."""
    return load_fixture("structures_small")
