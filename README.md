# MnemoGraph-Research

Research fork of the MnemoGraph enterprise knowledge-graph backend (FastAPI, FalkorDB, Qdrant, PostgreSQL, Groq LLM).

## Research contributions in this repo

- **C1: derivation-aware security labels.** Facts the system derives (edges, inference-rule outputs IR-06/07/10) carry the join of their sources' labels; vector entries are stored as one view per clearance level; every retrieval path filters triples and paths by label. Code: `backend/app/services/security/`, `graph/repository.py`, `graph/inference_engine.py`, `vector/indexer.py`, `answer_service.py`.
- **C2: clearance-bounded claim attribution.** Answers are split into claims; a claim is kept only if evidence the user is cleared to see supports it. Code: `backend/app/services/answer_validation/claim_attributor.py`.
- Clearance is taken from the logged-in user, never raised by the request body.

Flags in `backend/app/core/config.py`: `security_label_propagation`, `claim_attribution`, `claim_attribution_use_llm`.

## Experiments

`backend/experiments/` holds the dataset loader (with the assumed label policy), benchmark, runner, analysis and the C2 injection test. Results are in `backend/experiments/results/`. The test dataset (Aarohan Digital Networks, synthetic) is not included.

```
cd backend
pytest tests/unit
python experiments/run_load.py <dataset dir>
python experiments/run_experiment.py <dataset dir> --nollm
python experiments/analyze.py experiments/results/responses_nollm.jsonl
```

## Configuration

Create `backend/.env` with your own database, Qdrant, FalkorDB and Groq settings. Never commit it; it is ignored by `.gitignore`.
