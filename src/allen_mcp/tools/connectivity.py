"""``search_connectivity`` — where an injection structure projects to.

Implements the RMA chain:

1. Resolve the injection structure name/acronym to an ID.
2. ``service::mouse_connectivity_injection_structure`` — find anterograde tracer
   experiments injected into that structure; pick the strongest by injection volume.
3. ``ProjectionStructureUnionize`` (``is_injection=false``) for those experiments,
   joined to structure metadata, restricted to standard summary structures, and
   ranked by mean normalized projection volume.
"""

from __future__ import annotations

from collections import defaultdict

from allen_mcp.models import ConnectivityResult, StructureRef, TargetProjection
from allen_mcp.rma import RMAClient
from allen_mcp.structures import StructureResolver, get_default_resolver

_INJECTION_SERVICE = "mouse_connectivity_injection_structure"

#: ProjectionStructureUnionize ``hemisphere_id`` values.
_HEMISPHERE_IDS = {"left": 1, "right": 2, "both": 3}

#: "Brain – Summary Structures": ~316 standard regions, excludes coarse parents
#: like root/grey, giving meaningful (rather than whole-brain) projection targets.
_SUMMARY_STRUCTURE_SET_ID = 167587189

_VIEWER_URL = "https://connectivity.brain-map.org/projection/experiment/{id}"

#: Default number of (strongest) experiments to average over.
_DEFAULT_MAX_EXPERIMENTS = 5

_summary_structure_ids: frozenset[int] | None = None


class NoConnectivityError(LookupError):
    """Raised when an injection structure has no connectivity experiments."""


def search_connectivity(
    injection_structure: str,
    top_n: int = 20,
    hemisphere: str = "both",
    primary_only: bool = True,
    *,
    max_experiments: int = _DEFAULT_MAX_EXPERIMENTS,
    client: RMAClient | None = None,
    resolver: StructureResolver | None = None,
) -> ConnectivityResult:
    """Find the structures an injection site projects to most strongly.

    Args:
        injection_structure: Structure name/acronym injected, e.g. ``"VISp"``.
        top_n: Number of top target structures (by projection volume) to return.
        hemisphere: ``"left"``, ``"right"``, or ``"both"`` (the bilateral summary).
        primary_only: Restrict to experiments whose *primary* injection structure
            is the requested one.
        max_experiments: Cap on how many (strongest) experiments to average over.
        client: Optional RMA client (injected for testing).
        resolver: Optional structure resolver (injected for testing).

    Returns:
        A :class:`ConnectivityResult` with ranked target structures.
    """
    hemi_key = hemisphere.lower().strip()
    if hemi_key not in _HEMISPHERE_IDS:
        supported = ", ".join(sorted(_HEMISPHERE_IDS))
        raise ValueError(f"Unsupported hemisphere {hemisphere!r}. Supported: {supported}.")
    if top_n < 1:
        raise ValueError("top_n must be >= 1.")
    if max_experiments < 1:
        raise ValueError("max_experiments must be >= 1.")

    hemisphere_id = _HEMISPHERE_IDS[hemi_key]
    owns_client = client is None
    client = client or RMAClient()
    resolver = resolver or get_default_resolver()

    try:
        injection = resolver.resolve(injection_structure).structure
        experiments = _list_experiments(client, injection.id, primary_only)
        chosen = _choose_experiments(experiments, max_experiments)
        summary_ids = _load_summary_structure_ids(client)
        rows = _fetch_projections(client, [e["id"] for e in chosen], hemisphere_id)
    finally:
        if owns_client:
            client.close()

    targets = _aggregate(rows, summary_ids, injection.id, top_n)
    chosen_ids = [int(e["id"]) for e in chosen]
    notes = _build_notes(len(experiments), chosen_ids, hemi_key, primary_only, targets)

    return ConnectivityResult(
        injection_structure=StructureRef(
            id=injection.id, acronym=injection.acronym, name=injection.name
        ),
        hemisphere=hemi_key,
        primary_only=primary_only,
        experiments_used=chosen_ids,
        experiments_available=len(experiments),
        top_targets=targets,
        viewer_url=_VIEWER_URL.format(id=chosen_ids[0]) if chosen_ids else None,
        notes=notes,
    )


# -- pipeline steps --------------------------------------------------------


def _list_experiments(client: RMAClient, structure_id: int, primary_only: bool) -> list[dict]:
    params = f"[injection_structures$eq{structure_id}]"
    if primary_only:
        params += "[primary_structure_only$eqtrue]"
    rows = client.query_service(_INJECTION_SERVICE, params)
    if not rows:
        raise NoConnectivityError(
            f"No connectivity experiments found for structure id {structure_id}."
        )
    return rows


def _choose_experiments(experiments: list[dict], max_experiments: int) -> list[dict]:
    ranked = sorted(
        experiments,
        key=lambda e: e.get("injection-volume") or 0.0,
        reverse=True,
    )
    return ranked[:max_experiments]


def _load_summary_structure_ids(client: RMAClient) -> frozenset[int]:
    global _summary_structure_ids
    if _summary_structure_ids is None:
        rows = client.query(
            "Structure",
            criteria=f"structure_sets[id$eq{_SUMMARY_STRUCTURE_SET_ID}]",
            only="id",
        )
        _summary_structure_ids = frozenset(int(r["id"]) for r in rows if "id" in r)
    return _summary_structure_ids


def _fetch_projections(
    client: RMAClient, experiment_ids: list[int], hemisphere_id: int
) -> list[dict]:
    ids = ",".join(str(i) for i in experiment_ids)
    criteria = (
        f"[section_data_set_id$in{ids}],[is_injection$eqfalse],"
        f"[hemisphere_id$eq{hemisphere_id}],structure[graph_id$eq1]"
    )
    return client.query("ProjectionStructureUnionize", criteria=criteria, include="structure")


# -- aggregation -----------------------------------------------------------


def _aggregate(
    rows: list[dict],
    summary_ids: frozenset[int],
    injection_id: int,
    top_n: int,
) -> list[TargetProjection]:
    npv_sums: dict[int, float] = defaultdict(float)
    density_sums: dict[int, float] = defaultdict(float)
    counts: dict[int, int] = defaultdict(int)
    meta: dict[int, dict] = {}

    for row in rows:
        sid = int(row.get("structure_id", 0))
        if sid == injection_id or sid not in summary_ids:
            continue
        counts[sid] += 1
        npv_sums[sid] += row.get("normalized_projection_volume") or 0.0
        density_sums[sid] += row.get("projection_density") or 0.0
        meta.setdefault(sid, row.get("structure") or {})

    targets = [
        TargetProjection(
            structure=meta[sid].get("name", "unknown"),
            acronym=meta[sid].get("acronym", "?"),
            structure_id=sid,
            normalized_projection_volume=npv_sums[sid] / counts[sid],
            projection_density=density_sums[sid] / counts[sid],
            experiment_count=counts[sid],
        )
        for sid in counts
    ]
    targets.sort(
        key=lambda t: t.normalized_projection_volume or 0.0,
        reverse=True,
    )
    return targets[:top_n]


def _build_notes(
    n_available: int,
    chosen_ids: list[int],
    hemisphere: str,
    primary_only: bool,
    targets: list[TargetProjection],
) -> list[str]:
    notes = [
        f"Averaged projection metrics over {len(chosen_ids)} of {n_available} "
        f"experiments (selected by largest injection volume).",
        f"Hemisphere: {hemisphere}. Primary injection structure only: {primary_only}.",
        "Targets restricted to standard summary structures; the injection structure "
        "itself is excluded.",
    ]
    if not targets:
        notes.append("No projection targets matched the query.")
    return notes
