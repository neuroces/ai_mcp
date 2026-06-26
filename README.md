# Allen Brain MCP

> **Reusable ecosystem infrastructure — a domain-specific [MCP](https://modelcontextprotocol.io)
> server that turns a public scientific data API into LLM-callable tools, designed so any
> institution can fork it for their own data source.**

An [MCP](https://modelcontextprotocol.io) server that exposes the
[Allen Institute for Brain Science](https://portal.brain-map.org/) data APIs to Claude
(and any MCP client) as natural-language-callable tools — **no API key required**.

Ask a neuroscience question in plain English; Claude answers using live Allen Institute
data through three focused tools:

| Tool | Question it answers |
| --- | --- |
| `query_gene_expression` | *Where in the mouse brain is gene **Gabra1** expressed?* |
| `search_connectivity` | *Where does **VISp** project to?* |
| `get_cell_type_taxonomy` | *What GABAergic cell types are in the mouse brain?* |

## Quickstart

Requires **Python 3.10+**. Using [`uv`](https://docs.astral.sh/uv/) is recommended.

```bash
git clone https://github.com/cechava/allen-brain-mcp
cd allen-brain-mcp
uv sync                       # gene-expression + connectivity (dependency-light core)
uv sync --extra taxonomy      # also enable the ABC Atlas cell-type tool
uv run allen-brain-mcp        # start the MCP server over stdio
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

Restart Claude Desktop, then ask: *"What tools does the allen-brain server expose?"*
The `server_info` tool confirms the connection. More prompts in
[`examples/sample_queries.md`](examples/sample_queries.md).

## The three tools

### `query_gene_expression`

Finds the structures where a gene is most strongly expressed, using Allen ISH data.

| Parameter | Default | Description |
| --- | --- | --- |
| `gene_symbol` | — | Gene symbol, e.g. `"Gabra1"` (case-insensitive) |
| `species` | `"mouse"` | Currently mouse only |
| `top_n` | `20` | Number of top structures by expression energy |
| `structures` | `None` | Optional list of structure names/acronyms to restrict to |

> *"Where is Gabra1 expressed in the mouse brain?"*
>
> ```
> Gene: Gabra1 (gamma-aminobutyric acid (GABA) A receptor, subunit alpha 1)
> Experiment 72340131 (coronal), 1 of 13 available
> Top structures by expression energy:
>   PTLp4      32.2    Posterior parietal association areas, layer 4
>   SSp-m2/3   31.1    Primary somatosensory area, mouth, layer 2/3
>   VISam5     31.0    Anteromedial visual area, layer 5
>   ...
> ```

### `search_connectivity`

Finds the structures an injection site projects to, using Allen Mouse Connectivity
anterograde tracer data, averaged over the strongest injection experiments.

| Parameter | Default | Description |
| --- | --- | --- |
| `injection_structure` | — | Structure injected, e.g. `"VISp"` |
| `top_n` | `20` | Number of top target structures |
| `hemisphere` | `"both"` | `left`, `right`, or `both` |
| `primary_only` | `True` | Restrict to experiments whose *primary* injection is this structure |

> *"Where does VISp project to?"*
>
> ```
> Injection: VISp (Primary visual area), averaged over 5 of 283 experiments
> Top targets by normalized projection volume:
>   fiber tracts  1.06
>   CP            0.59    Caudoputamen
>   VISl          0.41    Lateral visual area
>   VISpor        0.37    Postrhinal area
>   RSPd          0.29    Retrosplenial area, dorsal part
>   LGd           0.24    Dorsal lateral geniculate nucleus
> ```

### `get_cell_type_taxonomy`

Browses the Allen Brain Cell (ABC) Atlas whole-mouse-brain transcriptomic taxonomy
(**class → subclass → supertype → cluster**, `CCN20230722`). Requires the
`[taxonomy]` extra; the first call downloads light annotation CSVs from the ABC S3
bucket (cached; location configurable via `ALLEN_MCP_ABC_CACHE_DIR`).

| Parameter | Default | Description |
| --- | --- | --- |
| `region` | `None` | Best-effort match on region tokens in cell-type names (see limitations) |
| `level` | `"subclass"` | `class`, `subclass`, `supertype`, or `cluster` |
| `neurotransmitter` | `None` | e.g. `"GABA"`, `"Glut"`, `"Dopa"` |
| `limit` | `50` | Max nodes returned, ranked by cell count |

> *"What GABAergic subclasses are in the mouse brain?"*
>
> ```
> Level: subclass (CCN20230722), 157 matching
>   053 Sst Gaba     67,388 cells   parent: 07 CTX-MGE GABA
>   046 Vip Gaba     62,447 cells   parent: 06 CTX-CGE GABA
>   049 Lamp5 Gaba   54,484 cells   parent: 06 CTX-CGE GABA
>   052 Pvalb Gaba   42,314 cells   parent: 07 CTX-MGE GABA
>   ...
> ```

## Architecture

```
                                  ┌─────────────────────────────────────────┐
                                  │            allen-brain-mcp                │
                                  │              (FastMCP, stdio)             │
  MCP client                      │                                          │
  (Claude   ) ⇄ JSON-RPC/stdio ⇄  │  @mcp.tool() server.py                   │
                                  │       │                                  │
                                  │       ├── tools/gene_expression.py ──┐    │
                                  │       ├── tools/connectivity.py ─────┤    │
                                  │       └── tools/cell_types.py ──┐    │    │
                                  │            rma.py + structures.py│    │    │
                                  └─────────────────┬───────────────┼────┼────┘
                                                    │ httpx         │    │ httpx
                                                    ▼               ▼    ▼
                                        ABC Atlas (S3)        Allen RMA REST API
```

- **Framework:** the official `mcp` Python SDK's high-level `FastMCP` API. Tools are
  plain typed functions decorated with `@mcp.tool()`; their JSON schemas are generated
  from type hints + docstrings.
- **Transport:** stdio (default). A streamable-HTTP transport for hosted use is a natural
  next step.
- **Data access:** raw HTTP against the Allen RMA REST API via `httpx` — no API key, no
  auth, no heavy dependencies. Shared internals: `rma.py` (paginating RMA client) and
  `structures.py` (a cached name/acronym → structure-ID resolver so users can say
  "hippocampus" or "VISp"). The ABC Atlas taxonomy tool isolates its one heavier
  dependency (`abc_atlas_access` + pandas) behind the optional `[taxonomy]` extra and a
  lazy import, so the gene-expression and connectivity tools stay light.

## Deploy this for your own data source

The **RMA HTTP client + structure-name resolver + FastMCP tool pattern is a template**.
To wrap *any* REST / SQL / S3 data source as MCP tools:

1. **Swap the data layer.** Replace `rma.py` with a thin client for your source (REST,
   SQL, an S3 dataset like the ABC Atlas, etc.). Keep the pagination/retry discipline.
2. **Keep the resolver pattern.** If your domain has human-friendly names mapping to IDs
   (like brain structures), cache that lookup once in-process — see `structures.py`.
3. **Write typed tool functions** in `tools/`, returning Pydantic models for clean,
   LLM-digestible output. Rank and summarize; don't dump raw rows.
4. **Register them** in `server.py` with `@mcp.tool()` and ship.

This is the "reusable ecosystem infrastructure" idea: a domain-specific MCP server any
institution can fork to expose its own data source to LLMs.

## Testing

```bash
uv run --extra dev pytest -m "not live"            # fast, offline, fixture-backed
uv run --extra dev --extra taxonomy pytest -m live # hits the real Allen APIs
```

Unit tests replay recorded Allen JSON fixtures via `respx` (no network in CI). A small
`@pytest.mark.live` suite hits the real APIs to catch upstream drift, and is run
manually/nightly rather than in CI.

## Limitations

- **Mouse only** for gene expression in v1 (human Brain Atlas is a possible extension).
- **Gene-expression ranking** reflects a single representative experiment (coronal
  preferred); use the `structures` filter to focus on regions of interest.
- **Connectivity** averages over the strongest injection experiments and ranks against
  the standard summary-structure set (so coarse parents like `root`/`grey` are excluded).
- **Cell-type `region` filter** is best-effort: the ABC transcriptomic taxonomy is not
  spatially indexed, so `region` matches anatomical tokens embedded in cell-type names
  rather than performing true spatial localization. Marker genes are not part of the ABC
  WMB taxonomy metadata and are not returned in v1.
- The Allen connectivity *service* endpoint is intermittently flaky; the client retries
  transient errors automatically.

## Attribution & license

Data provided by the [Allen Institute for Brain Science](https://alleninstitute.org/).
This project is not affiliated with or endorsed by the Allen Institute. Please follow the
Allen Institute [citation policy](https://alleninstitute.org/legal/citation-policy/) and
[terms of use](https://alleninstitute.org/legal/terms-use/) when using their data.

Licensed under the [MIT License](LICENSE).
