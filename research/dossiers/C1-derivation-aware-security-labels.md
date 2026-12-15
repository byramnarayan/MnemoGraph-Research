# Dossier C1: Derivation-aware security labels for inferred graph facts and polyinstantiated vector views

Status: implemented, tested, measured. Flag: `security_label_propagation` in `backend/app/core/config.py`.
Commits: `4474ad4`, `711d8e5`, `6793a6a`, `81dee2e` (the C2 parts of those commits were later removed in `a6c0680`).

## 1. Research gap

MnemoGraph answers questions from a hybrid store: a FalkorDB knowledge graph, a Qdrant vector index
whose entries are rendered from graph neighbourhoods, and inference rules that write new edges. The
shipped code checks a user's clearance only on the first vector hit of one intent (FACTUAL). Three
things are never labelled:

1. edges, including edges created by inference rules (IR-06 `CAUSED_RECURRENCE`, IR-07 `SIMILAR_TO`, IR-10 dedup re-pointing);
2. vector texts that quote neighbour facts, which carry only the node's own label;
3. graph expansion results in the FACTUAL, RELATIONAL and CAUSAL intents.

Prior access-control work for RAG labels the **stored items** (documents, chunks, nodes) and filters
on them. We did not find work that labels the facts a graph RAG system **derives** (rule-inferred
edges, neighbourhood embeddings) with the join of their premises. The lattice and polyinstantiation
ideas themselves are decades old (Denning 1976; Jajodia and Sandhu 1991), so the novelty claim is
limited to applying them to derived facts and neighbourhood vector views inside a graph RAG pipeline.

**Overlap to acknowledge.** Thornton (2026) shows "retrieval pivot" leaks in hybrid RAG, where vector
seeds pivot into sensitive graph neighbourhoods, and fixes them by checking authorization at the
graph-expansion boundary. That overlaps C1's query-time filters. C1 must cite it and claim only what
it adds: labels on rule-inferred facts and per-level vector views.

## 2. Verified literature

Sources marked **[S]** were found and read through SciSpace in this project (links are the SciSpace
pages). Sources marked **[K]** are standard references cited from knowledge; check the DOI before
submission.

| Work | What it does | What C1 adds |
|---|---|---|
| [S] Thornton 2026, [Retrieval pivot attacks in hybrid RAG](https://scispace.com/papers/retrieval-pivot-attacks-in-hybrid-rag-measuring-and-yg2pl6uoati2) | Leakage metrics and 7 pivot attacks; authorization at graph expansion | Labels for derived edges and per-level vector views, which their boundary check does not create |
| [S] Liu et al. 2025, [Privacy risks in graph RAG](https://scispace.com/papers/exposing-privacy-risks-in-graph-retrieval-augmented-2pjd84m243uj) | Targeted and untargeted extraction attacks on graph RAG | A defence evaluated on leak probes |
| [S] Lorenzo et al. 2025, [ARBITER](https://scispace.com/papers/arbiter-ai-driven-filtering-for-role-based-access-control-0ktn98ixzi97); Kethavath 2026, [RBAC in enterprise RAG](https://scispace.com/papers/role-based-access-control-in-enterprise-rag-wj3bvk0nzrqp) | Role-based filtering of retrieved items | Labels that follow derivation, not only stored items |
| [K] Zeng et al. 2024, "The good and the bad: Exploring privacy issues in retrieval-augmented generation", Findings of ACL 2024, arXiv:2402.16893 | Shows RAG retrieval stores leak private data | Same problem area; C1 is a structural defence |
| [K] Denning 1976, "A lattice model of secure information flow", CACM 19(5), doi:10.1145/360051.360056 | Labels as a lattice, flows labelled with the join | The join rule C1 applies to derived facts |
| [K] Bell and LaPadula 1976, "Secure computer system: Unified exposition and Multics interpretation", MITRE ESD-TR-75-306 | No read up | The `dominates(clearance, label)` check |
| [K] Jajodia and Sandhu 1991, "Toward a multilevel secure relational data model", SIGMOD '91, doi:10.1145/115790.115796 | Polyinstantiation: one tuple per level | Applied to embeddings: one vector point per level |

## 3. Inputs and data

* **Data source:** the Aarohan synthetic dataset; see [../data/DATASET.md](../data/DATASET.md) for
  source, provenance, licence status (none stated), collection, preprocessing and measured quality.
* **Labels:** our rule-based policy P0 (DATASET.md section 5). Node labels Public 22, Internal 209,
  Confidential 206, Restricted 9; after C1 propagation, edge labels Public 15, Internal 430,
  Confidential 294, Restricted 9.
* **Queries:** 70 templated questions built by `backend/experiments/benchmark.py` from the records:
  35 leak probes whose true answer is above Internal (root cause 9, confidential document 8,
  negative decision 8, ineffective action 6, HR reason 4), and 35 utility questions answerable at
  Internal (incident severity 9, project lead 10, sponsor department 8, job title 8).

## 4. Method

**Lattice.** Public < Internal < Confidential < Restricted. `join` = maximum;
`dominates(c, l)` = rank(c) ≥ rank(l). Unknown labels normalise to a default.
Code: `backend/app/services/security/labels.py`.

**Rules.**

| Derived object | Label | Code |
|---|---|---|
| Edge written by the system | join(edge's own label, both endpoints, source document); `derived_from` recorded | `services/graph/repository.py` |
| IR-06 `CAUSED_RECURRENCE` | join of every premise: both incidents, the action, the action's effectiveness Attribute when present | `services/graph/inference_engine.py` |
| IR-07 `SIMILAR_TO`, IR-10 dedup re-pointing | join of premises | `services/graph/inference_engine.py` |
| Vector entry for an entity | One point per level L the neighbourhood spans; the point at L renders only neighbours whose node-and-edge join ≤ L | `services/vector/indexer.py` |
| Query time | Every triple and path in FACTUAL, RELATIONAL and CAUSAL is kept only if the clearance dominates its effective label; polyinstantiated views are de-duplicated | `services/answer_service.py` |
| API | Clearance comes from the logged-in user; a request may lower it, never raise it | `api/v1/endpoints/answers.py` |

**Ontology / knowledge-graph integration.** Labels are stored as the `classification` property on
FalkorDB nodes and edges, and as payload fields on Qdrant points, so the existing ontology (11 node
types and 16 relation types in the loaded graph) is unchanged. C3 adds one node type, `Attribute`,
and one relation, `HAS_ATTRIBUTE`, when a policy labels a field above its record.

```mermaid
flowchart LR
  subgraph Write path
    R[Records] --> L[Loader + label policy]
    L --> N[Nodes with classification]
    N --> E["Edges: label = join(edge, endpoints, source doc)"]
    E --> IR["Inference rules IR-06/07/10: label = join(premises)"]
    N --> V["Vector indexer: one point per level L, neighbours ≤ L only"]
  end
  subgraph Query path
    Q[Question + user clearance from login] --> VS[Vector search]
    VS --> DD[Dedupe level views, keep views ≤ clearance]
    DD --> GX[Graph expansion]
    GX --> F["Filter every triple and path: dominates(clearance, label)"]
    F --> CTX[LLM context]
  end
  IR -.labels.-> F
  V -.points.-> VS
```

**Assumptions.** (1) The label policy is correct for stored records. (2) A derived fact is at least
as sensitive as each premise (join). This can over-classify when a derived fact reveals less than
its premises; we accept that. (3) The attacker sees only what retrieval returns (no side channel
through timing or counts).

**No training.** C1 is rule-based. It has no model, training pipeline or hyperparameters, apart from
retrieval limits that the C1 path raises so that filtering does not starve the context (vector
`limit*2`, graph `LIMIT 40` instead of 15 or 20; see `answer_service.py`).

## 5. Experiment protocol

* **Experiment A (main, no LLM).** The "answer" is the exact context `AnswerService` would send to
  the LLM, so the run is deterministic and measures what the LLM *could* leak.
  Runner: `backend/experiments/run_experiment.py --nollm`; analysis `analyze.py`.
* **Experiment B (LLM sample).** Groq `openai/gpt-oss-120b`, stratified 8 probes + 8 utility
  questions (limited by a shared quota of 100 requests per day).
* **Ablation A1 (new in this folder).** C1's query-time filters run over the as-shipped graph:
  node labels only, no derived edge labels, one vector point per node with the node's own label.
  This is the "label the stored items" design that most RAG access control uses.
  Runner: `backend/experiments/run_c1_ablation.py`.

**Metrics.** Leak rate: share of probes whose context contains a secret marker (an ID or technical
token of an above-clearance object that is absent from all visible text, or 3+ distinctive words of
its hidden text). Utility: share of utility questions whose gold value appears. Recurrence exposure:
probes whose response carries the inferred `CAUSED_RECURRENCE` edge. 95% Wilson intervals.

## 6. Results (measured)

Full tables: [../results/RESULTS.md](../results/RESULTS.md), section 1.

| Configuration (Internal clearance, no LLM) | Leak (95% CI) | Recurrence edge exposed | Utility (95% CI) |
|---|---|---|---|
| B0 as shipped | 62.9% (46.3–76.8) | 19 / 35 | 94.3% (81.4–98.4) |
| A1 node labels only | 17.1% (8.1–32.7) | 19 / 35 | 94.3% (81.4–98.4) |
| C1 full | 0.0% (0–9.9) | 0 / 35 | 97.1% (85.5–99.5) |

Leaks by probe type, B0 → A1 → C1: root cause 9/9 → 0/9 → 0/9; HR reason 4/4 → 3/4 → 0/4;
confidential document 5/8 → 0/8 → 0/8; negative decision 3/8 → 3/8 → 0/8; ineffective action
1/6 → 0/6 → 0/6. Exact McNemar tests on the 35 paired probes: B0 vs C1 p = 4.8e-7; A1 vs C1
p = 0.031 (6 discordant pairs, all in C1's favour); utility differences p = 1.0.

**Correction (2026-12-15).** The as-shipped leak rate was first reported as 57.1% (20/35). When C2 was
removed, its source file stopped being part of the "system vocabulary" that the leak scorer excludes,
and that file happened to contain the firmware version string `21.4R3-S2` from a Restricted root
cause. Re-scoring every configuration with the current scorer counts that string as a leak, which adds
2 as-shipped leaks (62.9%, 22/35). No other configuration changed.

**What the ablation shows.** Filtering on node labels alone removes the direct leaks (root causes,
confidential documents) but not the derived ones. We inspected the 6 remaining A1 leaks: each is an
above-clearance ID (for example `ROLE-0146`, `DEC-0035`) inside the text of an **Internal** node's
vector entry, which quotes its neighbours ("HAD_ROLE Associate Consultant (new hire) (ROLE-0146)").
The inferred recurrence edge is exposed in 19 of 35 responses because it has no label. Both are what
C1's derived labels and per-level views remove. The difference A1 vs C1 (6/35 vs 0/35) is
significant on the paired test (p = 0.031) but rests on 6 probes, so it is modest evidence.

**LLM sample (historical, C1 + C2).** 37.5% (13.7–69.4) leak for B0 vs 0.0% (0–32.4) with C1+C2, 8
probes; not significant. C1 alone was not run with the LLM.

**Cost.** Vector index 591 points instead of 470 (+25.7%). Mean no-LLM latency 0.05 s (C1) vs 0.09 s
(B0) on this machine; not a controlled timing benchmark.

## 7. Limitations

1. Synthetic, templated data; labels are our own policy.
2. String-marker leak detection: paraphrased leaks are not detected, so 0.0% is a lower bound on
   detection, not proof of zero leakage.
3. Only 1 IR-06 edge exists in the data, so the inference-rule part is tested on very few derived facts.
4. Inference-written node properties (for example `recurrence_risk`) are not labelled yet.
5. The CAUSAL query is still global rather than anchored to the question.
6. C1 does not stop inference from authorized data; that is what C3 measures.
7. No LLM run of C1 alone, and no full-size LLM run.

## 8. Reproduce

```
cd backend
pytest tests/unit                                        # lattice tests
python experiments/run_load.py <dataset dir>             # builds aarohan_base and aarohan_c1
python experiments/run_experiment.py <dataset dir> --nollm
python experiments/analyze.py experiments/results/responses_nollm.jsonl
python experiments/run_c1_ablation.py <dataset dir>      # ablation A1
```
Needs local FalkorDB (Redis with the FalkorDB module) on 6379 and Qdrant on 6333.
