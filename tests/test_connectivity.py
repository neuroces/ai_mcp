"""Tests for search_connectivity, using recorded RMA fixtures via respx."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from allen_mcp.rma import DEFAULT_BASE_URL, RMAClient
from allen_mcp.structures import StructureResolver
from allen_mcp.tools import connectivity
from allen_mcp.tools.connectivity import NoConnectivityError, search_connectivity
from conftest import load_fixture


def _criteria_of(request: httpx.Request) -> str:
    return parse_qs(urlparse(str(request.url)).query)["criteria"][0]


@pytest.fixture(autouse=True)
def _reset_summary_cache():
    connectivity._summary_structure_ids = None
    yield
    connectivity._summary_structure_ids = None


@pytest.fixture
def conn_api():
    """Mock RMA, dispatching connectivity service + models to recorded fixtures."""
    service = load_fixture("conn_service_visp")
    union = load_fixture("projection_unionize_visp")
    summary = load_fixture("summary_structures_small")
    structures = load_fixture("structures_small")

    def handler(request: httpx.Request) -> httpx.Response:
        criteria = _criteria_of(request)
        if criteria.startswith("service::mouse_connectivity_injection_structure"):
            return httpx.Response(200, json=service)
        if criteria.startswith("model::ProjectionStructureUnionize"):
            return httpx.Response(200, json=union)
        if criteria.startswith("model::Structure"):
            # The summary-set load filters by structure_sets; the resolver by graph_id.
            return httpx.Response(200, json=summary if "structure_sets" in criteria else structures)
        raise AssertionError(f"unexpected criteria {criteria!r}")

    with respx.mock:
        route = respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
        client = RMAClient(min_request_interval=0)
        resolver = StructureResolver(RMAClient(min_request_interval=0))
        yield route, client, resolver


def test_resolves_injection_structure(conn_api) -> None:
    _, client, resolver = conn_api
    result = search_connectivity("VISp", client=client, resolver=resolver)
    assert result.injection_structure.id == 385
    assert result.injection_structure.acronym == "VISp"


def test_ranks_targets_by_projection_volume(conn_api) -> None:
    _, client, resolver = conn_api
    result = search_connectivity("VISp", top_n=10, client=client, resolver=resolver)
    npvs = [t.normalized_projection_volume or 0.0 for t in result.top_targets]
    assert npvs == sorted(npvs, reverse=True)
    assert result.top_targets[0].acronym == "CP"


def test_excludes_coarse_structures_via_summary_set(conn_api) -> None:
    _, client, resolver = conn_api
    result = search_connectivity("VISp", top_n=10, client=client, resolver=resolver)
    acronyms = {t.acronym for t in result.top_targets}
    assert "root" not in acronyms
    assert "grey" not in acronyms


def test_excludes_injection_structure_itself(conn_api) -> None:
    _, client, resolver = conn_api
    result = search_connectivity("VISp", top_n=10, client=client, resolver=resolver)
    assert all(t.structure_id != 385 for t in result.top_targets)


def test_reports_experiments(conn_api) -> None:
    _, client, resolver = conn_api
    result = search_connectivity("VISp", client=client, resolver=resolver)
    assert result.experiments_available == 2
    assert len(result.experiments_used) == 2
    assert result.viewer_url is not None


def test_invalid_hemisphere_raises(conn_api) -> None:
    _, client, resolver = conn_api
    with pytest.raises(ValueError, match="hemisphere"):
        search_connectivity("VISp", hemisphere="up", client=client, resolver=resolver)


def test_invalid_top_n_raises(conn_api) -> None:
    _, client, resolver = conn_api
    with pytest.raises(ValueError, match="top_n"):
        search_connectivity("VISp", top_n=0, client=client, resolver=resolver)


def test_no_experiments_raises() -> None:
    structures = load_fixture("structures_small")
    empty_service = {"success": True, "id": 0, "start_row": 0, "num_rows": 0, "msg": []}

    def handler(request: httpx.Request) -> httpx.Response:
        criteria = _criteria_of(request)
        if criteria.startswith("service::"):
            return httpx.Response(200, json=empty_service)
        return httpx.Response(200, json=structures)

    with respx.mock:
        respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
        client = RMAClient(min_request_interval=0)
        resolver = StructureResolver(RMAClient(min_request_interval=0))
        with pytest.raises(NoConnectivityError):
            search_connectivity("VISp", client=client, resolver=resolver)


def test_service_retries_transient_error() -> None:
    """A transient service parse error should be retried, not raised."""
    service = load_fixture("conn_service_visp")
    error = {"success": False, "msg": "Informatics service request failed on parsing response."}
    responses = iter([
        httpx.Response(200, json=error),
        httpx.Response(200, json=service),
    ])

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    with respx.mock:
        respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
        client = RMAClient(min_request_interval=0)
        rows = client.query_service("mouse_connectivity_injection_structure", "[x$eq1]")
    assert len(rows) == 2


@pytest.mark.live
def test_live_connectivity() -> None:
    """Hits the real Allen RMA API. Run with: pytest -m live"""
    result = search_connectivity("VISp", top_n=5)
    assert result.injection_structure.id == 385
    assert result.top_targets
    assert result.top_targets[0].normalized_projection_volume is not None
