# Sample queries

Natural-language prompts you can ask Claude (or any MCP client) once the
`allen-brain` server is connected, the tool each one routes to, and what comes back.

The arguments shown are what the LLM passes to the tool; you just ask in English.

---

## Gene expression → `query_gene_expression`

**"Where in the mouse brain is Gabra1 expressed?"**
→ `query_gene_expression(gene_symbol="Gabra1")`

```
Gene: Gabra1 — gamma-aminobutyric acid (GABA) A receptor, subunit alpha 1
Experiment 72340131 (coronal), 1 of 13 available
Viewer: https://mouse.brain-map.org/experiment/show/72340131
Top structures by expression energy:
  PTLp4      32.2    Posterior parietal association areas, layer 4
  SSp-m2/3   31.1    Primary somatosensory area, mouth, layer 2/3
  VISam5     31.0    Anteromedial visual area, layer 5
  SSp-tr4    31.0    Primary somatosensory area, trunk, layer 4
  SSp-bfd4   30.8    Primary somatosensory area, barrel field, layer 4
```

**"How strongly is Pvalb expressed in the visual cortex and hippocampus?"**
→ `query_gene_expression(gene_symbol="Pvalb", structures=["VISp", "Hippocampal region"])`

**"Give me the top 5 regions for Sst expression."**
→ `query_gene_expression(gene_symbol="Sst", top_n=5)`

---

## Connectivity → `search_connectivity`

**"Where does the primary visual area project to?"**
→ `search_connectivity(injection_structure="VISp")`

```
Injection: VISp (Primary visual area), averaged over 5 of 283 experiments
Hemisphere: both. Primary injection structure only: True
Top targets by normalized projection volume:
  fiber tracts  1.06
  CP            0.59    Caudoputamen
  VISl          0.41    Lateral visual area
  VISpor        0.37    Postrhinal area
  RSPd          0.29    Retrosplenial area, dorsal part
  LGd           0.24    Dorsal lateral geniculate nucleus
```

**"Show the top 10 left-hemisphere targets of the caudoputamen."**
→ `search_connectivity(injection_structure="caudoputamen", top_n=10, hemisphere="left")`

**"What does MOp project to, including non-primary injections?"**
→ `search_connectivity(injection_structure="MOp", primary_only=False)`

---

## Cell types → `get_cell_type_taxonomy`

Requires the `[taxonomy]` extra.

**"What GABAergic subclasses are in the mouse brain?"**
→ `get_cell_type_taxonomy(level="subclass", neurotransmitter="GABA")`

```
Level: subclass (CCN20230722), 157 matching
  053 Sst Gaba     67,388 cells   parent: 07 CTX-MGE GABA
  046 Vip Gaba     62,447 cells   parent: 06 CTX-CGE GABA
  049 Lamp5 Gaba   54,484 cells   parent: 06 CTX-CGE GABA
  052 Pvalb Gaba   42,314 cells   parent: 07 CTX-MGE GABA
```

**"List the top-level cell classes and how many cells each has."**
→ `get_cell_type_taxonomy(level="class")`

**"Show dopaminergic cell types."**
→ `get_cell_type_taxonomy(level="subclass", neurotransmitter="Dopa")`

**"What cortical cell-type subclasses are there?"**
→ `get_cell_type_taxonomy(level="subclass", region="CTX")`
*(best-effort: matches "CTX" tokens in cell-type names; the taxonomy is not spatially indexed.)*

---

## Connectivity check → `server_info`

**"What tools does the allen-brain server expose?"**
→ `server_info()` — returns the server name, version, and the list of available tools.
