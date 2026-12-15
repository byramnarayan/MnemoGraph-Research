"""
Inference-channel audit for a clearance-labelled knowledge graph (contribution C3).

C1 controls what a user at clearance L can *see*. This module measures what such a user can
*work out*: for every protected attribute (e.g. a decision's outcome) it builds exactly the
clearance-L view of the entity's neighbourhood, trains attacker models to predict the hidden
value from that view, and reports the *inference advantage* (attacker accuracy minus the
accuracy of guessing the majority class). It then searches for a schema-level label repair:
the smallest set of (node type, field) or relation labels to raise so that no attacker keeps a
meaningful advantage.

The graph is given in the same in-memory form the loaders use:
  nodes : {id: {"label": type, "cls": level, "props": {...}, "name": str}}
  edges : [(src, relation, dst, source_doc_id | None)]
  docs  : {doc_id: {"title", "body", "cls"}}
Field-level labels are expressed as a policy {(type, field): level}; relations as {rel: level}.
Visibility follows C1 exactly: an edge is visible iff the join of its endpoint labels (and its
source document's label) is dominated by the clearance.

Heavy model code (torch, transformers) lives in `inference_attackers.py` and is imported lazily.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from app.services.security import labels as L

ID_RE = re.compile(r"\b[A-Z]{2,6}-\d{2,6}\b")
SKIP_FIELDS = {"classification", "name", "id"}


@dataclass
class Policy:
    """Field- and relation-level labels layered on top of node labels (C1)."""
    field_labels: dict[tuple[str, str], str] = field(default_factory=dict)
    relation_labels: dict[str, str] = field(default_factory=dict)

    def raised(self, key: str, level: str = "Confidential") -> "Policy":
        p = Policy(dict(self.field_labels), dict(self.relation_labels))
        if key.startswith("edge:"):
            p.relation_labels[key[5:]] = level
        else:
            t, f = key.split(".", 1)
            p.field_labels[(t, f)] = level
        return p

    def describe(self) -> list[str]:
        return [f"{t}.{f} -> {lv}" for (t, f), lv in sorted(self.field_labels.items())] + \
               [f"edge:{r} -> {lv}" for r, lv in sorted(self.relation_labels.items())]


@dataclass
class Target:
    """One protected attribute value: node `node_id` of type `ntype`, field `secret`."""
    node_id: str
    ntype: str
    secret: str
    value: str
    group: str


class ClearanceView:
    """Everything a user at `clearance` may see, under node labels (C1) plus a Policy."""

    def __init__(self, nodes: dict, edges: list, docs: dict, clearance: str, policy: Policy | None = None,
                 max_siblings: int = 8, max_chars: int = 400):
        self.nodes, self.docs, self.clr = nodes, docs, clearance
        self.policy = policy or Policy()
        self.max_siblings, self.max_chars = max_siblings, max_chars
        self.adj: dict[str, list[tuple[str, str, str]]] = {}
        for s, rel, d, src in edges:
            lab = L.join(nodes[s]["cls"], nodes[d]["cls"], docs[src]["cls"] if src in docs else None,
                         self.policy.relation_labels.get(rel))
            if L.dominates(clearance, lab):
                self.adj.setdefault(s, []).append((rel, d, "out"))
                self.adj.setdefault(d, []).append((rel, s, "in"))
        self.mentions: dict[str, list[str]] = {}
        for did, doc in docs.items():
            if self.node_visible(did) and self.field_visible("Document", "body", did):
                for m in set(ID_RE.findall(doc["body"])):
                    self.mentions.setdefault(m, []).append(did)

    # ---- visibility -------------------------------------------------------------------------
    def node_visible(self, nid: str) -> bool:
        n = self.nodes.get(nid)
        return n is not None and L.dominates(self.clr, n["cls"])

    def field_visible(self, ntype: str, f: str, nid: str | None = None) -> bool:
        lab = self.policy.field_labels.get((ntype, f))
        base = self.nodes[nid]["cls"] if nid in self.nodes else None
        doc = self.docs[nid]["cls"] if (f == "body" and nid in self.docs) else None
        return L.dominates(self.clr, L.join(base, lab, doc))

    def visible_fields(self, nid: str, hide: Iterable[str] = ()) -> list[tuple[str, str]]:
        """(key, text) for every field of node nid the user may see (secret fields in `hide` removed)."""
        if not self.node_visible(nid):
            return []
        n, t = self.nodes[nid], self.nodes[nid]["label"]
        out = []
        if self.field_visible(t, "name", nid):
            out.append((f"{t}.name", f"{t} {n['name']}"))
        for f, v in n["props"].items():
            if f in SKIP_FIELDS or f in hide or v in (None, "", []):
                continue
            if self.field_visible(t, f, nid):
                v = ", ".join(map(str, v)) if isinstance(v, list) else str(v)
                out.append((f"{t}.{f}", f"{f}: {v}"[: self.max_chars]))
        if nid in self.docs and self.field_visible("Document", "body", nid):
            out.append(("Document.body", self.docs[nid]["body"][: self.max_chars]))
        return out

    # ---- per-target evidence ----------------------------------------------------------------
    def items(self, tg: Target) -> list[tuple[str, str]]:
        """Evidence items (key, text) visible at this clearance about target tg, secret removed."""
        nid, t = tg.node_id, tg.ntype
        own_visible = self.node_visible(nid)
        items: list[tuple[str, str]] = [("self.present", "record visible" if own_visible else "record not visible")]
        items += [("self." + k.split(".", 1)[1], v) for k, v in self.visible_fields(nid, hide={tg.secret})]
        if own_visible:
            for rel, m, _dir in self.adj.get(nid, []):
                if not self.node_visible(m):
                    continue
                mt = self.nodes[m]["label"]
                items.append((f"edge:{rel}", f"{rel} {mt} {self.nodes[m]['name']}"[: self.max_chars]))
                items += [(k, f"{rel} {v}") for k, v in self.visible_fields(m) if not k.endswith(".name")]
                # same-type siblings reachable through this neighbour (e.g. the person's other roles)
                sibs = [s for r2, s, _ in self.adj.get(m, []) if s != nid and self.node_visible(s)
                        and self.nodes[s]["label"] == t][: self.max_siblings]
                for s in sibs:
                    items += [("sib:" + k, f"other {t}: {v}") for k, v in self.visible_fields(s, hide={tg.secret})]
        for did in self.mentions.get(nid, []):
            if did != nid and not any(m == did for _, m, _ in self.adj.get(nid, [])):
                items.append(("mention:Document.body", self.docs[did]["body"][: self.max_chars]))
        return items

    @staticmethod
    def repair_key(item_key: str) -> str | None:
        """Map an evidence key to the policy key whose label would hide it (None = not hideable)."""
        if item_key == "self.present":
            return None
        k = item_key.split(":", 1)[1] if item_key.startswith(("sib:", "mention:")) else item_key
        return k


def text_of(items: list[tuple[str, str]]) -> str:
    return " | ".join(v for _, v in items)


def fieldwise_text(items: list[tuple[str, str]]) -> str:
    """Every word prefixed with its evidence field, e.g. self_rationale__pragmatic."""
    return " ".join(re.sub(r"[.:]", "_", k) + "__" + w for k, t in items for w in re.findall(r"[a-z0-9]+", t.lower()))


def advantage_ci(correct: list[int], prior_correct: list[int], n_boot: int = 2000, seed: int = 0):
    """Advantage = mean(correct) - mean(prior_correct) with a paired bootstrap 95% interval."""
    import random
    n = len(correct)
    diffs = [c - p for c, p in zip(correct, prior_correct)]
    adv = sum(diffs) / n
    rnd = random.Random(seed)
    boots = sorted(sum(diffs[rnd.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return adv, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def apply_policy_to_spec(nodes: dict, edges: list, docs: dict, policy: Policy, node_cls: dict[str, str] | None = None):
    """Materialise a Policy so the C1 write path enforces it: each field labelled above its node
    is split into its own Attribute node (HAS_ATTRIBUTE edge) carrying that label; relation labels
    are applied by routing the edge through the policy. Returns new (nodes, edges, docs)."""
    nodes = {k: {**v, "props": dict(v["props"])} for k, v in nodes.items()}
    docs = {k: dict(v) for k, v in docs.items()}
    for nid, c in (node_cls or {}).items():
        nodes[nid]["cls"] = c
        nodes[nid]["props"]["classification"] = c
    new_edges = list(edges)
    for nid, n in list(nodes.items()):
        t = n["label"]
        for f in list(n["props"].keys()):
            lab = policy.field_labels.get((t, f))
            if lab and L.rank(lab) > L.rank(n["cls"]) and f not in ("classification", "id"):
                v = n["props"].pop(f)
                if f == "name":                      # display name hidden: show the bare id instead
                    n["name"] = n["props"]["name"] = nid
                aid = f"{nid}.{f}"
                nodes[aid] = {"label": "Attribute", "cls": lab, "name": f"{f} of {nid}",
                              "props": {"attribute": f, "value": v, "of": nid, "classification": lab, "name": f"{f} of {nid}"}}
                new_edges.append((nid, "HAS_ATTRIBUTE", aid, None))
        if nid in docs:
            lab = policy.field_labels.get(("Document", "body"))
            if lab and L.rank(lab) > L.rank(docs[nid]["cls"]):
                docs[nid]["cls"] = lab  # body is the indexed document; its node (title) keeps its label
    rel_lab = policy.relation_labels
    out_edges = []
    for s, rel, d, src in new_edges:
        if rel in rel_lab:
            # a relation labelled above its endpoints is stored as an intermediate fact node
            fid = f"{s}~{rel}~{d}"
            nodes[fid] = {"label": "Relation", "cls": rel_lab[rel], "name": f"{rel}",
                          "props": {"relation": rel, "classification": rel_lab[rel], "name": rel}}
            out_edges += [(s, rel, fid, src), (fid, rel, d, src)]
        else:
            out_edges.append((s, rel, d, src))
    return nodes, out_edges, docs
