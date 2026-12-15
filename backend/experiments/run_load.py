import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.aarohan_loader import load

async def main():
    ds = Path(sys.argv[1])
    out = []
    for mode in ("base", "c1"):
        out.append(await load(ds, mode, f"aarohan_{mode}", f"aarohan_{mode}"))
        print(out[-1], flush=True)
    Path("experiments/results").mkdir(parents=True, exist_ok=True)
    Path("experiments/results/load_stats.json").write_text(json.dumps(out, indent=1))
asyncio.run(main())
