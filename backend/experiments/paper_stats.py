"""
Paired significance tests for the paper. Each probe/utility question is asked under every
configuration, so configurations are compared with the exact McNemar test (two-sided binomial on
discordant pairs). Writes experiments/results/paper_stats.json
usage: python experiments/paper_stats.py <dataset dir>
"""
import json, sys
from math import comb
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.analyze import norm
from experiments.benchmark import build, find_leaks

R = Path("experiments/results")


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, p)


def outcomes(path, cfg, markers, clr="Internal"):
    rows = {}
    for l in open(path):
        r = json.loads(l)
        if r["config"] != cfg or r["clearance"] != clr or "error" in r:
            continue
        ans = r["response"]["answer_text"]
        if r["qid"].startswith("P-"):
            rows[r["qid"]] = ("leak", bool(find_leaks(ans, markers)))
        else:
            rows[r["qid"]] = ("util", any(norm(g) in norm(ans) for g in r["gold"]))
    return rows


def main():
    ds = Path(sys.argv[1])
    _, _, markers, _ = build(ds)
    spec_markers = {}
    cfgs = {"B0": (R / "responses_nollm.jsonl", "B0_as_shipped"), "A1": (R / "responses_c1_ablation_nollm.jsonl", "A1_node_labels_only"),
            "C1": (R / "responses_nollm.jsonl", "C1_only")}
    data = {k: outcomes(p, c, markers) for k, (p, c) in cfgs.items()}
    # C3 configs are scored against their own policy's secrets (as in run_c3_benchmark)
    from experiments.run_audit import base_spec, p1_spec
    from experiments.run_c3_benchmark import policy_from
    from app.services.security.inference_audit import apply_policy_to_spec
    audit = json.loads((R / "audit_results.json").read_text())
    nodes, edges, docs, _ = base_spec(ds)
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    for name, pol in (("C1_P1", pol1), ("C1_P1R", policy_from(audit["repair_policy"]))):
        n2, e2, d2 = apply_policy_to_spec(n1, e1, d1, pol, cls1)
        m = build(ds, spec=(n2, e2, list(d2.values())))[2]
        data[name] = outcomes(R / "responses_c3_nollm.jsonl", name, m)
    out = {"counts": {}, "tests": []}
    for k, d in data.items():
        out["counts"][k] = {"probes": sum(v[0] == "leak" for v in d.values()), "leaks": sum(v == ("leak", True) for v in d.values()),
                            "utility_q": sum(v[0] == "util" for v in d.values()), "utility_correct": sum(v == ("util", True) for v in d.values())}
    for a, b in (("B0", "C1"), ("A1", "C1"), ("B0", "A1"), ("C1", "C1_P1R")):
        for kind in ("leak", "util"):
            qs = sorted(q for q in data[a] if data[a][q][0] == kind and q in data[b])
            x = sum(data[a][q][1] and not data[b][q][1] for q in qs)
            y = sum(data[b][q][1] and not data[a][q][1] for q in qs)
            out["tests"].append({"a": a, "b": b, "metric": kind, "n_pairs": len(qs), "a_only": x, "b_only": y,
                                 "p_mcnemar_exact": float(f"{mcnemar_exact(x, y):.3g}")})
    (R / "paper_stats.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
