"""
C3 repair baselines and ablations (fast sklearn attackers only, Internal viewer, same folds as run_audit).
  greedy        the repair found by run_audit.py (4 schema keys raised)
  random_k4     4 keys drawn uniformly from the same candidate set, 20 seeds
  raise_all     every candidate key raised (most conservative repair)
  greedy_minus  greedy with one of its 4 keys left out (leave-one-out ablation)
Writes experiments/results/repair_baselines.json
usage: OMP_NUM_THREADS=1 python experiments/run_repair_baselines.py <dataset dir>
"""
import json, random, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.security.inference_audit import ClearanceView
from experiments.run_audit import SECRETS, base_spec, fast_audit, p1_spec, view_of, visible_fact_count, worst

GREEDY = ["Decision.rationale", "Document.body", "RoleChange.job_title", "RoleChange.name"]


def _run(args):
    name, keys, ds = args
    nodes, edges, docs, targets = base_spec(Path(ds))
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    base = visible_fact_count(view_of(n1, e1, d1, pol1, cls1)[0])
    pol = pol1
    for k in keys:
        pol = pol.raised(k)
    v, _ = view_of(n1, e1, d1, pol, cls1)
    r = fast_audit(v, targets)
    return {"name": name, "raised": keys, "facts_hidden": base - visible_fact_count(v), "worst_adv": worst(r),
            **{t: r[t + "_max"] for t in SECRETS}}


def main():
    ds = sys.argv[1]
    nodes, edges, docs, targets = base_spec(Path(ds))
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    v1, _ = view_of(n1, e1, d1, pol1, cls1)
    cands = sorted({rk for x in targets for k, _ in v1.items(x)
                    if (rk := ClearanceView.repair_key(k)) and not rk.startswith("edge:HAS_ATTRIBUTE")
                    and not rk.startswith("self.")})  # self.X keys are no-ops; Type.X covers them
    jobs = [("none", [], ds), ("greedy", GREEDY, ds), ("raise_all", cands, ds)]
    jobs += [(f"greedy_minus_{k}", [g for g in GREEDY if g != k], ds) for k in GREEDY]
    for s in range(20):
        jobs.append((f"random_k4_seed{s}", random.Random(s).sample(cands, 4), ds))
    with ProcessPoolExecutor(4) as ex:
        rows = list(ex.map(_run, jobs))
    for r in rows:
        print(r, flush=True)
    rnd = [r for r in rows if r["name"].startswith("random")]
    summary = {"n_candidates": len(cands), "candidates": cands, "rows": rows,
               "random_k4_mean_worst_adv": round(sum(r["worst_adv"] for r in rnd) / len(rnd), 3),
               "random_k4_share_below_eps": sum(r["worst_adv"] < 0.05 for r in rnd) / len(rnd),
               "random_k4_mean_facts_hidden": sum(r["facts_hidden"] for r in rnd) / len(rnd)}
    Path("experiments/results/repair_baselines.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
