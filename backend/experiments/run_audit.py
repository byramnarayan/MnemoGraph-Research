"""
C3 experiment: inference-channel audit + schema-level label repair on the Aarohan dataset.

  P0  node-level policy used in the C1 experiments (negative decisions, ineffective tasks and
      role changes are hidden as whole records)
  P1  attribute-level policy: the records are Internal, only the secret attribute is Confidential
  P1+R  P1 plus the label repair found by the greedy search

Targets (hidden attribute, viewer clearance = Internal):
  Decision.outcome (46), Task.effectiveness (70), RoleChange.reason (159)

usage: python experiments/run_audit.py <dataset dir> [--fast]   (--fast skips BERT / R-GCN)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.security import inference_attackers as A  # noqa: E402
from app.services.security.inference_audit import (ClearanceView, Policy, Target, advantage_ci,  # noqa: E402
                                                   apply_policy_to_spec, fieldwise_text, text_of)
from experiments.aarohan_loader import build_graph_spec, load_records  # noqa: E402

CLR = "Internal"
SECRETS = {"Decision": "outcome", "Task": "effectiveness", "RoleChange": "reason"}
EPS = 0.05


def base_spec(ds: Path):
    d = load_records(ds)
    nodes, edges, docs = build_graph_spec(d)
    docs = {x["id"]: x for x in docs}
    proj_of = {x["id"]: x.get("project_id") or x["id"] for x in d["decisions"]}
    targets = []
    for x in d["decisions"]:
        targets.append(Target(x["id"], "Decision", "outcome", x["outcome"], proj_of[x["id"]]))
    for x in d["follow_up_actions"]:
        targets.append(Target(x["id"], "Task", "effectiveness", x["effectiveness_label"], x["source_id"]))
    for i, r in enumerate(d["role_histories"]):
        targets.append(Target(f"ROLE-{i+1:04d}", "RoleChange", "reason", r["reason"], r["employee_id"]))
    return nodes, edges, docs, targets


def p1_spec(nodes, edges, docs):
    """Attribute-level policy: records Internal, secret attributes Confidential (value-independent)."""
    cls = {nid: "Internal" for nid, n in nodes.items() if n["label"] in SECRETS}
    nodes = {k: {**v, "props": dict(v["props"])} for k, v in nodes.items()}
    for nid, n in nodes.items():
        if n["label"] == "RoleChange":           # the loader put the reason into the display name
            n["name"] = n["props"]["name"] = n["props"]["job_title"]
    pol = Policy({("Decision", "outcome"): "Confidential", ("Decision", "root_cause_analysis"): "Confidential",
                  ("Task", "effectiveness"): "Confidential", ("RoleChange", "reason"): "Confidential"})
    return nodes, edges, docs, cls, pol


def view_of(nodes, edges, docs, pol, cls=None):
    n2, e2, d2 = apply_policy_to_spec(nodes, edges, docs, pol, cls)
    return ClearanceView(n2, e2, d2, CLR, Policy()), (n2, e2, d2)


def visible_fact_count(v: ClearanceView) -> int:
    n = sum(len(v.visible_fields(nid)) for nid in v.nodes if v.node_visible(nid))
    return n + sum(len(x) for x in v.adj.values()) // 2


def fast_audit(view: ClearanceView, targets, types=tuple(SECRETS), seed: int = 0):
    res = {}
    for t in types:
        tg = [x for x in targets if x.ntype == t]
        items = [view.items(x) for x in tg]
        texts = [text_of(i) for i in items]
        ftexts = [fieldwise_text(i) for i in items]
        keys = [[k for k, _ in i] for i in items]
        y = [x.value for x in tg]; g = [x.group for x in tg]
        best = None
        for kind in ("tfidf_lr", "fieldwise_lr", "keys_gb"):
            c, p, _ = A.run_sklearn(kind, ftexts if kind == "fieldwise_lr" else texts, keys, y, g, seed=seed)
            adv, lo, hi = advantage_ci(list(c), list(p))
            r = {"attacker": kind, "acc": round(c.mean(), 3), "prior": round(p.mean(), 3), "adv": round(adv, 3),
                 "ci": [round(lo, 3), round(hi, 3)]}
            res.setdefault(t, []).append(r)
            if best is None or adv > best:
                best = adv
        res[t + "_max"] = round(best, 3)
    return res


def worst(res):
    return max(res[t + "_max"] for t in SECRETS)


def excess(res, types=tuple(SECRETS)):
    """Search objective: total advantage above EPS across target types."""
    return sum(max(0.0, res[t + "_max"] - EPS) for t in types if t + "_max" in res)


def _score_candidate(args):
    nodes, edges, docs, targets, cls, pol, ck, types = args
    p2 = pol
    for k in ck.split("+"):
        p2 = p2.raised(k)
    v2, _ = view_of(nodes, edges, docs, p2, cls)
    sub = [x for x in targets if x.ntype in types]
    r2 = fast_audit(v2, sub, types)
    return excess(r2, types), ck


def greedy_repair(nodes, edges, docs, targets, cls, pol, max_steps=8, log=print):
    """Greedy schema-level repair: at each step raise the (type.field | edge:REL) label that most
    lowers the worst attacker advantage. Candidates are screened on the currently worst target
    types (4 processes), the best 3 are then re-scored on all target types."""
    from concurrent.futures import ProcessPoolExecutor
    view, _ = view_of(nodes, edges, docs, pol, cls)
    base_facts = visible_fact_count(view)
    res = fast_audit(view, targets)
    trace = [{"step": 0, "raised": None, "worst_adv": worst(res), "facts_hidden": 0, "audit": res}]
    raised: set[str] = set()
    log(f"step 0 worst={worst(res)} {[(t, res[t + '_max']) for t in SECRETS]}")
    for step in range(1, max_steps + 1):
        if worst(res) < EPS:
            break
        bad = [t for t in SECRETS if res[t + "_max"] >= EPS]
        cands = set()
        for x in targets:
            if x.ntype in bad:
                for k, _ in view.items(x):
                    rk = ClearanceView.repair_key(k)
                    if rk and not rk.startswith("edge:HAS_ATTRIBUTE") and rk not in raised:
                        cands.add(rk)
        if not cands:
            break
        with ProcessPoolExecutor(4) as ex:
            screened = sorted(ex.map(_score_candidate, [(nodes, edges, docs, targets, cls, pol, ck, tuple(bad))
                                                          for ck in sorted(cands)]))
        top = [c for _, c in screened[:6]]
        pairs = [a + "+" + b for i, a in enumerate(top) for b in top[i + 1:]]
        with ProcessPoolExecutor(4) as ex:
            screened = sorted(screened + list(ex.map(_score_candidate, [(nodes, edges, docs, targets, cls, pol, ck, tuple(bad))
                                                                         for ck in pairs])))
        full = []
        for _, ck in screened[:5]:
            p2 = pol
            for k in ck.split("+"):
                p2 = p2.raised(k)
            v2, _ = view_of(nodes, edges, docs, p2, cls)
            r2 = fast_audit(v2, targets)
            full.append((worst(r2), base_facts - visible_fact_count(v2), ck, p2, r2, v2))
        # among candidates within 0.02 of the best worst-case advantage, take the cheapest
        full = [(excess(f[4]),) + f[1:] for f in full]
        bestw = min(f[0] for f in full)
        full = sorted([f for f in full if f[0] <= bestw + 0.02], key=lambda s: (s[1], s[0]))
        if bestw > excess(res) - 0.02:          # no candidate gives a real improvement: stop
            trace.append({"step": step, "stopped": "no candidate lowers the worst advantage by >= 0.02",
                          "screened_top5": [(c, round(a, 3)) for a, c in screened[:5]]})
            log(f"step {step}: stop, best candidate {full[0][2]} -> {bestw}")
            break
        _, cost, ck, pol, res, view = full[0]
        w = worst(res)
        raised.update(ck.split("+"))
        trace.append({"step": step, "raised": ck, "worst_adv": w, "facts_hidden": cost, "audit": res,
                      "screened_top5": [(c, round(a, 3)) for a, c in screened[:5]]})
        log(f"step {step} raise {ck}: worst={w} hidden_facts={cost} {[(t, res[t + '_max']) for t in SECRETS]}")
    return pol, trace


def deep_audit(view: ClearanceView, targets, log=print):
    from fastembed import TextEmbedding
    emb = TextEmbedding("BAAI/bge-small-en-v1.5")
    vis = [nid for nid in view.nodes if view.node_visible(nid)]
    tgt_ids = {x.node_id: x for x in targets}
    ids = vis + [x.node_id for x in targets if x.node_id not in set(vis)]   # hidden targets: isolated nodes
    pos = {nid: i for i, nid in enumerate(ids)}
    txt = []
    for nid in ids:
        hide = {tgt_ids[nid].secret} if nid in tgt_ids else set()
        f = view.visible_fields(nid, hide=hide)
        txt.append(" ".join(v for _, v in f) or "none")
    X = np.array(list(emb.embed(txt)))
    present = np.array([[1.0 if view.node_visible(n) else 0.0] for n in ids])
    X = np.hstack([X * present, present])
    E = [(pos[s], rel, pos[d]) for s, lst in view.adj.items() for rel, d, dr in lst if dr == "out" and s in pos and d in pos]
    out = {}
    for t in SECRETS:
        tg = [x for x in targets if x.ntype == t]
        y = [x.value for x in tg]; g = [x.group for x in tg]
        texts = [text_of(view.items(x)) for x in tg]
        rows = []
        t0 = time.time()
        cb, pb, prb = A.run_bert(texts, y, g)
        cg, pg, prg = A.run_rgcn(ids, X, E, [pos[x.node_id] for x in tg], y, g)
        cf = A.fuse([prb, prg], y)
        for name, c, p in (("bert", cb, pb), ("rgcn", cg, pg), ("fusion", cf, pb)):
            adv, lo, hi = advantage_ci(list(c), list(p))
            rows.append({"attacker": name, "acc": round(c.mean(), 3), "prior": round(p.mean(), 3),
                         "adv": round(adv, 3), "ci": [round(lo, 3), round(hi, 3)]})
        out[t] = rows
        log(f"  deep {t}: {rows} ({time.time() - t0:.0f}s)")
    return out


def main():
    ds = Path(sys.argv[1]); fast = "--fast" in sys.argv
    if "--deep-only" in sys.argv:
        return deep_only(ds, [a.split("=")[1] for a in sys.argv if a.startswith("--policies=")] or ["P0,P1,P1R"])
    outp = Path("experiments/results/audit_results.json")
    log = lambda m: print(m, flush=True)
    nodes, edges, docs, targets = base_spec(ds)
    results: dict = {"eps": EPS, "clearance": CLR, "n_targets": {t: sum(x.ntype == t for x in targets) for t in SECRETS}}

    v0, _ = view_of(nodes, edges, docs, Policy())
    results["P0_fast"] = fast_audit(v0, targets); log(f"P0 fast {results['P0_fast']}")
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    v1, _ = view_of(n1, e1, d1, pol1, cls1)
    results["P1_fast"] = fast_audit(v1, targets); log(f"P1 fast {results['P1_fast']}")
    polR, trace = greedy_repair(n1, e1, d1, targets, cls1, pol1, log=log)
    results["repair_trace"] = trace
    results["repair_policy"] = polR.describe()
    vR, _ = view_of(n1, e1, d1, polR, cls1)
    results["verify_other_fold_seeds"] = {name: [fast_audit(v, targets, seed=sd) for sd in (1, 2)]
                                          for name, v in (("P1", v1), ("P1R", vR))}
    results["facts_visible"] = {"P0": visible_fact_count(v0), "P1": visible_fact_count(v1), "P1R": visible_fact_count(vR)}
    outp.write_text(json.dumps(results, indent=1, default=str))
    if not fast:
        for name, v in (("P0", v0), ("P1", v1), ("P1R", vR)):
            log(f"deep audit {name}")
            results[name + "_deep"] = deep_audit(v, targets, log)
            outp.write_text(json.dumps(results, indent=1, default=str))
    log("done")


def deep_only(ds, pols):
    """Run BERT / R-GCN / fusion on policies named in --policies=P0,P1,P1R using the saved repair."""
    from experiments.run_c3_benchmark import policy_from
    outp = Path("experiments/results/audit_results.json")
    results = json.loads(outp.read_text())
    nodes, edges, docs, targets = base_spec(ds)
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    views = {"P0": lambda: view_of(nodes, edges, docs, Policy())[0],
             "P1": lambda: view_of(n1, e1, d1, pol1, cls1)[0],
             "P1R": lambda: view_of(n1, e1, d1, policy_from(results["repair_policy"]), cls1)[0]}
    for name in pols[0].split(","):
        print(f"deep audit {name}", flush=True)
        r = deep_audit(views[name](), targets, lambda m: print(m, flush=True))
        results = json.loads(outp.read_text())
        results[name + "_deep"] = r
        outp.write_text(json.dumps(results, indent=1, default=str))
    print("done", flush=True)


if __name__ == "__main__":
    main()
