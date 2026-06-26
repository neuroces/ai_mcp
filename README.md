# Allen Brain MCP

> **Reusable ecosystem infrastructure — a domain-specific [MCP](https://modelcontextprotocol.io)
> server that turns a public scientific data API into LLM-callable tools, designed so any
> institution can fork it for their own data source.**

An [MCP](https://modelcontextprotocol.io) server that exposes the
[Allen Institute for Brain Science](https://portal.brain-map.org/) data APIs to Claude
(and any MCP client) as natural-language-callable tools — no API key required.

> ⚠️ **Status: early scaffold (v0.1.0).** The end-to-end MCP pipe works today via a
> `server_info` stub tool. The three science tools below are being built out
> incrementally (see [Roadmap](#roadmap)).

## What it is

Ask Claude a neuroscience question in plain English and have it answer using live Allen
Institute data. The server wraps the Allen [RMA REST API](http://api.brain-map.org/)
(and the ABC Atlas) and presents three focused tools:

| Tool | Question it answers |
| --- | --- |
| `query_gene_expression` | *Where in the mouse brain is gene **Gabra1** expressed?* |
| `get_cell_type_taxonomy` | *What cell types live in the hippocampus?* |
| `search_connectivity` | *Where does **VISp** project to?* |

## Quickstart

Requires **Python 3.10+**. Using [`uv`](https://docs.astral.sh/uv/) is recommended.

```bash
git clone https://github.com/cechava/allen-brain-mcp
cd allen-brain-mcp
uv sync                     # install runtime deps
uv run allen-brain-mcp      # starts the MCP server over stdio
```

### Add to Claude Desktop

Edit `claude_desktop_config.json` (see [`examples/claude_desktop_config.json`](examples/claude_desktop_config.json)):

```json
{
  "mcpServers": {
    "allen-brain": {
      "command": "uvx",
      "args": ["--from", "/ABSOLUTE/PATH/TO/allen-brain-mcp", "allen-brain-mcp"]
    }
  }
}
```

Restart Claude Desktop, then ask: *"What tools does the allen-brain server expose?"* —
the `server_info` tool confirms the connection.

## Architecture

```
MCP client (Claude)  ⇄  allen-brain-mcp (FastMCP, stdio)  ⇄  Allen RMA REST API
```

- **Framework:** the official `mcp` Python SDK's high-level `FastMCP` API. Tools are
  plain typed functions decorated with `@mcp.tool()`; the JSON schema is generated from
  type hints + docstrings.
- **Transport:** stdio (default). A streamable-HTTP transport for hosted use is planned.
- **Data access:** raw HTTP against the Allen RMA REST API via `httpx` — no API key, no
  auth, no heavy dependencies. The ABC Atlas taxonomy tool isolates its one extra
  dependency behind an optional `[taxonomy]` extra.

## Deploy this for your own data source

The RMA HTTP client + structure-name resolver + FastMCP tool pattern is a **template**.
To wrap *any* REST/SQL/S3 data source as MCP tools, swap the data layer and keep the
tool-registration scaffold. This is the "fork it for your institution" story — full guide
coming with v0.1.0.

## Roadmap

- [x] Scaffold + FastMCP stub server (proves the pipe end-to-end)
- [ ] RMA client + structure name↔ID resolver
- [ ] `query_gene_expression`
- [ ] `search_connectivity`
- [ ] `get_cell_type_taxonomy` (ABC Atlas hierarchy)
- [ ] README polish, examples, CI

## Attribution & license

Data provided by the [Allen Institute for Brain Science](https://alleninstitute.org/).
This project is not affiliated with or endorsed by the Allen Institute. Please follow the
Allen Institute [citation policy](https://alleninstitute.org/legal/citation-policy/) when
using their data.

Licensed under the [MIT License](LICENSE).
