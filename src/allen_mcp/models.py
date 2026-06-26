"""Pydantic models for Allen Brain MCP tool outputs.

These give the MCP tools typed, clean, LLM-digestible return values. Models that
mirror RMA records ignore unknown fields so upstream schema additions never break us.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Structure(BaseModel):
    """A brain structure (region) from the Allen reference ontology.

    Mirrors the RMA ``Structure`` model; only the fields we use are declared and
    any extra fields returned by the API are ignored.
    """

    model_config = ConfigDict(extra="ignore")

    id: int
    acronym: str
    name: str
    graph_id: int | None = None
    parent_structure_id: int | None = None
    structure_id_path: str | None = None
    depth: int | None = None
    st_level: int | None = None
    color_hex_triplet: str | None = None

    @property
    def ancestor_ids(self) -> list[int]:
        """IDs along this structure's path from root, parsed from ``structure_id_path``."""
        if not self.structure_id_path:
            return []
        return [int(part) for part in self.structure_id_path.strip("/").split("/") if part]


class StructureRef(BaseModel):
    """A compact reference to a structure, suitable for embedding in tool results."""

    id: int
    acronym: str
    name: str

    @classmethod
    def from_structure(cls, structure: Structure) -> StructureRef:
        return cls(id=structure.id, acronym=structure.acronym, name=structure.name)


class StructureMatch(BaseModel):
    """Result of resolving a user-supplied name/acronym to a structure."""

    query: str
    structure: StructureRef
    match_type: str = Field(
        description="How the query matched: 'id', 'acronym', 'name', or 'fuzzy'."
    )


class GeneInfo(BaseModel):
    """Metadata for a gene resolved against the Allen gene catalog."""

    id: int
    acronym: str
    name: str | None = None
    entrez_id: int | None = None
    organism_id: int | None = None


class StructureExpression(BaseModel):
    """Expression metrics for a gene within a single brain structure."""

    structure: str = Field(description="Full structure name.")
    acronym: str
    structure_id: int
    expression_energy: float | None = Field(
        default=None,
        description="Sum of expressing-pixel intensity normalized by structure volume.",
    )
    expression_density: float | None = Field(
        default=None,
        description="Fraction of the structure's pixels that express the gene.",
    )


class GeneExpressionResult(BaseModel):
    """Ranked gene-expression result returned by ``query_gene_expression``."""

    gene: GeneInfo
    species: str
    section_data_set_id: int = Field(
        description="The Allen experiment (SectionDataSet) the metrics were computed from."
    )
    plane_of_section: str | None = Field(
        default=None, description="Sectioning plane of the chosen experiment."
    )
    experiments_available: int = Field(
        description="Number of usable experiments for this gene (only one is ranked)."
    )
    top_structures: list[StructureExpression] = Field(
        description="Structures ranked by expression energy (descending)."
    )
    viewer_url: str | None = Field(
        default=None, description="Allen Brain Atlas web viewer link for the experiment."
    )
    notes: list[str] = Field(
        default_factory=list, description="Caveats, e.g. how the experiment was chosen."
    )
