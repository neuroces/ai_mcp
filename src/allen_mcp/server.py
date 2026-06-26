"""FastMCP application entry point for the Allen Brain MCP server.

Wires up a FastMCP app over stdio and registers the science tools. Tool logic
lives in ``allen_mcp.tools``; thin wrappers here expose only the user-facing
parameters (hiding injected dependencies) so the generated MCP schemas stay clean.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from allen_mcp import __version__
from allen_mcp.models import GeneExpressionResult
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
        "tools": ["query_gene_expression"],
        "planned_tools": ["get_cell_type_taxonomy", "search_connectivity"],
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


def main() -> None:
    """Run the MCP server over stdio (the default transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
