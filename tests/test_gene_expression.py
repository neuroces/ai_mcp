"""Tests for query_gene_expression, using recorded RMA fixtures via respx."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from allen_mcp.rma import DEFAULT_BASE_URL, RMAClient
from allen_mcp.structures import StructureResolver
from allen_mcp.tools.gene_expression import (
    GeneNotFoundError,
    NoExperimentsError,
    query_gene_expression,
)
from conftest import load_fixture


def _model_of(request: httpx.Request) -> str:
    criteria = parse_qs(urlparse(str(request.url)).query)["criteria"][0]
    # criteria starts with "model::<Model>,..."
    return criteria.split("::", 1)[1].split(",", 1)[0]


@pytest.fixture
def gene_api():
    """Mock the RMA endpoint, dispatching by queried model to recorded fixtures."""
    gene = load_fixture("gene_gabra1")
    sds = load_fixture("sectiondataset_gabra1")
    union = load_fixture("unionize_gabra1")
    structures = load_fixture("structures_small")

    def handler(request: httpx.Request) -> httpx.Response:
        model = _model_of(request)
        if model == "Gene":
            return httpx.Response(200, json=gene)
        if model == "SectionDataSet":
            return httpx.Response(200, json=sds)
        if model == "StructureUnionize":
            return httpx.Response(200, json=union)
        if model == "Structure":
            return httpx.Response(200, json=structures)
        raise AssertionError(f"unexpected model {model!r}")

    with respx.mock:
        route = respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
        client = RMAClient(min_request_interval=0)
        resolver = StructureResolver(RMAClient(min_request_interval=0))
        yield route, client, resolver


def test_returns_gene_metadata(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression("gabra1", top_n=3, client=client, resolver=resolver)
    assert result.gene.id == 14170
    assert result.gene.acronym == "Gabra1"
    assert result.species == "mouse"


def test_ranks_structures_by_energy(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression("Gabra1", top_n=5, client=client, resolver=resolver)
    energies = [s.expression_energy or 0.0 for s in result.top_structures]
    assert energies == sorted(energies, reverse=True)
    assert result.top_structures[0].acronym == "PTLp4"


def test_prefers_coronal_experiment(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression("Gabra1", client=client, resolver=resolver)
    # Fixture experiment 72340131 is the coronal one.
    assert result.section_data_set_id == 72340131
    assert result.plane_of_section == "coronal"
    assert result.experiments_available == 3


def test_includes_viewer_url(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression("Gabra1", client=client, resolver=resolver)
    assert result.viewer_url == "https://mouse.brain-map.org/experiment/show/72340131"


def test_documents_multi_experiment_choice(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression("Gabra1", client=client, resolver=resolver)
    assert any("3 experiments" in note for note in result.notes)


def test_structure_filter_resolves_names(gene_api) -> None:
    _, client, resolver = gene_api
    result = query_gene_expression(
        "Gabra1", structures=["VISp"], client=client, resolver=resolver
    )
    assert any("restricted" in note.lower() for note in result.notes)


def test_unknown_gene_raises(gene_api) -> None:
    route, client, resolver = gene_api
    route.mock(return_value=httpx.Response(
        200, json={"success": True, "start_row": 0, "num_rows": 0, "total_rows": 0, "msg": []}
    ))
    with pytest.raises(GeneNotFoundError):
        query_gene_expression("notagene", client=client, resolver=resolver)


def test_unsupported_species_raises(gene_api) -> None:
    _, client, resolver = gene_api
    with pytest.raises(ValueError, match="Unsupported species"):
        query_gene_expression("Gabra1", species="zebrafish", client=client, resolver=resolver)


def test_invalid_top_n_raises(gene_api) -> None:
    _, client, resolver = gene_api
    with pytest.raises(ValueError, match="top_n"):
        query_gene_expression("Gabra1", top_n=0, client=client, resolver=resolver)


def test_no_experiments_raises() -> None:
    gene = load_fixture("gene_gabra1")
    empty = {"success": True, "start_row": 0, "num_rows": 0, "total_rows": 0, "msg": []}

    def handler(request: httpx.Request) -> httpx.Response:
        model = _model_of(request)
        return httpx.Response(200, json=gene if model == "Gene" else empty)

    with respx.mock:
        respx.get(DEFAULT_BASE_URL).mock(side_effect=handler)
        client = RMAClient(min_request_interval=0)
        with pytest.raises(NoExperimentsError):
            query_gene_expression("Gabra1", client=client)


@pytest.mark.live
def test_live_gene_expression() -> None:
    """Hits the real Allen RMA API. Run with: pytest -m live"""
    result = query_gene_expression("Gabra1", top_n=5)
    assert result.gene.id == 14170
    assert len(result.top_structures) == 5
    assert result.top_structures[0].expression_energy is not None
