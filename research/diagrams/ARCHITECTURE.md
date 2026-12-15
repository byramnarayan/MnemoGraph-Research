# Architecture and workflow diagrams

Diagrams are Mermaid and render on GitHub. Component names match the code under `backend/app/`.

## 1. MnemoGraph with C1 and C3

```mermaid
flowchart LR
  subgraph Offline
    DS[(Aarohan records)] --> LD[aarohan_loader + label policy]
    AUD["C3 audit: attackers on clearance views"] --> REP[C3 schema-level label repair]
    REP -- "raised field / relation labels" --> LD
    LD --> WP["Write path: GraphRepository.upsert_universal_edge (C1 edge labels)"]
    WP --> IE["Inference engine IR-06/07/10 (C1 labels = join of premises)"]
    WP --> VX["Vector indexer (C1 per-level views)"]
  end
  subgraph Stores
    FK[(FalkorDB graph)]
    QD[(Qdrant vectors, bge-small 384d)]
  end
  IE --> FK
  WP --> FK
  VX --> QD
  subgraph Online
    U[User login → clearance] --> API["POST /api/v1/answers (clearance may only be lowered)"]
    API --> AS[AnswerService: intent FACTUAL / RELATIONAL / CAUSAL]
    AS --> QD
    AS --> FK
    AS --> FL["C1 filters: dominates(clearance, label) on every triple and path"]
    FL --> LLM[Groq gpt-oss-120b, or no-LLM context dump]
    LLM --> ANS[Answer]
  end
  FK -. clearance views .-> AUD
```

## 2. Experiment workflow

```mermaid
flowchart TB
  A[datasets.zip] --> Q[data_quality.py → data_quality.json]
  A --> L1[run_load.py → aarohan_base, aarohan_c1]
  L1 --> EA[run_experiment.py --nollm → B0, C1]
  L1 --> AB[run_c1_ablation.py → A1 node labels only]
  A --> AU[run_audit.py → P0/P1 fast audit, greedy repair, deep audit]
  AU --> RB[run_repair_baselines.py → random / raise-all / leave-one-out]
  AU --> BL[run_bert_maxlen.py → 512-token ablation]
  AU --> IS[c3_input_stats.py → token lengths]
  AU --> CB[run_c3_benchmark.py → load P1, P1+R; 70-question benchmark]
  EA & AB & CB --> AN[analyze.py → *_summary.json]
  AN & AU & RB & BL & IS & Q --> T[make_research_tables.py → research/results/RESULTS.md]
```

## 3. How a field-level label is materialised (C3 → C1)

```mermaid
flowchart LR
  D["Decision DEC-0001 (Internal)"] -- HAS_ATTRIBUTE --> O["Attribute DEC-0001.outcome (Confidential)"]
  D -- HAS_ATTRIBUTE --> R["Attribute DEC-0001.rationale (Confidential, added by repair)"]
  D -- MADE_BY --> P["Person (Internal)"]
  D -- ABOUT --> PR["Project (Internal)"]
```

An Internal user sees the decision, its maker and its project, but not the outcome or the
rationale. Because the record itself stays Internal whatever the outcome, its presence no longer
reveals the outcome (the existence channel of policy P0).
