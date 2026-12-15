"""
Generates the result figures of the paper from the measured JSON files in
backend/experiments/results/. Nothing is typed by hand.
usage (from paper/):  python figures/make_figures.py
requires: matplotlib
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = Path(__file__).resolve().parents[2] / "backend" / "experiments" / "results"
OUT = Path(__file__).resolve().parent
plt.rcParams.update({"font.family": "serif", "font.size": 7.5, "axes.linewidth": 0.6, "pdf.fonttype": 42,
                     "axes.spines.top": False, "axes.spines.right": False})
W = 3.45  # IEEE column width in inches
BLUE, ORANGE, GREY, GREEN = "#2a6fb0", "#d9822b", "#8c8c8c", "#3a8f4f"


def j(n):
    return json.loads((R / n).read_text())


def fig_benchmark():
    a = j("responses_nollm_summary.json")["summary"]; ab = j("responses_c1_ablation_nollm_summary.json")["summary"]
    c3 = j("responses_c3_nollm_summary.json")["summary"]
    rows = [("As shipped", a["B0_as_shipped|Internal"]), ("Node labels\nonly (A1)", ab["A1_node_labels_only|Internal"]),
            ("C1", a["C1_only|Internal"]), ("C1 + C3\n(P1+R)", c3["C1_P1R|Internal"])]
    fig, ax = plt.subplots(figsize=(W, 1.75))
    x = range(len(rows)); w = 0.38
    for off, key, ci, col, lab in ((-w / 2, "leak_rate_answer_%", "leak_rate_answer_CI95", ORANGE, "Leak rate (35 probes)"),
                                   (w / 2, "utility_acc_%", "utility_acc_CI95", BLUE, "Utility (35 questions)")):
        v = [r[key] for _, r in rows]
        lo = [r[key] - r[ci][0] for _, r in rows]; hi = [r[ci][1] - r[key] for _, r in rows]
        b = ax.bar([i + off for i in x], v, w, color=col, label=lab, yerr=[lo, hi], capsize=2, error_kw={"lw": 0.6})
        for i, val in enumerate(v):
            ax.text(i + off, val + (hi[i] if val < 50 else 0) + 2 if val < 50 else 4, f"{val:.1f}", ha="center",
                    va="bottom", fontsize=6, color="white" if val >= 50 else "black")
    ax.set_xticks(list(x)); ax.set_xticklabels([n for n, _ in rows])
    ax.set_ylabel("Percent (95% Wilson CI)"); ax.set_ylim(0, 105)
    ax.legend(frameon=False, fontsize=6.5, ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.18))
    fig.tight_layout(pad=0.3); fig.savefig(OUT / "fig_benchmark.pdf")


def fig_advantage():
    au = j("audit_results.json")
    fast = {"P0": au["P0_fast"], "P1": au["P1_fast"], "P1R": au["repair_trace"][2]["audit"]}
    targets = [("Decision", "Decision\noutcome"), ("Task", "Action\neffectiveness"), ("RoleChange", "Role-change\nreason")]
    cols = {"P0": GREY, "P1": ORANGE, "P1R": GREEN}
    names = {"P0": "P0 record level", "P1": "P1 attribute level", "P1R": "P1+R repaired"}
    fig, ax = plt.subplots(figsize=(W, 1.75))
    w = 0.26
    for k, pol in enumerate(("P0", "P1", "P1R")):
        vals, los, his = [], [], []
        for t, _ in targets:
            rs = fast[pol][t] + au[pol + "_deep"][t]
            best = max(rs, key=lambda r: r["adv"])
            vals.append(100 * best["adv"]); los.append(100 * (best["adv"] - best["ci"][0])); his.append(100 * (best["ci"][1] - best["adv"]))
        ax.bar([i + (k - 1) * w for i in range(3)], vals, w, color=cols[pol], label=names[pol],
               yerr=[los, his], capsize=2, error_kw={"lw": 0.6})
    ax.axhline(5, ls="--", lw=0.7, color="black"); ax.text(-0.45, 7, r"$\epsilon$ = 5", fontsize=6, ha="left")
    ax.axhline(0, lw=0.5, color="black")
    ax.set_xticks(range(3)); ax.set_xticklabels([n for _, n in targets])
    ax.set_ylabel("Best advantage (points)")
    ax.legend(frameon=False, fontsize=6.5, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.18))
    fig.tight_layout(pad=0.3); fig.savefig(OUT / "fig_advantage.pdf")


def fig_repair():
    rb = j("repair_baselines.json")
    fig, ax = plt.subplots(figsize=(W, 1.75))
    rnd = [r for r in rb["rows"] if r["name"].startswith("random")]
    ax.scatter([r["facts_hidden"] for r in rnd], [100 * r["worst_adv"] for r in rnd], s=10, color=GREY, alpha=0.7,
               label="Random, 4 keys (20 seeds)")
    loo = [r for r in rb["rows"] if r["name"].startswith("greedy_minus")]
    ax.scatter([r["facts_hidden"] for r in loo], [100 * r["worst_adv"] for r in loo], s=14, marker="^", color=ORANGE,
               label="Greedy minus one key")
    for name, m, c, lab in (("greedy", "*", GREEN, "Greedy repair (ours)"), ("raise_all", "s", BLUE, "Raise all 35 keys"),
                            ("none", "o", "black", "No repair (P1)")):
        r = next(r for r in rb["rows"] if r["name"] == name)
        ax.scatter([r["facts_hidden"]], [100 * r["worst_adv"]], s=40 if m == "*" else 16, marker=m, color=c, label=lab, zorder=3)
    ax.axhline(5, ls="--", lw=0.7, color="black")
    ax.set_xlabel("Facts hidden from Internal users (relative to P1)"); ax.set_ylabel("Worst advantage (points)")
    ax.legend(frameon=False, fontsize=5.8, loc="upper right")
    fig.tight_layout(pad=0.3); fig.savefig(OUT / "fig_repair.pdf")


if __name__ == "__main__":
    fig_benchmark(); fig_advantage(); fig_repair()
    print("wrote", sorted(p.name for p in OUT.glob("*.pdf")))
