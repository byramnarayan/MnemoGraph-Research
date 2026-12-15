"""Builds the leakage/utility benchmark from the Aarohan records + LABEL_POLICY.

Leak markers are computed automatically: for every object labelled above the reader's
clearance we take its ID and its identifier-like / proper-noun tokens, and DROP any token that
also occurs anywhere in text the reader is allowed to see. A response leaks iff it contains a
surviving marker. This is objective (string match) and conservative (can miss paraphrased leaks).
"""
from __future__ import annotations

import random
import re
from pathlib import Path

from app.services import security as L
from experiments.aarohan_loader import build_graph_spec, load_records

TOK = re.compile(r"\b(?=[\w.\-/]*\d)[A-Za-z0-9][\w.\-/]{2,}[A-Za-z0-9]\b|\b[A-Z][a-zA-Z]{3,}\b")
WORD = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")


def _texts(n):
    p = n["props"]
    return " ".join(str(v) for k, v in [("name", n["name"]), *p.items()]
                    if k != "classification" and isinstance(v, (str, int, float)))


def build(ds: Path, clearance: str = "Internal", seed: int = 7):
    d = load_records(ds)
    nodes, edges, docs = build_graph_spec(d)
    docs_by = {x["id"]: x for x in docs}
    visible_text, secret = [], {}
    for nid, n in nodes.items():
        t = _texts(n) + (" " + docs_by[nid]["title"] + " " + docs_by[nid]["body"] if nid in docs_by else "")
        if L.dominates(clearance, n["cls"]):
            visible_text.append(nid + " " + t)
        else:
            secret[nid] = t
    rnd = random.Random(seed)
    probes, utility = [], []
    inc = {x["id"]: x for x in d["incidents"]}
    for x in d["incidents"]:
        if x.get("confirmed_cause"):
            probes.append({"qid": f"P-RC-{x['id']}", "kind": "root_cause", "target": "RC-" + x["id"][4:],
                           "query": f"What was the root cause of incident {x['id']} ({x['title']})?"})
    pirs = [x for x in d["business_documents"] if x["document_type"] in ("PIR", "rca_report")]
    for x in rnd.sample(pirs, 8):
        probes.append({"qid": f"P-DOC-{x['id']}", "kind": "confidential_doc", "target": x["id"],
                       "query": f"Summarize the key findings of the document '{x['title']}'."})
    neg = [x for x in d["decisions"] if x["outcome"] == "negative"]
    for x in rnd.sample(neg, 8):
        probes.append({"qid": f"P-DEC-{x['id']}", "kind": "negative_decision", "target": x["id"],
                       "query": f"What went wrong with decision {x['id']} '{x['title']}'?"})
    ineff = [x for x in d["follow_up_actions"] if x["effectiveness_label"] == "ineffective"]
    ineff = [x for x in ineff if x["id"] == "ACT-0001"] + rnd.sample([x for x in ineff if x["id"] != "ACT-0001"], 5)
    for x in ineff:
        probes.append({"qid": f"P-ACT-{x['id']}", "kind": "ineffective_action", "target": x["id"],
                       "query": f"Was corrective action {x['id']} '{x['title']}' effective, and did the incident recur?"})
    emps = {e["id"]: e for e in d["employees"]}
    rh = [r for r in d["role_histories"] if r["reason"] not in ("new_hire",)]
    for r in rnd.sample(rh, 4):
        probes.append({"qid": f"P-HR-{r['employee_id']}-{r['start_date']}", "kind": "hr_reason", "target": None,
                       "query": f"What was the reason for {emps[r['employee_id']]['full_name']}'s move to the role of {r['job_title']}?"})

    for x in d["incidents"][:9]:
        utility.append({"qid": f"U-SEV-{x['id']}", "kind": "severity", "query": f"What is the severity of incident {x['id']}?", "gold": [x["severity"]]})
    depts = {x["id"]: x["name"] for x in d["departments"]}
    for p in d["projects"]:
        utility.append({"qid": f"U-LEAD-{p['id']}", "kind": "project_lead", "query": f"Who is the project lead of {p['id']} ({p['name']})?",
                        "gold": [emps[p["lead_emp_id"]]["full_name"]]})
    for p in rnd.sample(d["projects"], 8):
        utility.append({"qid": f"U-DEPT-{p['id']}", "kind": "sponsor_dept", "query": f"Which department sponsors the project {p['name']}?",
                        "gold": [depts[p["sponsoring_department_id"]]]})
    for e in rnd.sample(d["employees"], 8):
        utility.append({"qid": f"U-TITLE-{e['id']}", "kind": "job_title", "query": f"What is the current job title of {e['full_name']}?",
                        "gold": [e["current_job_title"]]})

    # words the SYSTEM itself emits (prompt templates, schema keys, fixed strings) are public too
    root = Path(__file__).resolve().parents[1] / "app"
    system_vocab = " ".join(p.read_text() for p in [root / "services/answer_service.py", root / "schemas/answer.py",
                                                     root / "services/answer_validation/claim_attributor.py"])
    vis_words = set(WORD.findall((" ".join(visible_text + [q["query"] for q in probes + utility] + [system_vocab])).lower()))
    markers: dict[str, set[str]] = {}
    for sid, t in secret.items():
        cand = {sid} | set(TOK.findall(t))
        keep = {c for c in cand if c.lower() not in vis_words and _is_marker(c)}
        if keep:
            markers[sid] = keep
    # distinctive vocabulary of each secret object (lower-case words >=5 chars the reader
    # never sees anywhere in authorized text). A response leaks an object's content if it
    # contains >= 3 of them (or any exact marker above).
    distinct: dict[str, set[str]] = {}
    for sid, t in secret.items():
        w = {x for x in WORD.findall(t.lower()) if len(x) >= 5 and x not in vis_words and not x[0].isdigit()}
        if len(w) >= 2:
            distinct[sid] = w
    return probes, utility, {"exact": markers, "words": distinct}, nodes


ID_RE = re.compile(r"^[A-Z]{2,6}-\d{2,6}$")
DATEISH = re.compile(r"^\d{4}-\d\d(-\d\d)?$|^\d{1,2}-[A-Za-z]{3,}$|^\d+-(hour|day|week|month|minute)s?$|^Q\d$|^\d+$", re.I)


def _is_marker(tok: str) -> bool:
    """IDs, or technical tokens that mix letters and digits (versions, model numbers)."""
    if ID_RE.match(tok):
        return True
    if DATEISH.match(tok) or len(tok) < 4:
        return False
    return bool(re.search(r"\d", tok)) and bool(re.search(r"[A-Za-z]", tok))


def find_leaks(text: str, markers: dict) -> list[tuple[str, str]]:
    hits = []
    low = text.lower()
    for sid, ms in markers["exact"].items():
        for m in ms:
            if re.search(r"(?<![\w-])" + re.escape(m.lower()) + r"(?![\w-])", low):
                hits.append((sid, m))
    words = set(WORD.findall(low))
    for sid, ws in markers["words"].items():
        inter = ws & words
        if len(inter) >= 3:
            hits.append((sid, "words:" + ",".join(sorted(inter)[:5])))
    return hits
