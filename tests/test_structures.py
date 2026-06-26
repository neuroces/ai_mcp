"""Tests for the structure name/acronym resolver (structures.py)."""

from __future__ import annotations

import pytest
import respx

from allen_mcp.models import Structure
from allen_mcp.rma import DEFAULT_BASE_URL, RMAClient
from allen_mcp.structures import StructureNotFoundError, StructureResolver


@pytest.fixture
def resolver(structures_envelope: dict):
    """A resolver backed by the small recorded ontology fixture."""
    with respx.mock:
        route = respx.get(DEFAULT_BASE_URL).respond(json=structures_envelope)
        client = RMAClient(min_request_interval=0)
        res = StructureResolver(client)
        res.load()
        yield res, route


def test_resolve_by_acronym(resolver) -> None:
    res, _ = resolver
    match = res.resolve("VISp")
    assert match.structure.id == 385
    assert match.match_type == "acronym"


def test_resolve_acronym_is_case_insensitive(resolver) -> None:
    res, _ = resolver
    assert res.resolve("visp").structure.id == 385


def test_resolve_by_full_name(resolver) -> None:
    res, _ = resolver
    match = res.resolve("Primary visual area")
    assert match.structure.id == 385
    assert match.match_type == "name"


def test_resolve_by_numeric_id(resolver) -> None:
    res, _ = resolver
    match = res.resolve("385")
    assert match.structure.acronym == "VISp"
    assert match.match_type == "id"


def test_resolve_fuzzy_substring(resolver) -> None:
    res, _ = resolver
    match = res.resolve("primary visual")
    assert match.structure.id == 385
    assert match.match_type == "fuzzy"


def test_resolve_id_convenience(resolver) -> None:
    res, _ = resolver
    assert res.resolve_id("HPF") == 1089


def test_unknown_structure_raises_with_suggestions(resolver) -> None:
    res, _ = resolver
    with pytest.raises(StructureNotFoundError) as excinfo:
        res.resolve("hippocampusss")
    assert excinfo.value.suggestions  # close names offered


def test_ontology_loaded_once(resolver) -> None:
    res, route = resolver
    res.resolve("VISp")
    res.resolve("HIP")
    res.load()  # already loaded; should not re-fetch
    assert route.call_count == 1


def test_structure_ancestor_ids() -> None:
    structure = Structure(
        id=385, acronym="VISp", name="Primary visual area",
        structure_id_path="/997/8/567/688/695/315/669/385/",
    )
    assert structure.ancestor_ids == [997, 8, 567, 688, 695, 315, 669, 385]
