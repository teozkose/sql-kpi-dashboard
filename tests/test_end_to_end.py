"""Build, analyse and report on the synthetic shop."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from retailkpi import pipeline, report
from retailkpi.config import ROOT


@pytest.fixture(scope="module")
def metrics(built, cfg):
    pipeline.run(cfg)
    return json.loads((Path(cfg["paths"]["results"]) / "metrics.json").read_text())


def test_run_writes_consistent_metrics(metrics, cfg):
    k = metrics["kpis"]["fy2011"]
    assert k["avg_order_value"] == pytest.approx(k["revenue"] / k["orders"])
    assert k["net_revenue"] == pytest.approx(k["revenue"] - k["returned_value"])
    assert sum(s["n"] for s in metrics["cleaning"]["statuses"]) == metrics["build"]["raw"]["rows"]
    assert len(list(Path(cfg["paths"]["results"]).glob("*.png"))) == 7


def test_readme_template_has_a_value_for_every_placeholder(metrics):
    text = report.fill((ROOT / "README.template.md").read_text(), metrics, report.md_table)
    assert "{{" not in text


def test_markdown_converter_handles_the_subset():
    page = report.markdown_to_html("# T\n\nA **b** `c < d`\n\n- one\n- two\n\n![alt](results/x.png)")
    assert "<h1>T</h1>" in page and "<b>b</b>" in page and "c &lt; d" in page
    assert page.count("<li>") == 2 and 'src="figures/x.png"' in page
