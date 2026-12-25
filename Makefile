PY ?= python
export PYTHONPATH := src

.PHONY: data build run report notebook app-check test lint app all

data:
	$(PY) data/download.py

build: data
	$(PY) -m retailkpi.pipeline build

run: build
	$(PY) -m retailkpi.pipeline run

report:
	$(PY) -m retailkpi.pipeline report

notebook:
	$(PY) -m jupyter nbconvert --to notebook --execute --inplace notebooks/01_analysis.ipynb --ExecutePreprocessor.timeout=600

app-check:
	$(PY) -m retailkpi.pipeline app-check

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .

all: run report app-check notebook

app:
	$(PY) -m streamlit run app/streamlit_app.py
