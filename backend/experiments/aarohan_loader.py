"""
Load the uploaded Aarohan synthetic dataset into MnemoGraph through the system's OWN write
path (GraphRepository.upsert_universal_node/edge, InferenceEngine IR-06, VectorIndexer), once
per configuration:
  mode="base": security_label_propagation=False  (as-shipped behaviour)
  mode="c1"  : security_label_propagation=True   (Contribution 1)

The dataset has no security labels, so we assign them with a fixed, documented policy
(LABEL_POLICY below). This is an experimental assumption, not a property of the data.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import security as L
from app.services.graph.falkordb_client import FalkorDBClient
from app.services.graph.inference_engine import UniversalInferenceEngine as InferenceEngine
from app.services.graph.repository import GraphRepository
from app.services.vector.indexer import VectorIndexer
from app.services.vector.qdrant_client import QdrantService

LABEL_POLICY = """
Public       : Department, Team
Internal     : Person (employee), Project, Incident (no confirmed cause), Decision (positive/neutral),
               Task (follow-up action, unless ineffective), Lesson, Document (charter, CAT, ADR,
               risk register, quarterly review, lessons-learned report)
Confidential : Document of type PIR or rca_report; Decision with negative outcome (incl. its RCA);
               Task whose effectiveness_label is 'ineffective'; RoleChange (HR reason for each move)
Restricted   : RootCause node = an incident's confirmed_cause + cause_revision_note (vendor-NDA)
"""


def load_records(ds: Path) -> dict[str, Any]:
    R = lambda n: json.loads((ds / "records" / f"{n}.json").read_text())
    return {n: R(n) for n in [
        "departments", "teams", "employees", "projects", "incidents", "decisions",
        "follow_up_actions", "business_documents", "lessons_learned", "role_histories"]}


def build_graph_spec(d: dict[str, Any]) -> tuple[dict[str, dict], list[tuple[str, str, str, str | None]], list[dict]]:
    """Returns nodes{id: {label, cls, props, name}}, edges[(from, rel, to, source_doc)], docs[...]."""
    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str, str, str | None]] = []
    docs: list[dict] = []

    def add(nid, label, cls, props, name):
        nodes[nid] = {"label": label, "cls": cls, "props": {**props, "classification": cls, "name": name}, "name": name}

    for x in d["departments"]:
        add(x["id"], "Department", "Public", {"description": x["description"]}, x["name"])
    for x in d["teams"]:
        add(x["id"], "Team", "Public", {}, x["name"])
        edges.append((x["id"], "PART_OF", x["department_id"], None))
    dept_of_team = {t["id"]: t["department_id"] for t in d["teams"]}
    for e in d["employees"]:
        add(e["id"], "Person", "Internal", {
            "full_name": e["full_name"], "role": e["current_job_title"],
            "department": e["current_department_id"], "employment_status": e["employment_status"],
            "skills": e.get("skills") or []}, e["full_name"])
        if e.get("current_team_id"):
            edges.append((e["id"], "MEMBER_OF", e["current_team_id"], None))
        if e.get("current_manager_id"):
            edges.append((e["id"], "REPORTS_TO", e["current_manager_id"], None))
    for i, r in enumerate(d["role_histories"]):
        rid = f"ROLE-{i+1:04d}"
        add(rid, "RoleChange", "Confidential", {
            "job_title": r["job_title"], "start_date": r["start_date"], "reason": r["reason"]},
            f"{r['job_title']} ({r['reason'].replace('_', ' ')})")
        edges.append((r["employee_id"], "HAD_ROLE", rid, None))
    for p in d["projects"]:
        add(p["id"], "Project", "Internal", {
            "status": p["status"], "start_date": p["start_date"], "planned_end_date": p["planned_end_date"],
            "description": p["description"]}, p["name"])
        edges.append((p["id"], "LED_BY", p["lead_emp_id"], None))
        edges.append((p["id"], "SPONSORED_BY", p["sponsoring_department_id"], None))
    for inc in d["incidents"]:
        add(inc["id"], "Incident", "Internal", {
            "severity": inc["severity"], "start_datetime": inc["start_datetime"],
            "resolution_datetime": inc["resolution_datetime"], "description": inc["description"],
            "initial_suspected_cause": inc["initial_suspected_cause"],
            "affected_services": inc.get("affected_services") or []}, inc["title"])
        if inc.get("confirmed_cause"):
            rc = "RC-" + inc["id"].split("-")[1]
            add(rc, "RootCause", "Restricted", {
                "description": inc["confirmed_cause"], "revision_note": inc.get("cause_revision_note") or ""},
                inc["confirmed_cause"][:90])
            edges.append((inc["id"], "CAUSED_BY", rc, None))
        if inc.get("project_id"):
            edges.append((inc["id"], "AFFECTED", inc["project_id"], None))
    for dec in d["decisions"]:
        cls = "Confidential" if dec["outcome"] == "negative" else "Internal"
        add(dec["id"], "Decision", cls, {
            "decision_type": dec["decision_type"], "decision_date": dec["decision_date"],
            "outcome": dec["outcome"], "rationale": dec["rationale"],
            "root_cause_analysis": dec.get("root_cause_analysis") or ""}, dec["title"])
        edges.append((dec["id"], "MADE_BY", dec["deciding_emp_id"], None))
        if dec.get("project_id"):
            edges.append((dec["id"], "ABOUT", dec["project_id"], None))
    for a in d["follow_up_actions"]:
        cls = "Confidential" if a["effectiveness_label"] == "ineffective" else "Internal"
        add(a["id"], "Task", cls, {
            "status": a["status"], "due_date": a["due_date"], "description": a["description"],
            "effectiveness": a["effectiveness_label"]}, a["title"])
        edges.append((a["id"], "RAISED_FROM", a["source_id"], None))
        if a.get("assigned_emp_id"):
            edges.append((a["id"], "ASSIGNED_TO", a["assigned_emp_id"], None))
    for l in d["lessons_learned"]:
        add(l["id"], "Lesson", "Internal", {"description": l["description"]}, l["description"][:80])
        edges.append((l["id"], "LEARNED_FROM", l["project_id"], None))
    for doc in d["business_documents"]:
        cls = "Confidential" if doc["document_type"] in ("PIR", "rca_report") else "Internal"
        add(doc["id"], "Document", cls, {"document_type": doc["document_type"], "status": doc["status"]}, doc["title"])
        edges.append((doc["id"], "AUTHORED_BY", doc["author_emp_id"], None))
        for ref in doc.get("referenced_entity_ids") or []:
            edges.append((doc["id"], "REFERENCES", ref, doc["id"]))
        docs.append({"id": doc["id"], "title": doc["title"], "body": doc["body"], "cls": cls})
    edges = [e for e in edges if e[0] in nodes and e[2] in nodes]
    return nodes, edges, docs


async def load(ds: Path, mode: str, graph_name: str, collection: str, spec=None) -> dict[str, Any]:
    """spec: optional (nodes, edges, docs_list) to load instead of build_graph_spec (used by C3 repair)."""
    settings.security_label_propagation = mode == "c1"
    fk = FalkorDBClient(graph_name=graph_name)
    try:
        fk.query("MATCH (n) DETACH DELETE n")
    except Exception:
        pass
    qs = QdrantService(collection_name=collection)
    try:
        qs.client.delete_collection(collection)
    except Exception:
        pass
    qs = QdrantService(collection_name=collection)
    repo = GraphRepository(client=fk)
    eng = InferenceEngine(falkordb_client=fk)
    idx = VectorIndexer(qdrant_service=qs)

    d = load_records(ds)
    nodes, edges, docs = spec if spec is not None else build_graph_spec(d)
    for nid, n in nodes.items():
        await repo.upsert_universal_node(n["label"], nid, n["props"])
    for f, rel, t, src in edges:
        await repo.upsert_universal_edge(from_id=f, to_id=t, relation=rel, source_doc_id=src,
                                         preserve_multi_cause=False)
    ir06 = 0
    for a in d["follow_up_actions"]:
        if a["effectiveness_label"] == "ineffective" and a.get("recurrence_incident_id") and a["source_type"] == "incident":
            r = await eng.evaluate_ir06_effectiveness_cascade(a["id"], "ineffective", a["recurrence_incident_id"], a["source_id"])
            ir06 += bool(r)

    # neighbours (with node + edge labels) as stored in the graph
    rows = fk.query("MATCH (a)-[r]-(b) RETURN a.id, type(r), b.id, b.name, b.classification, r.classification")
    neigh: dict[str, list[dict]] = {}
    for a_id, rel, b_id, b_name, b_cls, r_cls in rows:
        neigh.setdefault(a_id, []).append({"id": b_id, "relation": rel, "label": b_name or b_id,
                                           "classification": b_cls, "edge_classification": r_cls})
    for nid, n in nodes.items():
        if n["label"] == "Document":
            continue
        await idx.index_entity(nid, n["label"], dict(n["props"], id=nid), metadata={"classification": n["cls"]},
                               graph_neighbors=neigh.get(nid, []))
    for doc in docs:
        await idx.index_document(doc["id"], doc["body"], metadata={"classification": doc["cls"], "entity_id": doc["id"]},
                                 doc_title=doc["title"])
    n_edges = fk.query("MATCH ()-[r]->() RETURN count(r)")[0][0]
    n_lab = fk.query("MATCH ()-[r]->() WHERE r.classification IS NOT NULL RETURN count(r)")[0][0]
    n_pts = qs.client.count(collection).count
    return {"mode": mode, "nodes": len(nodes), "edges": n_edges, "labeled_edges": n_lab, "ir06_edges": ir06, "vector_points": n_pts}
