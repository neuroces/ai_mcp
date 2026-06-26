"""FastMCP application entry point for the Allen Brain MCP server.

Milestone 1 scaffold: this module wires up a FastMCP app over stdio with a single
stub tool (`server_info`) used to verify the end-to-end pipe with an MCP client
(e.g. Claude Desktop). The three real tools — gene expression, cell-type taxonomy,
and connectivity — are registered here in later milestones.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from allen_mcp import __version__

mcp = FastMCP("allen-brain-mcp")


@mcp.tool()
def server_info() -> dict[str, object]:
    """Return basic information about this MCP server.

    A lightweight connectivity check that confirms the MCP client can reach the
    server and invoke a tool. Lists the tools that will be available as the
    project matures.
    """
    return {
        "name": "allen-brain-mcp",
        "version": __version__,
        "description": (
            "MCP server exposing Allen Institute for Brain Science data APIs "
            "as LLM-callable tools."
        ),
        "status": "scaffold",
        "planned_tools": [
            "query_gene_expression",
            "get_cell_type_taxonomy",
            "search_connectivity",
        ],
    }


def main() -> None:
    """Run the MCP server over stdio (the default transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
