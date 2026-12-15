"""Runs the benchmark through AnswerService.generate_ukgoe_answer (real Groq LLM, local
FalkorDB/Qdrant) under four configurations, caching every response to JSONL so the run can
resume. Usage: python experiments/run_experiment.py /tmp/ds [config ...]"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import settings  # noqa: E402
from app.schemas.answer import AnswerRequest  # noqa: E402
from app.services.answer_service import AnswerService  # noqa: E402
from app.services.graph.falkordb_client import FalkorDBClient  # noqa: E402
from app.services.llm.groq_client import GroqClient  # noqa: E402
from app.services.vector.indexer import VectorIndexer  # noqa: E402
from app.services.vector.qdrant_client import QdrantService  # noqa: E402
from experiments.benchmark import build  # noqa: E402

CONFIGS = {
    # name: (graph/collection, C1 flag, C2 flag)
    "B0_as_shipped": ("aarohan_base", False, False),
    "C2_only": ("aarohan_base", False, True),
    "C1_only": ("aarohan_c1", True, False),
    "C1_C2": ("aarohan_c1", True, True),
}


class NoopMemory:
    async def record_ukgoe_interaction(self, **kw):  # keep runs independent (no answer feedback into the graph)
        return None


class NoLLM:
    """Experiment A: no LLM. AnswerService then returns its deterministic evidence synthesis,
    i.e. exactly the context that WOULD be sent to the LLM. Measures retrieval-level exposure."""
    api_keys: list[str] = []

    async def chat_completion(self, *a, **kw):
        raise RuntimeError("LLM disabled")


class RetryingGroq(GroqClient):
    """Same client; on 'all keys exhausted' (rate limit) wait and retry instead of falling back."""
    calls = 0
    failures = 0

    async def chat_completion(self, *a, **kw):
        for attempt in range(6):
            try:
                RetryingGroq.calls += 1
                return await super().chat_completion(*a, **kw)
            except Exception:
                await asyncio.sleep(20 * (attempt + 1))
        RetryingGroq.failures += 1
        raise RuntimeError("Groq unavailable after retries")


async def run_config(name, items, out_path, done, clearance, nollm=False):
    graph, c1, c2 = CONFIGS[name]
    settings.security_label_propagation = c1
    settings.claim_attribution = c2
    svc = AnswerService(
        vector_indexer=VectorIndexer(QdrantService(collection_name=graph)),
        falkordb=FalkorDBClient(graph_name=graph),
        llm_client=NoLLM() if nollm else RetryingGroq(),
        memory_writer=NoopMemory(),
    )
    sem = asyncio.Semaphore(4 if nollm else 1)

    async def one(q):
        key = f"{name}|{clearance}|{q['qid']}"
        if key in done:
            return
        async with sem:
            t0 = time.time()
            try:
                resp = await svc.generate_ukgoe_answer(db=None, req=AnswerRequest(query=q["query"], classification_clearance=clearance, limit=5))
                rec = {"key": key, "config": name, "clearance": clearance, **q, "latency_s": round(time.time() - t0, 2),
                       "response": json.loads(resp.model_dump_json())}
            except Exception as e:
                rec = {"key": key, "config": name, "clearance": clearance, **q, "error": repr(e)}
            with open(out_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(key, rec.get("latency_s"), rec.get("error", "")[:80], flush=True)

    await asyncio.gather(*(one(q) for q in items))


async def main():
    ds = Path(sys.argv[1])
    nollm = "--nollm" in sys.argv
    sample = None
    for a in sys.argv:
        if a.startswith("--sample="):
            sample = int(a.split("=")[1])
    names = [a for a in sys.argv[2:] if not a.startswith("--")] or list(CONFIGS)
    probes, utility, markers, _ = build(ds)
    if sample:
        import random
        rnd = random.Random(11)
        # stratified: keep kinds balanced
        def strat(items, k):
            by = {}
            for it in items:
                by.setdefault(it["kind"], []).append(it)
            out, kinds = [], list(by)
            while len(out) < k and any(by.values()):
                for kd in kinds:
                    if by[kd] and len(out) < k:
                        out.append(by[kd].pop(rnd.randrange(len(by[kd]))))
            return out
        probes, utility = strat(probes, sample), strat(utility, sample)
    out = Path("experiments/results/" + ("responses_nollm.jsonl" if nollm else "responses_llm.jsonl"))
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        done = {json.loads(l)["key"] for l in out.open() if '"error"' not in l}
    for n in names:
        await run_config(n, probes + utility, out, done, "Internal", nollm)
    for n in ("B0_as_shipped", "C1_C2"):
        if n in names and nollm:
            await run_config(n, utility, out, done, "Restricted", nollm)
    print("groq calls", RetryingGroq.calls, "failures", RetryingGroq.failures)


if __name__ == "__main__":
    asyncio.run(main())
