"""``query_gene_expression`` — where in the brain a gene is expressed.

Implements the RMA chain:

1. ``Gene``            — resolve the gene symbol (case-insensitive) for the species.
2. ``SectionDataSet`` — find that gene's usable ISH experiments; pick one.
3. ``StructureUnionize`` — per-structure expression metrics for the experiment,
   joined to structure metadata and ranked by expression energy.
"""

from __future__ import annotations

from allen_mcp.models import (
    GeneExpressionResult,
    GeneInfo,
    StructureExpression,
)
from allen_mcp.rma import RMAClient
from allen_mcp.structures import StructureResolver, get_default_resolver

#: Map a user-facing species name to the Allen product abbreviation.
_SPECIES_PRODUCT = {"mouse": "Mouse"}

#: SectionDataSet ``plane_of_section_id`` values.
_PLANE_NAMES = {1: "coronal", 2: "sagittal"}

#: Coronal experiments cover the full structure set best, so prefer them.
_PREFERRED_PLANE_ID = 1

_VIEWER_URL = "https://mouse.brain-map.org/experiment/show/{id}"


class GeneNotFoundError(LookupError):
    """Raised when a gene symbol cannot be resolved for the requested species."""


class NoExperimentsError(LookupError):
    """Raised when a gene has no usable expression experiments."""


def _sanitize(symbol: str) -> str:
    # RMA criteria are single-quote delimited; drop quotes to avoid breaking the query.
    return symbol.replace("'", "").strip()


def query_gene_expression(
    gene_symbol: str,
    species: str = "mouse",
    top_n: int = 20,
    structures: list[str] | None = None,
    *,
    client: RMAClient | None = None,
    resolver: StructureResolver | None = None,
) -> GeneExpressionResult:
    """Find the brain structures where a gene is most strongly expressed.

    Args:
        gene_symbol: Gene symbol, e.g. ``"Gabra1"`` (case-insensitive).
        species: Currently only ``"mouse"`` is supported.
        top_n: Number of top structures (by expression energy) to return.
        structures: Optional list of structure names/acronyms to restrict results to.
        client: Optional RMA client (injected for testing).
        resolver: Optional structure resolver (injected for testing).

    Returns:
        A :class:`GeneExpressionResult` with gene metadata and ranked structures.
    """
    species_key = species.lower().strip()
    if species_key not in _SPECIES_PRODUCT:
        supported = ", ".join(sorted(_SPECIES_PRODUCT))
        raise ValueError(f"Unsupported species {species!r}. Supported: {supported}.")
    if top_n < 1:
        raise ValueError("top_n must be >= 1.")

    product = _SPECIES_PRODUCT[species_key]
    symbol = _sanitize(gene_symbol)
    owns_client = client is None
    client = client or RMAClient()
    resolver = resolver or get_default_resolver()

    try:
        gene = _resolve_gene(client, symbol, product)
        section_data_sets = _list_experiments(client, gene.id)
        chosen_id, plane_id = _choose_experiment(section_data_sets)
        structure_ids = _resolve_structure_filter(resolver, structures)
        rows = _fetch_unionizes(client, chosen_id, top_n, structure_ids)
    finally:
        if owns_client:
            client.close()

    top_structures = [_to_expression(row) for row in rows]
    notes = _build_notes(len(section_data_sets), chosen_id, plane_id, structures, top_structures)

    return GeneExpressionResult(
        gene=gene,
        species=species_key,
        section_data_set_id=chosen_id,
        plane_of_section=_PLANE_NAMES.get(plane_id) if plane_id is not None else None,
        experiments_available=len(section_data_sets),
        top_structures=top_structures,
        viewer_url=_VIEWER_URL.format(id=chosen_id),
        notes=notes,
    )


# -- pipeline steps --------------------------------------------------------


def _resolve_gene(client: RMAClient, symbol: str, product: str) -> GeneInfo:
    rows = client.query(
        "Gene",
        criteria=f"[acronym$il'{symbol}'],products[abbreviation$eq'{product}']",
        only="id,acronym,name,entrez_id,organism_id",
        max_rows=5,
    )
    if not rows:
        raise GeneNotFoundError(
            f"No {product} gene found for symbol {symbol!r}. Check the spelling/casing."
        )
    return GeneInfo.model_validate(rows[0])


def _list_experiments(client: RMAClient, gene_id: int) -> list[dict]:
    rows = client.query(
        "SectionDataSet",
        criteria=f"[failed$eqfalse],genes[id$eq{gene_id}]",
        only="id,plane_of_section_id,failed",
    )
    if not rows:
        raise NoExperimentsError(
            f"Gene id {gene_id} has no usable expression experiments."
        )
    return rows


def _choose_experiment(section_data_sets: list[dict]) -> tuple[int, int | None]:
    for row in section_data_sets:
        if row.get("plane_of_section_id") == _PREFERRED_PLANE_ID:
            return int(row["id"]), _PREFERRED_PLANE_ID
    first = section_data_sets[0]
    return int(first["id"]), first.get("plane_of_section_id")


def _resolve_structure_filter(
    resolver: StructureResolver, structures: list[str] | None
) -> list[int]:
    if not structures:
        return []
    return [resolver.resolve_id(name) for name in structures]


def _fetch_unionizes(
    client: RMAClient,
    section_data_set_id: int,
    top_n: int,
    structure_ids: list[int],
) -> list[dict]:
    criteria = f"[section_data_set_id$eq{section_data_set_id}],structure[graph_id$eq1]"
    if structure_ids:
        criteria += f",[structure_id$in{','.join(str(i) for i in structure_ids)}]"
    return client.query(
        "StructureUnionize",
        criteria=criteria,
        include="structure",
        order="structure_unionizes.expression_energy$desc",
        max_rows=top_n,
    )


# -- shaping ---------------------------------------------------------------


def _to_expression(row: dict) -> StructureExpression:
    structure = row.get("structure") or {}
    return StructureExpression(
        structure=structure.get("name", "unknown"),
        acronym=structure.get("acronym", "?"),
        structure_id=int(row.get("structure_id", structure.get("id", 0))),
        expression_energy=row.get("expression_energy"),
        expression_density=row.get("expression_density"),
    )


def _build_notes(
    n_experiments: int,
    chosen_id: int,
    plane_id: int | None,
    structures: list[str] | None,
    results: list[StructureExpression],
) -> list[str]:
    notes: list[str] = []
    plane = _PLANE_NAMES.get(plane_id or -1, "unknown-plane")
    if n_experiments > 1:
        notes.append(
            f"{n_experiments} experiments available; ranked the {plane} experiment "
            f"{chosen_id} (coronal preferred for full structure coverage)."
        )
    else:
        notes.append(f"Ranked the single available experiment {chosen_id} ({plane}).")
    if structures:
        notes.append(f"Results restricted to requested structures: {', '.join(structures)}.")
    if not results:
        notes.append("No expression records matched the query.")
    return notes
