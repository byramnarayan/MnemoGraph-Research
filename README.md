# MnemoGraph-Research

Research fork of the MnemoGraph enterprise knowledge-graph backend (FastAPI, FalkorDB, Qdrant, PostgreSQL, Groq LLM).

## Research contributions in this repo

- **C1: derivation-aware security labels.** Facts the system derives (edges, inference-rule outputs IR-06/07/10) carry the join of their sources' labels; vector entries are stored as one view per clearance level; every retrieval path filters triples and paths by label. Code: `backend/app/services/security/`, `graph/repository.py`, `graph/inference_engine.py`, `vector/indexer.py`, `answer_service.py`.
- **C3: neural inference-channel audit and label repair.** For each protected attribute (decision outcome, action effectiveness, role-change reason) attacker models see exactly the clearance-L view of the graph and try to predict the hidden value: TF-IDF + logistic regression, gradient boosting over evidence structure, a fine-tuned DistilBERT text attacker, a relational GCN graph attacker, and their late fusion. The measured *inference advantage* (attacker accuracy minus majority-class accuracy) drives a greedy schema-level repair that raises the fewest field or relation labels needed. Code: `backend/app/services/security/inference_audit.py`, `inference_attackers.py`; experiment: `backend/experiments/run_audit.py`, `run_c3_benchmark.py`.
- An earlier contribution, C2 (clearance-bounded claim attribution), was removed; it is in the git history.
- Clearance is taken from the logged-in user, never raised by the request body.

Flag in `backend/app/core/config.py`: `security_label_propagation` (C1). C3 runs offline and writes labels that C1 enforces.

## Experiments

`backend/experiments/` holds the dataset loader (with the assumed label policy), benchmark, runner, analysis and the C3 audit. Results are in `backend/experiments/results/`. The test dataset (Aarohan Digital Networks, synthetic) is not included.

```
cd backend
pytest tests/unit
python experiments/run_load.py <dataset dir>
python experiments/run_experiment.py <dataset dir> --nollm
python experiments/analyze.py experiments/results/responses_nollm.jsonl
OMP_NUM_THREADS=1 python experiments/run_audit.py <dataset dir>      # C3 audit + repair (+ BERT/R-GCN, ~1-2 h on CPU)
python experiments/run_c3_benchmark.py <dataset dir>                  # benchmark on the repaired graph
```

## Configuration

Create `backend/.env` with your own database, Qdrant, FalkorDB and Groq settings. Never commit it; it is ignored by `.gitignore`.
