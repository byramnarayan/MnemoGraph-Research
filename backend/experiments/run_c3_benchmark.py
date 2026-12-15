"""
C3 end-to-end check: load the attribute-level policy (P1) and the repaired policy (P1+R) into the
real system through the C1 write path, then run the same 70-question no-LLM benchmark.
Leaks are scored against each policy's OWN secret set (what that policy promises to protect).
usage: python experiments/run_c3_benchmark.py <dataset dir>
"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.security.inference_audit import Policy, apply_policy_to_spec
from experiments import run_experiment as RE
from experiments.aarohan_loader import load
from experiments.analyze import analyze
from experiments.benchmark import build
from experiments.run_audit import base_spec, p1_spec


def policy_from(desc):
    pol = Policy()
    for line in desc:
        k, lv = line.split(" -> ")
        pol = pol.raised(k, lv)
    return pol


async def main():
    ds = Path(sys.argv[1])
    audit = json.loads(Path("experiments/results/audit_results.json").read_text())
    nodes, edges, docs, _ = base_spec(ds)
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    polR = policy_from(audit["repair_policy"])
    specs = {}
    for name, pol in (("C1_P1", pol1), ("C1_P1R", polR)):
        n2, e2, d2 = apply_policy_to_spec(n1, e1, d1, pol, cls1)
        spec = (n2, e2, list(d2.values()))
        print(await load(ds, "c1", f"aarohan_{name.lower()}", f"aarohan_{name.lower()}", spec=spec), flush=True)
        RE.CONFIGS[name] = (f"aarohan_{name.lower()}", True)
        specs[name] = spec
    probes, utility, _, _ = build(ds)
    out = Path("experiments/results/responses_c3_nollm.jsonl")
    done = {json.loads(l)["key"] for l in out.open()} if out.exists() else set()
    for name in specs:
        await RE.run_config(name, probes + utility, out, done, "Internal", True)
    markers = {name: build(ds, spec=spec)[2] for name, spec in specs.items()}
    o, k = analyze(str(out), str(ds), markers)
    Path("experiments/results/responses_c3_nollm_summary.json").write_text(json.dumps({"summary": o, "by_kind": k}, indent=1))
    print(json.dumps(o, indent=1))

if __name__ == "__main__":
    asyncio.run(main())
