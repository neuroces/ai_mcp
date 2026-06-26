"""Resolve human-friendly brain-region names/acronyms to Allen structure IDs.

All three tools let users say ``"hippocampus"`` or ``"VISp"`` instead of numeric
structure IDs. This module loads the mouse adult reference ontology (``graph_id=1``)
once via the RMA client, caches the structure tree in-process, and resolves queries
by acronym, full name, numeric id, or a fuzzy fallback.
"""

from __future__ import annotations

import difflib

from allen_mcp.models import Structure, StructureMatch, StructureRef
from allen_mcp.rma import RMAClient

#: Mouse adult reference ontology graph.
MOUSE_ADULT_GRAPH_ID = 1


class StructureNotFoundError(LookupError):
    """Raised when a query cannot be resolved to a structure."""

    def __init__(self, query: str, suggestions: list[str] | None = None) -> None:
        self.query = query
        self.suggestions = suggestions or []
        message = f"No brain structure matches {query!r}."
        if self.suggestions:
            message += " Did you mean: " + ", ".join(self.suggestions) + "?"
        super().__init__(message)


class StructureResolver:
    """Loads and caches the structure ontology, then resolves names to structures.

    Args:
        client: RMA client used to fetch the ontology. One is created if omitted.
        graph_id: Reference ontology graph to load (default: mouse adult).
    """

    def __init__(
        self,
        client: RMAClient | None = None,
        *,
        graph_id: int = MOUSE_ADULT_GRAPH_ID,
    ) -> None:
        self._client = client or RMAClient()
        self._graph_id = graph_id
        self._by_id: dict[int, Structure] = {}
        self._by_acronym: dict[str, Structure] = {}
        self._by_name: dict[str, Structure] = {}
        self._loaded = False

    # -- loading -----------------------------------------------------------

    def load(self, *, force: bool = False) -> None:
        """Fetch the full structure tree once and build lookup indexes."""
        if self._loaded and not force:
            return
        rows = self._client.query(
            "Structure",
            criteria=f"[graph_id$eq{self._graph_id}]",
            order="structures.graph_order",
        )
        self._index(rows)
        self._loaded = True

    def _index(self, rows: list[dict]) -> None:
        self._by_id.clear()
        self._by_acronym.clear()
        self._by_name.clear()
        for row in rows:
            structure = Structure.model_validate(row)
            self._by_id[structure.id] = structure
            self._by_acronym[structure.acronym.lower()] = structure
            self._by_name[structure.name.lower()] = structure

    @property
    def structures(self) -> list[Structure]:
        self.load()
        return list(self._by_id.values())

    # -- resolution --------------------------------------------------------

    def resolve(self, query: str | int) -> StructureMatch:
        """Resolve a query to a :class:`StructureMatch`.

        Resolution order: numeric id, exact acronym, exact name, fuzzy fallback.
        Raises :class:`StructureNotFoundError` if nothing matches.
        """
        self.load()
        raw = str(query).strip()

        if raw.isdigit():
            structure = self._by_id.get(int(raw))
            if structure is not None:
                return self._match(raw, structure, "id")

        key = raw.lower()
        if key in self._by_acronym:
            return self._match(raw, self._by_acronym[key], "acronym")
        if key in self._by_name:
            return self._match(raw, self._by_name[key], "name")

        fuzzy = self._fuzzy(key)
        if fuzzy is not None:
            return self._match(raw, fuzzy, "fuzzy")

        raise StructureNotFoundError(raw, self._suggest(key))

    def resolve_id(self, query: str | int) -> int:
        """Resolve a query and return just the structure id."""
        return self.resolve(query).structure.id

    def get(self, structure_id: int) -> Structure | None:
        """Return a cached structure by id, if present."""
        self.load()
        return self._by_id.get(structure_id)

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _match(query: str, structure: Structure, match_type: str) -> StructureMatch:
        return StructureMatch(
            query=query,
            structure=StructureRef.from_structure(structure),
            match_type=match_type,
        )

    def _fuzzy(self, key: str) -> Structure | None:
        # Prefer an unambiguous substring hit on the full name.
        substring_hits = [s for name, s in self._by_name.items() if key in name]
        if len(substring_hits) == 1:
            return substring_hits[0]
        if substring_hits:
            # Multiple substring hits: pick the shortest (most specific) name.
            return min(substring_hits, key=lambda s: len(s.name))

        candidates = difflib.get_close_matches(key, self._by_name.keys(), n=1, cutoff=0.85)
        if candidates:
            return self._by_name[candidates[0]]
        return None

    def _suggest(self, key: str, limit: int = 5) -> list[str]:
        names = difflib.get_close_matches(key, self._by_name.keys(), n=limit, cutoff=0.5)
        return [self._by_name[name].name for name in names]


_default_resolver: StructureResolver | None = None


def get_default_resolver() -> StructureResolver:
    """Return a process-wide shared resolver, creating it on first use."""
    global _default_resolver
    if _default_resolver is None:
        _default_resolver = StructureResolver()
    return _default_resolver
