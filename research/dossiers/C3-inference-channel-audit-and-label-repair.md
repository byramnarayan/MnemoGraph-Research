# Dossier C3: Neural inference-channel audit and schema-level label repair

Status: implemented, tested (5 unit tests), measured. Runs offline; it writes labels that C1 enforces.
Commits: `69338d1` (code), `f3153dc` (results); the ablations in this folder were added afterwards.
Code: `backend/app/services/security/inference_audit.py`, `inference_attackers.py`;
experiments: `backend/experiments/run_audit.py`, `run_c3_benchmark.py`, `run_repair_baselines.py`,
`run_bert_maxlen.py`, `c3_input_stats.py`.

## 1. Research gap

C1 stops a user at clearance L from **seeing** facts above L. It does not stop the user from
**working out** a hidden fact from facts they may see. That is the classic inference problem of
multilevel databases (Morgenstern 1987; Farkas and Jajodia 2002), which Thuraisingham (2025) argues
should now be attacked with machine learning. In a graph RAG store the channels are text (templates,
shared wording), structure (which neighbours exist) and existence (whether a record is visible at
all, when its label depends on its secret value).

Learned inference attacks exist for other settings: recovering deleted knowledge-graph edges from
structure (Bouguerra et al. 2026), inferring user attributes from KG-embedding recommendations
(Hayder 2026), and monitoring cumulative leakage in relational HR tables (Ayamga et al. 2026).
Document-sensitivity classifiers label a document from its own text (Sariçiçek and Dener 2026).
We did not find work that (a) trains text and graph attackers on exactly the clearance-L view of a
graph RAG store and (b) uses the measured attacker advantage to search for a label repair that the
retrieval layer then enforces. That pairing is the claimed contribution. The attackers themselves
(TF-IDF, gradient boosting, DistilBERT, R-GCN) are standard.

## 2. Verified literature

**[S]** = found and read through SciSpace in this project. **[K]** = standard reference cited from
knowledge; check the DOI before submission.

| Work | Method | Gap relative to C3 |
|---|---|---|
| [S] Bouguerra et al. 2026, [Link inference attack on privacy-preserving KGs](https://scispace.com/papers/link-inference-attack-on-privacy-preserving-knowledge-graphs-hc9zlyl3gpka) | Structural features, logistic regression, LightGBM; recovers deleted edges (up to 74%) | Structure only, no text, no defence |
| [S] Thuraisingham 2025, [Revisiting the inference problem in the era of AI](https://scispace.com/papers/revisiting-the-inference-problem-in-database-security-in-the-bqa0xai7huhn) | Review | No method or experiment |
| [S] Ayamga et al. 2026, [Inference attacks in Biba-based enterprise architecture](https://scispace.com/papers/investigating-inference-attack-vulnerabilities-in-biba-aiquqaaq64qz) | CRF, gradient boosting, adaptive differential privacy | Relational tables, no graph, text or RAG |
| [S] Hayder 2026, [Inferring sensitive attributes from KG embeddings](https://scispace.com/papers/inferring-sensitive-attributes-from-knowledge-graph-b3k19zjnpvvo) | KGE attacker, output randomisation | Recommender outputs, one attribute |
| [S] Thornton 2026, [Retrieval pivot attacks in hybrid RAG](https://scispace.com/papers/retrieval-pivot-attacks-in-hybrid-rag-measuring-and-yg2pl6uoati2) | Leakage metrics, 7 attacks | Direct exposure only, not inference |
| [S] Liu et al. 2025, [Privacy risks in graph RAG](https://scispace.com/papers/exposing-privacy-risks-in-graph-retrieval-augmented-2pjd84m243uj) | Extraction prompts | Extraction, not inference |
| [S] Sariçiçek and Dener 2026, [SACHN-DeBERTa](https://scispace.com/papers/sachn-deberta-v3-large-automated-document-security-0q0qwop058ew) | DeBERTa-v3 document security classifier | Labels one document from its own text |
| [K] Morgenstern 1987, "Security and inference in multilevel database and knowledge-base systems", SIGMOD '87, doi:10.1145/38713.38749 | Inference channels in MLS databases | Pre-ML, no graphs with text |
| [K] Farkas and Jajodia 2002, "The inference problem: A survey", SIGKDD Explorations 4(2), doi:10.1145/772862.772864 | Survey | Same |
| [K] Sanh et al. 2019, "DistilBERT, a distilled version of BERT", arXiv:1910.01108 | Text encoder used here | |
| [K] Schlichtkrull et al. 2018, "Modeling relational data with graph convolutional networks", ESWC 2018, doi:10.1007/978-3-319-93417-4_38 | R-GCN with basis decomposition, used here | |
| [K] Xiao et al. 2023, "C-Pack: Packaged resources to advance general Chinese embedding" (BGE models), arXiv:2309.07597 | bge-small node features | |

## 3. Inputs, data and labels

**Data source:** Aarohan synthetic dataset; full card in [../data/DATASET.md](../data/DATASET.md)
(provenance, no licence stated, collection by a seeded generator, measured quality checks).

**Prediction targets** (hidden attribute; viewer clearance = Internal):

| Target | Records | Classes (counts) | Group for cross-validation |
|---|---|---|---|
| Decision.outcome | 46 | positive 19, negative 16, neutral 11 | project (decision id if none) |
| Task.effectiveness | 70 | partially_effective 30, prevented_recurrence 15, ineffective 13, not_yet_assessed 12 | source incident or decision |
| RoleChange.reason | 159 | new_hire 44, promotion 44, restructure 40, lateral_move 31 | employee |

**Label policies compared.**

| Policy | Definition |
|---|---|
| P0 (record level, the C1 policy) | Negative decisions, ineffective tasks and all role changes are Confidential as whole records. The label depends on the secret value. |
| P1 (attribute level) | Those records are Internal; only the secret attribute is Confidential (`Decision.outcome`, `Decision.root_cause_analysis`, `Task.effectiveness`, `RoleChange.reason`). The RoleChange display name, which the loader had built from the reason, is replaced by the job title. Label no longer depends on the value. |
| P1+R (repaired) | P1 plus the keys found by the repair search: `Decision.rationale`, `Document.body`, `RoleChange.job_title`, `RoleChange.name` → Confidential. |

**Ontology integration.** A field labelled above its record is materialised as an `Attribute` node
(`{record}.{field}`) linked by `HAS_ATTRIBUTE`, so the unchanged C1 write path enforces field-level
labels. A relation labelled above its endpoints becomes an intermediate `Relation` node. The IR-06
rule was extended to read the effectiveness Attribute so its label joins it (this fixed a leak the
benchmark found; see section 7).

**Attacker inputs.** `ClearanceView.items(target)` returns (key, text) evidence items visible at
Internal: the record's own visible fields (secret removed), each visible edge, each visible
neighbour's fields, up to 8 same-type siblings reachable through a neighbour (for example the
person's other role changes), and documents that mention the record's ID. Each field text is cut to
400 characters. Measured sizes ([../results/RESULTS.md](../results/RESULTS.md) section 5):

| Policy / target | Evidence items (mean) | Record hidden from viewer | DistilBERT tokens (median / max) | Truncated at 192 |
|---|---|---|---|---|
| P0 / Decision | 21.0 | 16 of 46 | 526 / 970 | 65% |
| P0 / Task | 30 | 13 of 70 | 629 / 1568 | 80% |
| P0 / RoleChange | 1 | 159 of 159 | 5 / 5 | 0% |
| P1 / Decision | 39.7 | 0 | 880 / 1686 | 100% |
| P1 / RoleChange | 19.1 | 0 | 247 / 268 | 65% |
| P1+R / Decision | 31.7 | 0 | 419 / 990 | 100% |
| P1+R / RoleChange | 15.0 | 0 | 203 / 219 | 50% |

Under P0 the 159 role changes are invisible, so an Internal viewer sees only "record not visible".
That makes P0 safe for role changes but useless for any role-history question.

## 4. Architecture

```mermaid
flowchart TB
  G[Graph spec: nodes, edges, docs] --> P[Apply policy: split Attribute / Relation nodes]
  P --> V["ClearanceView at Internal (C1 visibility rules)"]
  V --> EV[Per-target evidence items]
  EV --> S1[TF-IDF 1-2 gram + LR]
  EV --> S2[Field-wise TF-IDF + LR]
  EV --> S3[Evidence-key counts + HistGBDT]
  EV --> B[DistilBERT classifier on serialized view]
  V --> GE["Visible graph, bge-small features + presence flag"]
  GE --> RG[2-layer R-GCN, basis decomposition]
  B --> FU[Late fusion: mean of class probabilities]
  RG --> FU
  S1 & S2 & S3 & B & RG & FU --> ADV["Advantage = acc − train-fold majority acc, paired bootstrap CI"]
  ADV --> RS{worst advantage ≥ ε?}
  RS -- yes --> GR[Greedy schema-level repair over Type.field and edge:REL keys]
  GR --> P
  RS -- no --> OUT[Policy P1+R → loaded through C1 write path → leak/utility benchmark]
```

**Text attacker.** `distilbert-base-uncased` (Hugging Face revision
`12040accade4e8a0f71eabdb258fecc2e7e948be`, Apache-2.0), loaded with
`AutoModelForSequenceClassification` (new classification head per fold). Tokenizer: the model's
uncased WordPiece tokenizer, vocabulary 30,522, `truncation=True, max_length=192,
padding="max_length"`. Input: evidence texts joined with " | ".

**Graph attacker.** Hand-written 2-layer relational GCN (Schlichtkrull et al. 2018) in plain PyTorch:
basis decomposition with 4 bases, hidden size 64, self-loop linear term, ReLU, dropout 0.3, each
relation in both directions as separate types, messages normalised by in-degree per relation. Node
features: 384-dimension `BAAI/bge-small-en-v1.5` embeddings (FastEmbed 0.9.1; HF revision
`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, MIT) of each node's visible fields (target's secret
removed), multiplied by a presence flag, plus the flag. Hidden targets are kept as isolated nodes
with zero features so every target has a prediction.

**Fusion.** Mean of the DistilBERT and R-GCN class probabilities, argmax.

**Screening attackers** (used inside the repair search because they are fast): TF-IDF (1–2 grams,
sublinear TF) + logistic regression (C = 4, max_iter 3000); field-wise TF-IDF where every word is
prefixed with its evidence field (catches a template in one field that long neighbour text would
dilute); counts of evidence keys + `HistGradientBoostingClassifier` (60 iterations, learning rate
0.1, min_samples_leaf 3).

## 5. Training pipeline and hyperparameters

| Setting | Value | Rationale |
|---|---|---|
| Cross-validation | Grouped 5-fold (`GroupKFold`, groups shuffled with seed 0) | The same project, incident or employee never appears in train and test, so a template shared inside a group does not inflate scores |
| Prior | Majority class of the training fold | The advantage measures what the view adds beyond class frequencies |
| DistilBERT | AdamW, lr 4e-5, weight decay 0.01, batch 8, 4 epochs, max_len 192, seed 0, 4 CPU threads | Small data; few epochs to limit overfitting; 192 tokens to fit CPU time (each deep audit took 200–680 s per target) |
| R-GCN | Adam, lr 0.01, weight decay 5e-4, 200 full-batch epochs, hidden 64, 4 bases, dropout 0.3, seed 0 | Standard R-GCN settings for small graphs |
| Advantage interval | Paired bootstrap over targets, 2,000 resamples, seed 0, 2.5/97.5 percentiles | Paired, because attacker and prior are scored on the same targets |
| Threshold ε | 0.05 (5 points) | A residual advantage below 5 points is treated as noise at these sample sizes |
| Repair search | Greedy. Candidates: every `Type.field` or `edge:REL` key that appears in the evidence of a still-leaking target type (35 keys after removing no-op `self.*` aliases). Score each single key and each pair of the top 6 on the leaking types with the fast attackers (4 processes); re-score the best 5 on all types; among options within 0.02 of the best total excess advantage, take the one that hides the fewest facts. Stop when no option improves the objective by ≥ 0.02 | Schema-level keys keep the repair explainable and enforceable by C1; pairs are needed because redundant fields (RoleChange name duplicates job_title) only help together |
| Objective | Sum over target types of max(0, worst advantage − ε) | Reaches zero only when every type is under ε |
| Cost | Facts hidden = visible node fields + visible edges lost relative to P1 | Simple, model-free utility proxy |
| Software | Python 3.13, PyTorch 2.13.0, Transformers 5.8.1, scikit-learn 1.9.0, NumPy 2.5.2, FastEmbed 0.9.1 | |

## 6. Experiment protocol

1. Fast audit of P0 and P1 with the three screening attackers.
2. Greedy repair from P1 → P1+R. Re-score P1 and P1+R with two other fold shuffles (seeds 1, 2) to
   expose selection bias from searching on the same folds.
3. Deep audit (DistilBERT, R-GCN, fusion) of P0, P1 and P1+R.
4. Load P1 and P1+R into the real system through the C1 write path and run the same 70-question
   no-LLM leak/utility benchmark as C1, scoring leaks against each policy's own secrets.
5. **Ablations added in this folder:** (a) repair baselines: no repair, raise every candidate key,
   20 random draws of 4 keys (the greedy budget), and greedy with each of its 4 keys left out;
   (b) DistilBERT input length 512 instead of 192 on P1+R; (c) input statistics.

**Metrics.** Inference advantage (points) with 95% CI; facts visible / hidden; benchmark leak rate,
utility and recurrence exposure as in C1.

## 7. Results (measured)

All tables: [../results/RESULTS.md](../results/RESULTS.md), sections 1–5.

**Best attacker advantage per target (points, 95% CI):**

| Target | P0 | P1 | P1+R |
|---|---|---|---|
| Decision.outcome | +76.1 [63.0, 87.0] (field-wise LR, R-GCN, fusion) | +76.1 [63.0, 87.0] (field-wise LR) | +10.9 [−6.5, 28.3] (fusion) |
| Task.effectiveness | +18.6 [10.0, 28.6] (DistilBERT) | ≤ 0 for all attackers | ≤ 0 for all attackers |
| RoleChange.reason | +0.6 [−4.4, 5.0] (DistilBERT) | +28.9 [20.1, 37.1] (field-wise LR) | +3.1 [−4.4, 10.7] (TF-IDF LR) |

**Reading the table.**

* P0 leaks decision outcomes and task effectiveness through existence and text: a viewer who sees
  that a decision record is missing, or reads its templated rationale, learns the outcome.
* P1 removes the existence channel for tasks (advantage drops to ≤ 0) but exposes role changes:
  once the record is visible, title, team and manager history predict the reason (+28.9).
  Decisions stay at +76.1 because all 46 rationales come from 4 texts, one per outcome
  (DATASET.md section 3).
* P1+R brings every target's fast-attacker advantage under 7 points and the deep attackers' under
  11. The decision fusion residual (+10.9) is above ε but its interval includes 0, and its accuracy
  (34.8%) is below the global majority rate (41.3%); it is not evidence of a remaining channel, but
  it is not proof of none either.
* Utility proxy: Internal users see 2,274 facts under P1 and 1,918 under P1+R, against 1,536 under
  P0. The repaired attribute-level policy keeps 382 more facts visible than the record-level policy.
* Benchmark with the real system: P1 and P1+R both 0.0% leak (0–9.9), utility 97.1% (85.5–99.5),
  recurrence edge exposed 0 of 35.
* Fold sensitivity: re-scoring P1+R with other shuffles gives RoleChange +10.1 and +6.3 (seeds 1, 2)
  instead of +3.1, so the search overfits its own folds by a few points.

**Repair baselines (fast attackers, worst advantage over the three targets):**

| Repair | Facts hidden | Worst advantage |
|---|---|---|
| None (P1) | 0 | +76.1 |
| Greedy (4 keys) | 356 | +6.5 |
| Raise all 35 candidate keys | 1,663 | 0.0 |
| Random 4 keys, mean of 20 seeds | 182.8 | +71.0 (best draw +26.1; 0 of 20 under ε) |
| Greedy without `Decision.rationale` | 310 | +73.9 |
| Greedy without `Document.body` | 205 | +26.1 |
| Greedy without `RoleChange.job_title` | 197 | +25.2 |
| Greedy without `RoleChange.name` | 356 | +23.3 |

Every one of the four greedy keys is needed; random repairs with the same budget almost never work;
the conservative repair works but hides 4.7 times as many facts. Note that hiding `RoleChange.name`
costs 0 counted facts because the display name is replaced by the record ID and still counted; the
cost proxy undercounts that change.

**DistilBERT input length (P1+R).** Raising `max_len` from 192 to 512 did not change the result:
Decision +0.0 [−8.7, 8.7] at 192 and +0.0 [0.0, 0.0] at 512; RoleChange +0.6 [−8.2, 8.8] at 192
and −1.3 [−8.8, 5.7] at 512 (715 s and 2,038 s of CPU training). A Decision interval of exactly
[0, 0] means that at 512 tokens DistilBERT predicted the training-fold majority class for every test
example, and at 192 its accuracy equalled the prior (23.9%): with about 37 training examples per
fold it did not learn a decision rule at either length. Its zero advantage on P1+R is therefore
weak evidence on its own; the claim that the repair works rests on all six attackers together,
including the field-wise LR that reached +76.1 before repair.

**Bug found and fixed by the benchmark.** Under P1, the inferred `CAUSED_RECURRENCE` edge first
appeared in 19 of 35 probe responses: IR-06 labelled it from the action node, which is Internal
under P1, ignoring the Confidential effectiveness Attribute. IR-06 now joins that label in; exposure
is 0.

## 8. Assumptions

1. The attacker sees exactly the clearance view (no query logs, timing or counts).
2. Attackers are trained on labelled examples from the same organisation. This is the strong-attacker
   setting appropriate for an audit, not a realistic outsider.
3. Advantage below ε means "these attackers found nothing", not "no attacker can". The measured
   advantage is a lower bound on what a stronger attacker could do.
4. Labels and secrets are defined by our policy.

## 9. Limitations

1. Templated synthetic text (4 distinct decision rationales): the decision result mostly measures a
   template, not subtle inference.
2. Small samples (46, 70, 159) and wide intervals.
3. The repair is selected on the same folds it is scored on; other shuffles show a few points of bias.
4. DistilBERT sees at most 192 tokens and 50–100% of inputs are truncated. A 512-token rerun on P1+R
   gave the same result, but on decisions DistilBERT did no better than the prior at either length
   (at 512 it predicted the majority class for every example), so on small data it is a weak attacker.
5. No LLM attacker and no DeBERTa run (planned in the original design; not done).
6. Utility cost is a fact count, not answer quality; the benchmark's 35 utility questions do not
   touch the hidden fields.
7. Root-cause category (9 examples) was not audited.

## 10. Reproduce

```
cd backend
OMP_NUM_THREADS=1 python experiments/run_audit.py <dataset dir>          # fast + repair + deep (~1–2 h CPU)
python experiments/run_c3_benchmark.py <dataset dir>                     # needs FalkorDB + Qdrant
OMP_NUM_THREADS=1 python experiments/run_repair_baselines.py <dataset dir>
OMP_NUM_THREADS=4 python experiments/run_bert_maxlen.py <dataset dir>
python experiments/c3_input_stats.py <dataset dir>
python experiments/make_research_tables.py                                # rebuilds research/results/RESULTS.md
```
Set `HF_HUB_DISABLE_XET=1` if model downloads stall. `OMP_NUM_THREADS=1` avoids thread
oversubscription in the parallel repair search.
