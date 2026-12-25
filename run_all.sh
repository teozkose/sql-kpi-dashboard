#!/usr/bin/env bash
# Reproduces every number and figure from scratch; the same steps as `make all`.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH=src
python data/download.py
python -m retailkpi.pipeline build
python -m retailkpi.pipeline run
python -m retailkpi.pipeline report
python -m retailkpi.pipeline app-check
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/01_analysis.ipynb --ExecutePreprocessor.timeout=600
echo "done: see README.md, docs/index.html and results/"
