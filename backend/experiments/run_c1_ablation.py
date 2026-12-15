"""
C1 ablation: node-label-only access control (the usual "label the stored items" baseline).
Runs the C1 query-time filters on the AS-SHIPPED graph, whose edges and inferred facts carry no
derived label and whose vector index has one point per node carrying only the node's own label.
Same 70-question no-LLM benchmark as Experiment A; compare with C1_only in responses_nollm.jsonl.
usage: python experiments/run_c1_ablation.py <dataset dir>
"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments import run_experiment as RE
from experiments.analyze import analyze
from experiments.benchmark import build


async def main():
    ds = Path(sys.argv[1])
    RE.CONFIGS["A1_node_labels_only"] = ("aarohan_base", True)
    probes, utility, _, _ = build(ds)
    out = Path("experiments/results/responses_c1_ablation_nollm.jsonl")
    done = {json.loads(l)["key"] for l in out.open()} if out.exists() else set()
    await RE.run_config("A1_node_labels_only", probes + utility, out, done, "Internal", True)
    o, k = analyze(str(out), str(ds))
    Path(str(out).replace(".jsonl", "_summary.json")).write_text(json.dumps({"summary": o, "by_kind": k}, indent=1))
    print(json.dumps(o, indent=1)); print(json.dumps(k, indent=1))

asyncio.run(main())
