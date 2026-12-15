# MnemoGraph research folder

This folder documents the research contributions built on the MnemoGraph code base for an IEEE
paper on secure graph retrieval-augmented generation. It contains only measured, reproducible
results. Every number in [results/RESULTS.md](results/RESULTS.md) is generated from JSON files in
`backend/experiments/results/` by `backend/experiments/make_research_tables.py`.

## Contents

| Path | What it holds |
|---|---|
| [data/DATASET.md](data/DATASET.md) | Dataset card: source, provenance, licence status, collection, preprocessing, label policy, measured quality checks |
| [dossiers/C1-derivation-aware-security-labels.md](dossiers/C1-derivation-aware-security-labels.md) | C1: labels on derived graph facts and per-level vector views |
| [dossiers/C3-inference-channel-audit-and-label-repair.md](dossiers/C3-inference-channel-audit-and-label-repair.md) | C3: DistilBERT / R-GCN inference attackers and schema-level label repair |
| [dossiers/C2-claim-attribution-DROPPED.md](dossiers/C2-claim-attribution-DROPPED.md) | C2: removed; historical results only |
| [diagrams/ARCHITECTURE.md](diagrams/ARCHITECTURE.md) | System, experiment-workflow and label-materialisation diagrams |
| [results/RESULTS.md](results/RESULTS.md) | All result tables, generated |
| [REFERENCES.md](REFERENCES.md) | Bibliography with verification status |

## The contributions in one paragraph each

**C1, derivation-aware security labels.** Facts the system creates (edges, rule-inferred edges,
neighbourhood vector texts) get the join of their sources' labels, vector entries are kept as one
view per clearance level, and every retrieval path filters on these labels. Claim: the application
of lattice joins and polyinstantiation to derived facts in graph RAG, not the theory itself.

**C3, inference-channel audit and label repair.** For each protected attribute, attackers trained
on exactly what an Internal user can see try to predict the hidden value. Their measured advantage
over guessing drives a greedy search for the fewest schema-level labels to raise, and C1 enforces
the result. Claim: pairing clearance-view text and graph attackers with a repair that the retrieval
layer enforces. The attacker models themselves are standard.

## Headline results (measured)

Leak and utility benchmark, no LLM, Internal clearance, 35 probes and 35 utility questions:

| Configuration | Leak (95% CI) | Inferred edge exposed | Utility (95% CI) |
|---|---|---|---|
| As shipped | 62.9% (46.3–76.8) | 19/35 | 94.3% (81.4–98.4) |
| Ablation: node labels only | 17.1% (8.1–32.7) | 19/35 | 94.3% (81.4–98.4) |
| C1 | 0.0% (0–9.9) | 0/35 | 97.1% (85.5–99.5) |
| C1 + C3 repaired policy | 0.0% (0–9.9) | 0/35 | 97.1% (85.5–99.5) |

Best attacker advantage over the majority-class prior (points), Internal viewer:

| Target | Record-level policy P0 | Attribute-level P1 | Repaired P1+R |
|---|---|---|---|
| Decision outcome (46) | +76.1 | +76.1 | +10.9 (CI −6.5 to 28.3) |
| Action effectiveness (70) | +18.6 | ≤ 0 | ≤ 0 |
| Role-change reason (159) | +0.6 | +28.9 | +3.1 |
| Facts visible to Internal | 1,536 | 2,274 | 1,918 |

Repair baselines: the greedy 4-key repair reaches a worst advantage of +6.5 points while hiding 356
facts; 20 random 4-key repairs average +71.0 (none under 5 points); raising all 35 candidate keys
reaches 0 but hides 1,663 facts.

The as-shipped figure was corrected from 57.1% to 62.9%; see the C1 dossier.

## What the evidence does and does not support

It supports a workshop or conference paper on secure graph RAG with a controlled, synthetic
evaluation. It does not support claims about real deployments. The main threats, stated in every
dossier:

1. The dataset is synthetic, heavily templated (4 distinct decision rationales for 46 decisions) and
   has no licence statement.
2. We wrote the security label policy ourselves.
3. Samples are small (35 probes; 46, 70 and 159 C3 targets), so intervals are wide.
4. Leak detection matches strings; paraphrased leaks are not detected.
5. The LLM was used only on an 8-probe sample because of a 100-requests-per-day quota.
6. C3's attackers are a lower bound: DistilBERT sees at most 192 tokens and no LLM or DeBERTa
   attacker was run.

## Reproduce everything

From `backend/`, with the dataset unpacked at `<ds>`, Redis with the FalkorDB module on port 6379 and
Qdrant on 6333 (no cloud services are needed or used):

```
python experiments/data_quality.py <ds>
python experiments/run_load.py <ds>
python experiments/run_experiment.py <ds> --nollm
python experiments/analyze.py experiments/results/responses_nollm.jsonl
python experiments/run_c1_ablation.py <ds>
OMP_NUM_THREADS=1 python experiments/run_audit.py <ds>
python experiments/run_c3_benchmark.py <ds>
OMP_NUM_THREADS=1 python experiments/run_repair_baselines.py <ds>
OMP_NUM_THREADS=4 python experiments/run_bert_maxlen.py <ds>
python experiments/c3_input_stats.py <ds>
python experiments/make_research_tables.py
pytest tests/unit
```

Hardware used: a 4-core CPU container, no GPU. The full C3 deep audit took about 1 to 1.5 hours.

## Next steps that would most strengthen the paper

1. A second dataset with labels set by someone other than the authors.
2. A full-size LLM run (all 70 questions) and an LLM attacker in C3.
3. A paraphrase-aware leak detector beside the string markers.
4. Selecting the repair on one set of folds and reporting it on held-out folds.
