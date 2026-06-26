"""Tests for get_cell_type_taxonomy.

The data-driven tests build small pandas DataFrames and inject them through a fake
ABC cache, so no S3 download happens in CI. They skip automatically when pandas
(part of the optional ``taxonomy`` extra) is not installed. The dependency-missing
test runs unconditionally.
"""

from __future__ import annotations

import builtins

import pytest

from allen_mcp.tools.cell_types import (
    TaxonomyData,
    TaxonomyDependencyError,
    _load_cache,
    get_cell_type_taxonomy,
)


class FakeCache:
    """Minimal stand-in for AbcProjectCache."""

    def __init__(self, terms, membership) -> None:
        self._terms = terms
        self._membership = membership

    def get_metadata_dataframe(self, directory: str, file_name: str):
        if file_name == "cluster_annotation_term_with_counts":
            return self._terms
        if file_name == "cluster_to_cluster_annotation_membership_pivoted":
            return self._membership
        raise AssertionError(f"unexpected table {file_name!r}")


@pytest.fixture
def taxonomy_data():
    pd = pytest.importorskip("pandas")
    terms = pd.DataFrame(
        [
            # class nodes (parent NaN)
            {"label": "CS_CLAS_01", "name": "01 IT-ET Glut",
             "cluster_annotation_term_set_name": "class",
             "cluster_annotation_term_set_label": "CCN20230722_CLAS",
             "parent_term_label": float("nan"), "number_of_cells": 1000,
             "number_of_clusters": 5, "color_hex_triplet": "#111111"},
            {"label": "CS_CLAS_06", "name": "06 CTX-CGE GABA",
             "cluster_annotation_term_set_name": "class",
             "cluster_annotation_term_set_label": "CCN20230722_CLAS",
             "parent_term_label": float("nan"), "number_of_cells": 500,
             "number_of_clusters": 3, "color_hex_triplet": "#222222"},
            # subclass nodes
            {"label": "CS_SUBC_001", "name": "001 IT Glut",
             "cluster_annotation_term_set_name": "subclass",
             "cluster_annotation_term_set_label": "CCN20230722_SUBC",
             "parent_term_label": "CS_CLAS_01", "number_of_cells": 800,
             "number_of_clusters": 4, "color_hex_triplet": "#333333"},
            {"label": "CS_SUBC_049", "name": "049 Lamp5 Gaba",
             "cluster_annotation_term_set_name": "subclass",
             "cluster_annotation_term_set_label": "CCN20230722_SUBC",
             "parent_term_label": "CS_CLAS_06", "number_of_cells": 400,
             "number_of_clusters": 2, "color_hex_triplet": "#444444"},
            {"label": "CS_SUBC_046", "name": "046 Vip Gaba",
             "cluster_annotation_term_set_name": "subclass",
             "cluster_annotation_term_set_label": "CCN20230722_SUBC",
             "parent_term_label": "CS_CLAS_06", "number_of_cells": 300,
             "number_of_clusters": 2, "color_hex_triplet": "#555555"},
        ]
    )
    membership = pd.DataFrame(
        [
            {"cluster_alias": 1, "neurotransmitter": "Glut", "class": "01 IT-ET Glut",
             "subclass": "001 IT Glut", "supertype": "st1", "cluster": "c1"},
            {"cluster_alias": 2, "neurotransmitter": "GABA", "class": "06 CTX-CGE GABA",
             "subclass": "049 Lamp5 Gaba", "supertype": "st2", "cluster": "c2"},
            {"cluster_alias": 3, "neurotransmitter": "GABA", "class": "06 CTX-CGE GABA",
             "subclass": "046 Vip Gaba", "supertype": "st3", "cluster": "c3"},
        ]
    )
    return TaxonomyData(FakeCache(terms, membership))


def test_class_level_ranked_by_cells(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(level="class", data=taxonomy_data)
    assert result.total_matching == 2
    assert [n.name for n in result.nodes] == ["01 IT-ET Glut", "06 CTX-CGE GABA"]
    assert result.taxonomy_ccn_id == "CCN20230722"


def test_node_has_ccn_and_parent_child_links(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(level="subclass", data=taxonomy_data)
    lamp5 = next(n for n in result.nodes if n.name == "049 Lamp5 Gaba")
    assert lamp5.ccn_id == "CCN20230722_SUBC"
    assert lamp5.parent == "06 CTX-CGE GABA"
    assert lamp5.parent_id == "CS_CLAS_06"

    cge = next(
        n for n in get_cell_type_taxonomy(level="class", data=taxonomy_data).nodes
        if n.name == "06 CTX-CGE GABA"
    )
    assert cge.n_children == 2
    assert set(cge.children) == {"049 Lamp5 Gaba", "046 Vip Gaba"}


def test_neurotransmitter_aggregation_and_filter(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(
        level="subclass", neurotransmitter="GABA", data=taxonomy_data
    )
    names = {n.name for n in result.nodes}
    assert names == {"049 Lamp5 Gaba", "046 Vip Gaba"}
    assert result.filters["neurotransmitter"] == "GABA"
    assert all("GABA" in n.neurotransmitters for n in result.nodes)


def test_glut_subclass_has_glut_nt(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(level="subclass", data=taxonomy_data)
    it = next(n for n in result.nodes if n.name == "001 IT Glut")
    assert it.neurotransmitters == ["Glut"]


def test_region_filter_matches_name_tokens(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(level="class", region="CTX", data=taxonomy_data)
    assert [n.name for n in result.nodes] == ["06 CTX-CGE GABA"]
    assert any("not spatially indexed" in note for note in result.notes)


def test_limit_truncates_and_reports_total(taxonomy_data) -> None:
    result = get_cell_type_taxonomy(level="subclass", limit=1, data=taxonomy_data)
    assert result.total_matching == 3
    assert result.returned == 1
    assert result.nodes[0].name == "001 IT Glut"  # highest cell count


def test_invalid_level_raises(taxonomy_data) -> None:
    with pytest.raises(ValueError, match="level"):
        get_cell_type_taxonomy(level="phylum", data=taxonomy_data)


def test_invalid_limit_raises(taxonomy_data) -> None:
    with pytest.raises(ValueError, match="limit"):
        get_cell_type_taxonomy(level="class", limit=0, data=taxonomy_data)


def test_missing_dependency_raises(monkeypatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("abc_atlas_access"):
            raise ImportError("simulated missing dependency")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(TaxonomyDependencyError, match="taxonomy"):
        _load_cache()


@pytest.mark.live
def test_live_cell_type_taxonomy() -> None:
    """Hits the real ABC Atlas S3 cache. Run with: pytest -m live"""
    pytest.importorskip("abc_atlas_access")
    result = get_cell_type_taxonomy(level="class", limit=5)
    assert result.total_matching == 34
    assert result.nodes
    assert result.nodes[0].number_of_cells is not None
