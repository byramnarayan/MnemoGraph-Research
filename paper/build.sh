#!/bin/sh
# Builds main.pdf. Requires TeX Live with IEEEtran, algorithms, tikz, makecell, booktabs.
set -e
cd "$(dirname "$0")"
pdflatex -interaction=nonstopmode main.tex >/dev/null
bibtex main >/dev/null
pdflatex -interaction=nonstopmode main.tex >/dev/null
pdflatex -interaction=nonstopmode main.tex
