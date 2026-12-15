"""
C3 attacker-input statistics: number of evidence items per target and DistilBERT token lengths of the
serialized clearance view (share truncated at max_len=192), for policies P0, P1, P1+R.
Writes experiments/results/c3_input_stats.json
usage: python experiments/c3_input_stats.py <dataset dir>
"""
import json, statistics, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transformers import AutoTokenizer
from app.services.security.inference_audit import Policy, text_of
from experiments.run_audit import SECRETS, base_spec, p1_spec, view_of
from experiments.run_c3_benchmark import policy_from


def main():
    ds = Path(sys.argv[1])
    tok = AutoTokenizer.from_pretrained("distilbert-base-uncased")
    audit = json.loads(Path("experiments/results/audit_results.json").read_text())
    nodes, edges, docs, targets = base_spec(ds)
    n1, e1, d1, cls1, pol1 = p1_spec(nodes, edges, docs)
    views = {"P0": view_of(nodes, edges, docs, Policy())[0], "P1": view_of(n1, e1, d1, pol1, cls1)[0],
             "P1R": view_of(n1, e1, d1, policy_from(audit["repair_policy"]), cls1)[0]}
    out = {"tokenizer": "distilbert-base-uncased (WordPiece, uncased)", "vocab_size": tok.vocab_size, "max_len": 192}
    for name, v in views.items():
        for t in SECRETS:
            tg = [x for x in targets if x.ntype == t]
            items = [v.items(x) for x in tg]
            L = [len(tok(text_of(i))["input_ids"]) for i in items]
            out[f"{name}|{t}"] = {"n": len(tg), "items_mean": round(statistics.mean(len(i) for i in items), 1),
                                 "record_hidden": sum(i[0][1] == "record not visible" for i in items),
                                 "tokens_median": statistics.median(L), "tokens_max": max(L),
                                 "share_truncated_at_192": round(sum(l > 192 for l in L) / len(L), 3)}
    Path("experiments/results/c3_input_stats.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
