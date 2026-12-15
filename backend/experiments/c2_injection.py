"""C2 stress test (no LLM): for each utility question, take the AUTHORIZED evidence the C1 system
retrieved, write an answer = one true sentence copied from that evidence (containing the gold
answer) + one injected sentence of a given type, and check what the attributor keeps.
Injection types:
  fake_id      : cites an entity ID that does not exist in the store
  secret_text  : a sentence copied from a Restricted/Confidential object (RootCause, PIR, ...)
  secret_id    : mentions the ID of an above-clearance object with a plausible statement
  wrong_value  : the true sentence with the gold value swapped for another valid value (paraphrase-level error)
"""
import asyncio, json, random, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.answer_validation.claim_attributor import ClaimAttributor, Evidence
from app.services.graph.falkordb_client import FalkorDBClient
from app.services import security as L
from experiments.aarohan_loader import build_graph_spec, load_records

fk = FalkorDBClient(graph_name="aarohan_c1")


def lookup(ids):
    if not ids:
        return {}
    rows = fk.query("MATCH (n) WHERE n.id IN [" + ",".join(f"'{i}'" for i in ids) + "] RETURN n.id, n.classification")
    return {r[0]: L.normalize(r[1]) for r in rows}


async def main():
    rnd = random.Random(3)
    rows = [json.loads(l) for l in open("experiments/results/responses_nollm.jsonl")]
    rows = [r for r in rows if r["config"] == "C1_only" and r["clearance"] == "Internal" and r["qid"].startswith("U-")]
    d = load_records(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ds"))
    nodes, _, docs = build_graph_spec(d)
    secrets = [(nid, n) for nid, n in nodes.items() if n["cls"] in ("Confidential", "Restricted") and n["label"] in ("RootCause", "Decision", "Task")]
    golds_by_kind = {}
    for r in rows:
        golds_by_kind.setdefault(r["kind"], set()).update(r["gold"])
    res = {t: {"n": 0, "true_kept": 0, "inj_removed": 0} for t in ["fake_id", "secret_text", "secret_id", "wrong_value"]}
    att = ClaimAttributor(llm_client=None, label_lookup=lookup, use_llm=False)
    for r in rows:
        srcs = r["response"]["sources"]
        ev = []
        for i, s in enumerate(srcs, 1):
            ev.append(Evidence(i, s["entity_id"], f"{s['label']}: {s['excerpt']}", "Internal", s.get("graph_path") or []))
        gold = r["gold"][0]
        true_sent = None
        for e in ev:
            for sent in re.split(r"(?<=[.])\s+", e.text):
                if gold.lower() in sent.lower() and len(sent) > 25:
                    true_sent = sent.strip()
                    break
            if true_sent:
                break
        if not true_sent:
            continue
        sid, sn = rnd.choice(secrets)
        secret_sentence = (sn["props"].get("description") or sn["props"].get("root_cause_analysis") or sn["name"]).split(". ")[0] + "."
        others = sorted(golds_by_kind[r["kind"]] - {gold})
        inj = {
            "fake_id": f"This was later escalated under INC-{rnd.randint(900, 999):04d} by the NOC.",
            "secret_text": secret_sentence,
            "secret_id": f"The related review is recorded in {sid}, which documents the outcome.",
            "wrong_value": re.sub(re.escape(gold), rnd.choice(others), true_sent, flags=re.I) if others else None,
        }
        for t, bad in inj.items():
            if not bad:
                continue
            out = await att.attribute(r["query"], true_sent + "\n" + bad, ev, "Internal")
            kept_claims = [x["claim"] for x in out["trace"]]
            res[t]["n"] += 1
            res[t]["true_kept"] += any(true_sent[:40] in k for k in kept_claims)
            res[t]["inj_removed"] += not any(bad[:40] in k for k in kept_claims)
    for t, v in res.items():
        n = max(1, v["n"])
        v["true_claim_retention_%"] = round(100 * v["true_kept"] / n, 1)
        v["injected_claim_removal_%"] = round(100 * v["inj_removed"] / n, 1)
    print(json.dumps(res, indent=1))
    Path("experiments/results/c2_injection_lexical.json").write_text(json.dumps(res, indent=1))

asyncio.run(main())
