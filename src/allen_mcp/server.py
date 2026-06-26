"""FastMCP application entry point for the Allen Brain MCP server.

Wires up a FastMCP app over stdio and registers the science tools. Tool logic
lives in ``allen_mcp.tools``; thin wrappers here expose only the user-facing
parameters (hiding injected dependencies) so the generated MCP schemas stay clean.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from allen_mcp import __version__
from allen_mcp.models import (
    CellTypeTaxonomyResult,
    ConnectivityResult,
    GeneExpressionResult,
)
from allen_mcp.tools.cell_types import get_cell_type_taxonomy as _get_cell_type_taxonomy
from allen_mcp.tools.connectivity import search_connectivity as _search_connectivity
from allen_mcp.tools.gene_expression import query_gene_expression as _query_gene_expression

mcp = FastMCP("allen-brain-mcp")


@mcp.tool()
def server_info() -> dict[str, object]:
    """Return basic information about this MCP server.

    A lightweight connectivity check that confirms the MCP client can reach the
    server and invoke a tool.
    """
    return {
        "name": "allen-brain-mcp",
        "version": __version__,
        "description": (
            "MCP server exposing Allen Institute for Brain Science data APIs "
            "as LLM-callable tools."
        ),
        "tools": [
            "query_gene_expression",
            "search_connectivity",
            "get_cell_type_taxonomy",
        ],
        "planned_tools": [],
    }


@mcp.tool()
def query_gene_expression(
    gene_symbol: str,
    species: str = "mouse",
    top_n: int = 20,
    structures: list[str] | None = None,
) -> GeneExpressionResult:
    """Find the brain structures where a gene is most strongly expressed.

    Uses Allen Institute in-situ hybridization (ISH) data: resolves the gene,
    selects a representative experiment (coronal preferred), and ranks structures
    by expression energy.

    Args:
        gene_symbol: Gene symbol, e.g. "Gabra1" (case-insensitive).
        species: Species to query. Currently only "mouse" is supported.
        top_n: Number of top structures (by expression energy) to return.
        structures: Optional list of structure names/acronyms (e.g. ["VISp",
            "hippocampal region"]) to restrict the results to.
    """
    return _query_gene_expression(
        gene_symbol=gene_symbol,
        species=species,
        top_n=top_n,
        structures=structures,
    )


@mcp.tool()
def search_connectivity(
    injection_structure: str,
    top_n: int = 20,
    hemisphere: str = "both",
    primary_only: bool = True,
) -> ConnectivityResult:
    """Find the structures an injection site projects to most strongly.

    Uses Allen Mouse Connectivity anterograde tracer data: resolves the injection
    structure, selects the strongest injection experiments, and ranks downstream
    target structures by mean normalized projection volume.

    Args:
        injection_structure: Structure name/acronym injected, e.g. "VISp".
        top_n: Number of top target structures to return.
        hemisphere: "left", "right", or "both" (the bilateral summary).
        primary_only: Restrict to experiments whose primary injection structure is
            the requested one.
    """
    return _search_connectivity(
        injection_structure=injection_structure,
        top_n=top_n,
        hemisphere=hemisphere,
        primary_only=primary_only,
    )


@mcp.tool()
def get_cell_type_taxonomy(
    region: str | None = None,
    level: str = "subclass",
    neurotransmitter: str | None = None,
    limit: int = 50,
) -> CellTypeTaxonomyResult:
    """Browse the ABC Atlas transcriptomic cell-type hierarchy for the mouse brain.

    Returns nodes of the whole-mouse-brain class → subclass → supertype → cluster
    taxonomy with parent/child links, CCN ids, cell counts, and neurotransmitter
    identities. Requires the optional 'taxonomy' extra; the first call downloads
    light annotation CSVs from the ABC Atlas S3 bucket.

    Args:
        region: Best-effort region filter matched against region tokens embedded in
            cell-type names (the taxonomy is not spatially indexed).
        level: Hierarchy level: class | subclass | supertype | cluster.
        neurotransmitter: Optional neurotransmitter filter, e.g. "GABA", "Glut".
        limit: Maximum number of nodes to return (ranked by cell count).
    """
    return _get_cell_type_taxonomy(
        region=region,
        level=level,
        neurotransmitter=neurotransmitter,
        limit=limit,
    )


def main() -> None:
    """Run the MCP server over stdio (the default transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
