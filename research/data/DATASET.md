# Dataset card: Aarohan Digital Networks synthetic enterprise dataset

All C1 and C3 experiments use this dataset. Every number on this page was measured by
`backend/experiments/data_quality.py` (output: `backend/experiments/results/data_quality.json`),
except where a line says otherwise.

## 1. Source and provenance

| Item | Value | How we know |
|---|---|---|
| What it is | Synthetic records for a fictional Indian telecom operator, "Aarohan Digital Networks Limited" | `scenario_bible.md`, `data_dictionary.md` in the dataset |
| Who supplied it | The project owner uploaded it as `datasets.zip` on 2026-12-15 | Upload record in this project |
| Upload archive SHA-256 | `a92a071e7fab124fadd3b8fa64d307648cea00dd52921e09ff5dacdff3b877b8` | `sha256sum` on the uploaded file |
| Generator | Not included. The dataset ships only its outputs, a `config.json` (seed 42, as-of date 2025-01-01, version `dc25e11e255d`, generated 2026-11-03T14:10:46Z) and the generator's own validation report | `config.json` |
| File integrity | All 19 files listed in the generator's `file_manifest.json` match their SHA-256 after converting LF line endings to CRLF. The archive was produced on Windows; the files we received have LF line endings, so none matches byte-for-byte as shipped | `data_quality.json` → `manifest_sha256` |
| Generator's own validation | `passed: false`, 0 errors, 1 warning: ACT-0001 completed one day before its due date | `validation_report.json` |
| Upload to object storage | The generator's attempt to upload the files to an S3 bucket failed for all 19 files (`NoSuchBucket`). This has no effect on the data, but it means there is no canonical hosted copy | `upload_report.json` |
| Ontology | `ontology.yaml` v1.0.0 (1,278 lines). It defines the node classes, relationships, inference rules, traversal patterns and validation rules that the dataset was built around | dataset file |

**Collection procedure.** No data was collected from people or from a real company. The records
were produced by a seeded generator that follows a hand-written scenario bible with planted causal
storylines (for example a mis-diagnosed outage followed by a recurrence, and a failed NSA 5G
architecture decision). We did not see the generator code, so we cannot describe its sampling
procedure beyond what the scenario bible and data dictionary say.

**Licence.** The dataset carries **no licence file and no licence statement**. We treat it as
material provided by the project owner for this research only. Before releasing the dataset or
using it in a public benchmark, the owner must state a licence. The repository does not include the
dataset; the experiment scripts take its path as an argument.

**Personal data.** Names, dates of birth and genders in `employees.json` are synthetic ("Indian
locale" per the data dictionary). No real person is described, as far as the scenario bible states.
We did not verify this independently.

## 2. Contents

| File (records/) | Records | Used as |
|---|---|---|
| employees.json | 44 | Person nodes |
| role_histories.json | 159 | RoleChange nodes (C3 target: `reason`) |
| projects.json | 10 | Project nodes |
| milestones.json | 45 | Project properties |
| decisions.json | 46 | Decision nodes (C3 target: `outcome`) |
| incidents.json | 18 | Incident nodes, plus 9 RootCause nodes for confirmed causes |
| follow_up_actions.json | 70 | Task nodes (C3 target: `effectiveness_label`) |
| business_documents.json | 63 | Document nodes and vector documents |
| lessons_learned.json | 5 | Lesson nodes |
| departments.json, teams.json | 7, 15 | Department, Team nodes |
| company_profile.json | 1 | not loaded |

Record counts match the generator's `entity_counts` for all six types it lists.

## 3. Measured quality checks

| Check | Result |
|---|---|
| Duplicate IDs across all files | 0 |
| Foreign-key references checked (`*_id`, `*_ids` fields) | 1,263, of which 0 dangling |
| `relationship_manifest.json` entries | 432 (member_of 93, manages 43, led_by 10, caused_by 2, linked_to_project 54, followed_by 71, documented_in 149, superseded_by 10), 0 dangling endpoints |
| Date order | 1 action completed before its due date (the generator's own warning); 0 role, incident or project end dates before their start |
| Missing values (structural, by design) | `decisions.root_cause_analysis` 30/46 (only negative and some neutral decisions have one), `incidents.confirmed_cause` 9/18, `follow_up_actions.completion_date` 25/70, `recurrence_incident_id` 69/70, `role_histories.end_date` 44/159 (current roles), `role_histories.manager_id` 5/159, `employees.current_manager_id` 1/44 |
| Class balance, Decision.outcome | positive 19, negative 16, neutral 11 |
| Class balance, Task.effectiveness | partially_effective 30, prevented_recurrence 15, ineffective 13, not_yet_assessed 12 |
| Class balance, RoleChange.reason | new_hire 44, promotion 44, restructure 40, lateral_move 31 |
| Incident cause status | confirmed 9, suspected 9 |

### Text quality: the data is heavily templated

This is the most important property of the dataset for C3, and it limits what any text model
result can mean.

| Text field | Records | Distinct texts | Share distinct | Mean words |
|---|---|---|---|---|
| Decision.rationale | 46 | **4** | 0.087 | 47.5 |
| Decision.description | 46 | 22 | 0.478 | 33.4 |
| Document.body | 63 | 10 | 0.159 | 137.8 |
| Incident.description | 18 | 12 | 0.667 | 43.4 |
| Action.description | 70 | 28 | 0.400 | 35.6 |

The 46 decision rationales come from only 4 distinct texts, and each text is used for exactly one
outcome: the opening words of the rationale identify the outcome for **46 of 46** decisions
(negative 16/16, neutral 11/11, positive 19/19). Any model that can see the rationale can recover
the outcome perfectly. This is why every attacker reaches about +74 to +76 points of advantage on
decisions under policies P0 and P1, and why the repair has to hide `Decision.rationale`.

### Lexical overlap between Internal descriptions and Restricted causes

Share of a confirmed (Restricted) root cause's content words that also appear in the incident's
Internal description, for the 9 incidents with a confirmed cause: INC-0001 0.11, INC-0002 0.29,
INC-0003 0.47, INC-0006 0.00, INC-0008 0.00, INC-0010 0.00, INC-0011 0.00, INC-0012 0.10,
INC-0013 0.00. One incident (INC-0003) is at or above 0.4. Earlier exploratory notes in this
project reported "2 of 9 at 42–44%" with a different tokenizer; the number above replaces it.
Root cause was not used as a C3 target because 9 examples are too few.

## 4. Preprocessing and graph construction

`backend/experiments/aarohan_loader.py` maps records to the MnemoGraph ontology and loads them
through the system's own write path (`GraphRepository.upsert_universal_edge`, the inference
engine and the vector indexer) into local FalkorDB (Redis 7.0.15 with the FalkorDB module, module version 60400), Qdrant 1.20.3
and the FastEmbed `BAAI/bge-small-en-v1.5` embedder (384 dimensions).

| Graph | Nodes | Edges | Vector points | Notes |
|---|---|---|---|---|
| `aarohan_base` (as shipped) | 446 | 748 | 470 | Edges carry no label |
| `aarohan_c1` (C1, policy P0) | 446 | 748 (all labelled) | 591 | +121 points from per-level vector views |
| `aarohan_c1_p1` (C1 + C3 attribute-level policy P1) | 767 | 1,069 | 1,120 | 321 Attribute nodes split out by field-level labels |
| `aarohan_c1_p1r` (C1 + C3 repaired policy P1+R) | 1,131 | 1,433 | 1,484 | 685 Attribute nodes (see the C3 dossier) |

Node types in `aarohan_c1`: RoleChange 159, Task 70, Document 63, Decision 46, Person 44,
Incident 18, Team 15, Project 10, RootCause 9, Department 7, Lesson 5. Edge types: HAD_ROLE 159,
REFERENCES 149, ASSIGNED_TO 70, RAISED_FROM 70, AUTHORED_BY 63, ABOUT 46, MADE_BY 46, MEMBER_OF 44,
REPORTS_TO 43, PART_OF 15, LED_BY 10, SPONSORED_BY 10, CAUSED_BY 9, AFFECTED 8, LEARNED_FROM 5,
CAUSED_RECURRENCE 1 (the only edge created by inference rule IR-06).

## 5. Security labels: an assumption, not part of the data

The dataset has no security labels. We assigned them with a rule-based policy written by us
(`LABEL_POLICY` in `aarohan_loader.py`). Results show how the mechanisms behave **under this
policy**; they do not show that the policy is realistic.

| Level | Policy P0 (record level, used for C1) |
|---|---|
| Public | Department, Team |
| Internal | Person, Project, Incident without a confirmed cause, positive or neutral Decision, Task unless ineffective, Lesson, Document of other types |
| Confidential | Document of type PIR or rca_report, negative Decision (with its RCA), ineffective Task, every RoleChange |
| Restricted | RootCause node (confirmed cause plus revision note) |

Resulting node labels in `aarohan_c1`: Public 22, Internal 209, Confidential 206, Restricted 9.
Edge labels after C1 propagation: Public 15, Internal 430, Confidential 294, Restricted 9.

Policies P1 and P1+R used by C3 are defined in the C3 dossier. P0 has a property that matters:
the label of a decision, task or role change depends on its secret value (negative → Confidential),
so the **presence or absence** of a record tells an Internal user the secret. C3 measures this.

## 6. Known limitations of the data

1. Synthetic and templated text (section 3). Results on text attackers mostly measure templates.
2. Small: 46, 70 and 159 examples for the three C3 targets, 9 confirmed root causes, 1 IR-06 edge.
3. No licence statement.
4. Labels are ours, not the data owner's.
5. Generator unavailable, so a larger regenerated version could not be produced.
