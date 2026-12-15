# IEEE conference paper (6 pages, IEEEtran)

`main.tex` + `refs.bib` → `main.pdf`. Every number in the paper comes from the result files in
`backend/experiments/results/`; the figures are drawn from those files by `figures/make_figures.py`.

## Build

```
pip install matplotlib            # figures only
python figures/make_figures.py    # writes figures/fig_*.pdf from the stored results
./build.sh                        # pdflatex + bibtex + pdflatex x2
pdfinfo main.pdf | grep Pages     # must print 6
```
TeX Live packages needed: IEEEtran, algorithms, tikz (pgf), makecell, booktabs, multirow
(Debian/Ubuntu: texlive-latex-extra texlive-publishers texlive-pictures texlive-science).

## Where each number comes from

| Paper element | Source file | Script |
|---|---|---|
| Table II, data quality | `data_quality.json` | `experiments/data_quality.py` |
| Table IV, Fig. 4 (exposure) | `responses_nollm_summary.json`, `responses_c1_ablation_nollm_summary.json`, `responses_c3_nollm_summary.json` | `run_experiment.py`, `run_c1_ablation.py`, `run_c3_benchmark.py`, `analyze.py` |
| McNemar p-values | `paper_stats.json` | `experiments/paper_stats.py` |
| Table V, Fig. 5 (attackers) | `audit_results.json` | `experiments/run_audit.py` |
| Table VI, Fig. 6 (repair) | `repair_baselines.json` | `experiments/run_repair_baselines.py` |
| Table VII, 512-token check | `c3_input_stats.json`, `bert_maxlen512.json` | `c3_input_stats.py`, `run_bert_maxlen.py` |

## Before submission

- Replace the author block (left as a placeholder).
- References marked in `refs.bib` as standard (cited from knowledge) should have their pages checked.
- The as-shipped leak rate is 62.9% (22/35). An earlier project report said 57.1%; that figure came from
  a leak scorer whose excluded "system vocabulary" still contained a since-removed source file. All
  configurations are now scored with the same scorer.
