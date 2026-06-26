"""``get_cell_type_taxonomy`` — the ABC Atlas transcriptomic cell-type hierarchy.

Exposes the whole-mouse-brain (CCN20230722) **class → subclass → supertype → cluster**
taxonomy from the Allen Brain Cell (ABC) Atlas. Data is read from the ``WMB-taxonomy``
annotation tables (light metadata CSVs, not the large expression matrices) via
``abc_atlas_access``.

``abc_atlas_access`` is an optional dependency (the ``[taxonomy]`` extra) and is
imported lazily so the gene-expression and connectivity tools never pay its cost.
The first call downloads the annotation CSVs into a cache directory (configurable
via the ``ALLEN_MCP_ABC_CACHE_DIR`` environment variable) and reuses them after.
"""

from __future__ import annotations

import os
from typing import Any

from allen_mcp.models import CellTypeTaxonomyResult, TaxonomyNode

_ABC_DIRECTORY = "WMB-taxonomy"
_TERM_TABLE = "cluster_annotation_term_with_counts"
_MEMBERSHIP_TABLE = "cluster_to_cluster_annotation_membership_pivoted"

_CACHE_ENV = "ALLEN_MCP_ABC_CACHE_DIR"
_DEFAULT_CACHE_DIR = ".abc_atlas_cache"

#: Hierarchy levels, coarse → fine.
_LEVELS = ("class", "subclass", "supertype", "cluster")

#: Top-level taxonomy id for the whole mouse brain.
_WHOLE_MOUSE_BRAIN_CCN = "CCN20230722"

#: Cap on the number of child names embedded per node, to keep output digestible.
_MAX_CHILDREN = 25


class TaxonomyDependencyError(RuntimeError):
    """Raised when the optional ``abc_atlas_access`` dependency is not installed."""


def _load_cache() -> Any:
    try:
        from abc_atlas_access.abc_atlas_cache.abc_project_cache import AbcProjectCache
    except ImportError as exc:  # pragma: no cover - exercised via monkeypatch in tests
        raise TaxonomyDependencyError(
            "The cell-type taxonomy tool requires the optional 'abc_atlas_access' "
            "dependency. Install it with the taxonomy extra, e.g. "
            "`uv sync --extra taxonomy` or `pip install 'allen-brain-mcp[taxonomy]'`."
        ) from exc
    cache_dir = os.environ.get(_CACHE_ENV, _DEFAULT_CACHE_DIR)
    return AbcProjectCache.from_cache_dir(cache_dir)


class TaxonomyData:
    """Loads the ABC taxonomy annotation tables and builds the hierarchy in-process.

    Args:
        cache: An ``AbcProjectCache``-like object exposing ``get_metadata_dataframe``.
    """

    def __init__(self, cache: Any) -> None:
        self._cache = cache
        self._built = False
        self._name_by_label: dict[str, str] = {}
        self._children_by_label: dict[str, list[str]] = {}
        self._nt_by_level_name: dict[str, dict[str, list[str]]] = {}
        self._nodes_by_level: dict[str, list[TaxonomyNode]] = {}

    def _build(self) -> None:
        if self._built:
            return
        import pandas as pd

        terms = self._cache.get_metadata_dataframe(
            directory=_ABC_DIRECTORY, file_name=_TERM_TABLE
        )
        membership = self._cache.get_metadata_dataframe(
            directory=_ABC_DIRECTORY, file_name=_MEMBERSHIP_TABLE
        )

        self._name_by_label = dict(zip(terms["label"], terms["name"], strict=False))

        children: dict[str, list[str]] = {}
        for name, parent in zip(terms["name"], terms["parent_term_label"], strict=False):
            if pd.notna(parent):
                children.setdefault(parent, []).append(name)
        self._children_by_label = children

        nt_by_level: dict[str, dict[str, list[str]]] = {}
        for level in _LEVELS:
            if level in membership.columns:
                grouped = membership.groupby(level)["neurotransmitter"].apply(
                    lambda s: sorted({x for x in s if isinstance(x, str)})
                )
                nt_by_level[level] = grouped.to_dict()
        self._nt_by_level_name = nt_by_level

        nodes_by_level: dict[str, list[TaxonomyNode]] = {}
        for level in _LEVELS:
            subset = terms[terms["cluster_annotation_term_set_name"] == level]
            nodes_by_level[level] = [
                self._to_node(row, level, pd) for _, row in subset.iterrows()
            ]
        self._nodes_by_level = nodes_by_level
        self._built = True

    def _to_node(self, row: Any, level: str, pd: Any) -> TaxonomyNode:
        parent_label = row["parent_term_label"] if pd.notna(row["parent_term_label"]) else None
        children = self._children_by_label.get(row["label"], [])
        nts = self._nt_by_level_name.get(level, {}).get(row["name"], [])
        return TaxonomyNode(
            id=str(row["label"]),
            name=str(row["name"]),
            level=level,
            ccn_id=_str_or_none(row.get("cluster_annotation_term_set_label")),
            parent=self._name_by_label.get(parent_label) if parent_label else None,
            parent_id=parent_label,
            children=children[:_MAX_CHILDREN],
            n_children=len(children),
            number_of_cells=_int_or_none(row.get("number_of_cells")),
            number_of_clusters=_int_or_none(row.get("number_of_clusters")),
            neurotransmitters=list(nts),
            color_hex_triplet=_str_or_none(row.get("color_hex_triplet")),
        )

    def nodes_at_level(self, level: str) -> list[TaxonomyNode]:
        self._build()
        return self._nodes_by_level.get(level, [])


_default_data: TaxonomyData | None = None


def _get_default_data() -> TaxonomyData:
    global _default_data
    if _default_data is None:
        _default_data = TaxonomyData(_load_cache())
    return _default_data


def get_cell_type_taxonomy(
    region: str | None = None,
    level: str = "subclass",
    neurotransmitter: str | None = None,
    *,
    limit: int = 50,
    data: TaxonomyData | None = None,
) -> CellTypeTaxonomyResult:
    """Browse the ABC Atlas transcriptomic cell-type hierarchy for the mouse brain.

    Args:
        region: Optional region filter. NOTE: the ABC transcriptomic taxonomy is not
            spatially indexed, so this is a best-effort case-insensitive match against
            region tokens embedded in cell-type names (e.g. "CTX", "TH", "HY").
        level: Hierarchy level to return: class | subclass | supertype | cluster.
        neurotransmitter: Optional neurotransmitter filter (e.g. "GABA", "Glut",
            "Dopa"); case-insensitive substring match.
        limit: Maximum number of nodes to return (ranked by cell count).
        data: Optional taxonomy data source (injected for testing).

    Returns:
        A :class:`CellTypeTaxonomyResult` of matching nodes with parent/child links.
    """
    level_key = level.lower().strip()
    if level_key not in _LEVELS:
        raise ValueError(f"Unsupported level {level!r}. Choose one of: {', '.join(_LEVELS)}.")
    if limit < 1:
        raise ValueError("limit must be >= 1.")

    data = data or _get_default_data()
    nodes = data.nodes_at_level(level_key)

    filters: dict[str, str] = {}
    if region:
        token = region.lower().strip()
        filters["region"] = region
        nodes = [n for n in nodes if token in n.name.lower()]
    if neurotransmitter:
        nt = neurotransmitter.lower().strip()
        filters["neurotransmitter"] = neurotransmitter
        nodes = [n for n in nodes if any(nt in x.lower() for x in n.neurotransmitters)]

    nodes.sort(key=lambda n: n.number_of_cells or 0, reverse=True)
    total = len(nodes)
    returned = nodes[:limit]

    return CellTypeTaxonomyResult(
        level=level_key,
        taxonomy_ccn_id=_WHOLE_MOUSE_BRAIN_CCN,
        total_matching=total,
        returned=len(returned),
        filters=filters,
        nodes=returned,
        notes=_build_notes(level_key, region, total, len(returned)),
    )


# -- helpers ---------------------------------------------------------------


def _int_or_none(value: Any) -> int | None:
    try:
        if value is None:
            return None
        import math

        if isinstance(value, float) and math.isnan(value):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text and text.lower() != "nan" else None


def _build_notes(level: str, region: str | None, total: int, returned: int) -> list[str]:
    notes = [
        f"Whole-mouse-brain ABC Atlas taxonomy ({_WHOLE_MOUSE_BRAIN_CCN}); level={level}.",
    ]
    if returned < total:
        notes.append(f"Showing top {returned} of {total} matching nodes by cell count.")
    if region:
        notes.append(
            "Region filtering matches anatomical tokens embedded in cell-type names; "
            "the transcriptomic taxonomy is not spatially indexed."
        )
    notes.append("Marker genes are not provided by the ABC WMB taxonomy metadata.")
    return notes
