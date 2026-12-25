"""Scores for the value models, and bootstrap intervals for the headline KPIs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd


def ci(samples: np.ndarray, level: float = 0.95) -> list[float]:
    """Percentile interval."""
    tail = 100 * (1 - level) / 2
    lo, hi = np.percentile(samples, [tail, 100 - tail])
    return [float(lo), float(hi)]


def bootstrap_mean(values: np.ndarray, n_boot: int, seed: int) -> list[float]:
    """95% interval for a mean, resampling rows."""
    rng = np.random.default_rng(seed)
    values = np.asarray(values, dtype=float)
    return ci(np.array([values[rng.integers(0, len(values), len(values))].mean() for _ in range(n_boot)]))


def capture(actual: np.ndarray, predicted: np.ndarray, share: float) -> float:
    """Share of all actual spend that belongs to the top `share` of customers by prediction."""
    k = max(1, int(round(share * len(actual))))
    top = np.argsort(-predicted, kind="stable")[:k]
    return float(actual[top].sum() / actual.sum())


def growth_ci(previous: np.ndarray, current: np.ndarray, n_boot: int, seed: int, block: int = 4) -> list[float]:
    """Interval for total growth from paired weeks (this year's week vs the same week last year).

    Blocks of consecutive weeks are resampled together because neighbouring weeks move together.
    """
    n = len(previous)
    if n != len(current) or n < block:
        raise ValueError("need two equally long series of at least one block")
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(n_boot, int(np.ceil(n / block))))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n_boot, -1)[:, :n]
    return ci(current[idx].sum(axis=1) / previous[idx].sum(axis=1) - 1)


def score_models(pred: pd.DataFrame, models: list[str], share: float, n_boot: int, seed: int) -> dict[str, Any]:
    """Average the per-snapshot scores of each model, with intervals from resampling customers.

    A customer appears in several snapshots, so all of a customer's rows are resampled together. Each
    model sees the same resamples, which makes the differences from the first model paired.
    """
    customers, codes = np.unique(pred["customer_id"].to_numpy(), return_inverse=True)
    snaps = [np.flatnonzero((pred["snapshot_date"] == s).to_numpy()) for s in sorted(pred["snapshot_date"].unique())]
    y = pred["net_next"].to_numpy(float)
    p = {m: pred[m].to_numpy(float) for m in models}

    def stats(weights: np.ndarray | None) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {m: [] for m in models}
        for rows in snaps:
            idx = rows if weights is None else np.repeat(rows, weights[codes[rows]])
            for m in models:
                out[m].append(capture(y[idx], p[m][idx], share))
        return out

    point = stats(None)
    rng = np.random.default_rng(seed)
    boot = {m: np.empty(n_boot) for m in models}
    for i in range(n_boot):
        draw = np.bincount(rng.integers(0, len(customers), len(customers)), minlength=len(customers))
        for m, vals in stats(draw).items():
            boot[m][i] = np.mean(vals)
    result = {}
    for m in models:
        err = np.abs(y - p[m])
        rank = [pd.Series(y[r]).corr(pd.Series(p[m][r]), method="spearman") for r in snaps]
        result[m] = {
            "capture": float(np.mean(point[m])),
            "capture_ci": ci(boot[m]),
            "capture_by_snapshot": point[m],
            "vs_baseline": float(np.mean(point[m]) - np.mean(point[models[0]])),
            "vs_baseline_ci": ci(boot[m] - boot[models[0]]),
            "mae": float(err.mean()),
            "bias": float(p[m].sum() / y.sum() - 1),
            "spearman": float(np.mean(rank)),
            "bias_by_snapshot": [float(p[m][r].sum() / y[r].sum() - 1) for r in snaps],
        }
    result["perfect"] = {"capture": float(np.mean([capture(y[r], y[r], share) for r in snaps]))}
    return result


def by_segment(pred: pd.DataFrame, model: str) -> list[dict[str, Any]]:
    """Mean predicted and actual spend, and the error, per RFM segment."""
    rows = []
    for segment, g in pred.groupby("segment"):
        rows.append(
            {
                "segment": segment,
                "rows": len(g),
                "actual": float(g["net_next"].mean()),
                "predicted": float(g[model].mean()),
                "mae": float((g["net_next"] - g[model]).abs().mean()),
                "bias": float(g[model].sum() / g["net_next"].sum() - 1),
            }
        )
    return sorted(rows, key=lambda r: -r["actual"])


def median_ms(fn: Callable[[], Any], repeats: int) -> float:
    """Median wall time of `fn` in milliseconds, after one warm-up call."""
    import time

    fn()
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        times.append(1000 * (time.perf_counter() - start))
    return float(np.median(times))
