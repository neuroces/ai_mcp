"""Tests for the RMA HTTP client (rma.py), using respx-mocked responses."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from allen_mcp.rma import DEFAULT_BASE_URL, RMAClient, RMAError


def _criteria_of(request: httpx.Request) -> str:
    return parse_qs(urlparse(str(request.url)).query)["criteria"][0]


def _start_row_of(request: httpx.Request) -> int:
    criteria = _criteria_of(request)
    token = criteria.split("[start_row$eq", 1)[1]
    return int(token.split("]", 1)[0])


def test_build_criteria_assembles_all_stages() -> None:
    criteria = RMAClient.build_criteria(
        "Structure",
        criteria="[graph_id$eq1]",
        include="structure",
        order="structures.graph_order",
        only="id,acronym",
        start_row=10,
        num_rows=50,
    )
    assert criteria.startswith("model::Structure")
    assert "rma::criteria,[graph_id$eq1]" in criteria
    assert "rma::include,structure" in criteria
    assert "[start_row$eq10][num_rows$eq50]" in criteria
    assert "[order$eq'structures.graph_order']" in criteria
    assert "[only$eq'id,acronym']" in criteria


@respx.mock
def test_query_returns_single_page() -> None:
    respx.get(DEFAULT_BASE_URL).respond(
        json={"success": True, "start_row": 0, "num_rows": 2, "total_rows": 2,
              "msg": [{"id": 1}, {"id": 2}]}
    )
    with RMAClient(min_request_interval=0) as client:
        rows = client.query("Structure")
    assert [r["id"] for r in rows] == [1, 2]


@respx.mock
def test_query_paginates_until_total_rows() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        start = _start_row_of(request)
        pages = {
            0: {"num_rows": 2, "msg": [{"id": 1}, {"id": 2}]},
            2: {"num_rows": 1, "msg": [{"id": 3}]},
        }
        page = pages[start]
        return httpx.Response(
            200,
            json={"success": True, "start_row": start, "total_rows": 3, **page},
        )

    route = respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
    with RMAClient(page_size=2, min_request_interval=0) as client:
        rows = client.query("Structure")

    assert [r["id"] for r in rows] == [1, 2, 3]
    assert route.call_count == 2


@respx.mock
def test_query_respects_max_rows() -> None:
    respx.get(DEFAULT_BASE_URL).respond(
        json={"success": True, "start_row": 0, "num_rows": 5, "total_rows": 5,
              "msg": [{"id": i} for i in range(5)]}
    )
    with RMAClient(min_request_interval=0) as client:
        rows = client.query("Structure", max_rows=3)
    assert len(rows) == 3


@respx.mock
def test_unsuccessful_envelope_raises() -> None:
    respx.get(DEFAULT_BASE_URL).respond(json={"success": False, "msg": "bad query"})
    with RMAClient(min_request_interval=0) as client:
        with pytest.raises(RMAError, match="bad query"):
            client.query("Structure")


@respx.mock
def test_retries_on_server_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("allen_mcp.rma.time.sleep", lambda _s: None)
    route = respx.get(DEFAULT_BASE_URL).mock(
        side_effect=[
            httpx.Response(503, text="try later"),
            httpx.Response(200, json={"success": True, "start_row": 0, "num_rows": 1,
                                      "total_rows": 1, "msg": [{"id": 7}]}),
        ]
    )
    with RMAClient(max_retries=2, min_request_interval=0) as client:
        rows = client.query("Structure")
    assert [r["id"] for r in rows] == [7]
    assert route.call_count == 2


@respx.mock
def test_gives_up_after_max_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("allen_mcp.rma.time.sleep", lambda _s: None)
    respx.get(DEFAULT_BASE_URL).mock(return_value=httpx.Response(500))
    with RMAClient(max_retries=1, min_request_interval=0) as client:
        with pytest.raises(RMAError):
            client.query("Structure")


@pytest.mark.live
def test_live_structure_query() -> None:
    """Hits the real Allen RMA API. Run with: pytest -m live"""
    with RMAClient() as client:
        rows = client.query(
            "Structure",
            criteria="[graph_id$eq1],[acronym$eq'VISp']",
        )
    assert any(r["id"] == 385 for r in rows)
