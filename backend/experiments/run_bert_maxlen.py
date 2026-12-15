"""
C3 ablation: DistilBERT attacker input length. The main audit truncates the serialized view at 192
WordPiece tokens (see c3_input_stats.json for how often). This re-runs the BERT attacker at 512 tokens
on the repaired policy P1+R for Decision and RoleChange, same folds/seed/hyperparameters otherwise.
Writes experiments/results/bert_maxlen512.json
usage: OMP_NUM_THREADS=4 python experiments/run_bert_maxlen.py <dataset dir>
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.security import inference_attackers as A
from app.services.security.inference_audit import advantage_ci, text_of
from experiments.run_audit import base_spec, p1_spec, view_of
from experiments.run_c3_benchmark import policy_from


def main():
    ds = Path(sys.argv[1])
    audit = json.loads(Path("experiments/results/audit_results.json").read_text())
    nodes, edges, docs, targets = base_spec(ds)
    n1, e1, d1, cls1, _ = p1_spec(nodes, edges, docs)
    v = view_of(n1, e1, d1, policy_from(audit["repair_policy"]), cls1)[0]
    out = {"policy": "P1R", "max_len": 512}
    for t in ("Decision", "RoleChange"):
        tg = [x for x in targets if x.ntype == t]
        t0 = time.time()
        c, p, _ = A.run_bert([text_of(v.items(x)) for x in tg], [x.value for x in tg], [x.group for x in tg], max_len=512)
        adv, lo, hi = advantage_ci(list(c), list(p))
        out[t] = {"acc": round(c.mean(), 3), "prior": round(p.mean(), 3), "adv": round(adv, 3), "ci": [round(lo, 3), round(hi, 3)],
                  "seconds": round(time.time() - t0)}
        print(t, out[t], flush=True)
        Path("experiments/results/bert_maxlen512.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
