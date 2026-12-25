"""Predict what each customer will spend over the next few months, after returns.

Two baselines and three estimators, all scored on the same customers:

    run_rate       last 12 months of net spend, scaled to the horizon
    same_season    spend in the same months one year earlier
    segment_mean   what the customer's RFM segment went on to spend in earlier snapshots
    bgnbd          BG/NBD order counts times Gamma-Gamma order values (fitted here with scipy)
    gbm            gradient boosting with a Tweedie loss, which suits many zeros and a long tail
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln, hyp2f1
from sklearn.model_selection import KFold
from xgboost import XGBRegressor

LABELS = {
    "run_rate": "Run rate (baseline)",
    "same_season": "Same months last year",
    "segment_mean": "RFM segment average",
    "bgnbd": "BG/NBD + Gamma-Gamma",
    "gbm": "Gradient boosting",
}
FEATURES = [
    "tenure_days",
    "recency_days",
    "order_days",
    "orders_12m",
    "orders_recent",
    "widest_order",
    "net_all",
    "net_12m",
    "sales_recent",
    "sales_same_season",
    "returns_12m",
    "avg_order",
]
WEEK = 7.0


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add the average order value over the lookback window."""
    return df.assign(avg_order=df["sales_12m"] / df["orders_12m"].clip(lower=1))


def _minimise(nll: Any, start: list[float]) -> np.ndarray:
    """Minimise over log-parameters, so every parameter stays positive."""
    res = minimize(lambda t: nll(np.exp(t)), np.log(start), method="L-BFGS-B", bounds=[(-8, 12)] * len(start))
    if not np.isfinite(res.fun):
        raise RuntimeError("likelihood did not converge")
    return np.exp(res.x)


@dataclass
class BGNBD:
    """BG/NBD purchase model (Fader, Hardie and Lee, 2005).

    x = repeat order days, t_x = weeks from first to last order, T = weeks from first order to now.
    """

    r: float
    alpha: float
    a: float
    b: float

    @staticmethod
    def log_likelihood(params: np.ndarray, x: np.ndarray, t_x: np.ndarray, big_t: np.ndarray) -> np.ndarray:
        r, alpha, a, b = params
        base = (
            gammaln(r + x)
            - gammaln(r)
            + r * np.log(alpha)
            + gammaln(a + b)
            + gammaln(b + x)
            - gammaln(b)
            - gammaln(a + b + x)
        )
        alive = -(r + x) * np.log(alpha + big_t)
        with np.errstate(divide="ignore", invalid="ignore"):
            gone = np.where(
                x > 0, np.log(a) - np.log(np.maximum(b + x - 1, 1e-12)) - (r + x) * np.log(alpha + t_x), -np.inf
            )
        return base + np.logaddexp(alive, gone)

    @classmethod
    def fit(cls, x: np.ndarray, t_x: np.ndarray, big_t: np.ndarray) -> BGNBD:
        """Maximum likelihood fit."""
        return cls(*_minimise(lambda p: -cls.log_likelihood(p, x, t_x, big_t).mean(), [1.0, 10.0, 0.5, 2.0]))

    def expected_orders(self, t: float, x: np.ndarray, t_x: np.ndarray, big_t: np.ndarray) -> np.ndarray:
        """Expected order days in the next `t` weeks, given each customer's history."""
        r, alpha, a, b = self.r, self.alpha, self.a, self.b
        z = t / (alpha + big_t + t)
        shrink = ((alpha + big_t) / (alpha + big_t + t)) ** (r + x) * hyp2f1(r + x, b + x, a + b + x - 1, z)
        top = (a + b + x - 1) / (a - 1) * (1 - shrink)
        gone = np.where(x > 0, a / np.maximum(b + x - 1, 1e-12) * ((alpha + big_t) / (alpha + t_x)) ** (r + x), 0.0)
        return top / (1 + gone)


@dataclass
class GammaGamma:
    """Gamma-Gamma model of the average value per order; pulls thin histories toward the overall mean."""

    p: float
    q: float
    v: float

    @classmethod
    def fit(cls, n: np.ndarray, mean_value: np.ndarray) -> GammaGamma:
        """Maximum likelihood fit on customers with positive average value."""

        def nll(params: np.ndarray) -> float:
            p, q, v = params
            return -(
                gammaln(p * n + q)
                - gammaln(p * n)
                - gammaln(q)
                + q * np.log(v)
                + (p * n - 1) * np.log(mean_value)
                + p * n * np.log(n)
                - (p * n + q) * np.log(v + n * mean_value)
            ).mean()

        return cls(*_minimise(nll, [2.0, 3.0, float(np.median(mean_value))]))

    def expected_value(self, n: np.ndarray, mean_value: np.ndarray) -> np.ndarray:
        """Expected value of a future order."""
        return self.p * (self.v + n * mean_value) / (self.p * n + self.q - 1)


def bgnbd_predict(history: pd.DataFrame, target: pd.DataFrame, horizon_weeks: float) -> np.ndarray:
    """Fit on every customer known at the snapshot and predict net spend for the `target` customers."""

    def inputs(d: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        big_t = d["tenure_days"].to_numpy(float) / WEEK
        return d["order_days"].to_numpy(float) - 1, big_t - d["recency_days"].to_numpy(float) / WEEK, big_t

    orders = BGNBD.fit(*inputs(history))
    n_all, value_all = history["order_days"].to_numpy(float), history["net_all"].to_numpy(float)
    paid = value_all > 0
    spend = GammaGamma.fit(n_all[paid], value_all[paid] / n_all[paid])
    n = target["order_days"].to_numpy(float)
    value = np.maximum(target["net_all"].to_numpy(float), 0) / n
    return orders.expected_orders(horizon_weeks, *inputs(target)) * spend.expected_value(n, value)


def tweedie_deviance(y: np.ndarray, mu: np.ndarray, power: float = 1.5) -> float:
    """Mean Tweedie deviance, a loss for amounts with many zeros. Lower is better."""
    mu = np.maximum(mu, 1e-6)
    return float(
        2
        * np.mean(
            y ** (2 - power) / ((1 - power) * (2 - power))
            - y * mu ** (1 - power) / (1 - power)
            + mu ** (2 - power) / (2 - power)
        )
    )


def _gbm(params: dict[str, Any], seed: int) -> XGBRegressor:
    return XGBRegressor(objective="reg:tweedie", random_state=seed, **params)


def tune_gbm(train: pd.DataFrame, cfg: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Small grid search with 5 folds of customers inside one training snapshot."""
    x, y = train[FEATURES], train["net_next"].clip(lower=0).to_numpy(float)
    grid = []
    for depth, power in product(cfg["tuning"]["max_depth"], cfg["tuning"]["tweedie_variance_power"]):
        params = {**cfg["gbm"], "max_depth": depth, "tweedie_variance_power": power}
        out = np.zeros(len(train))
        for tr, te in KFold(5, shuffle=True, random_state=seed).split(x):
            out[te] = _gbm(params, seed).fit(x.iloc[tr], y[tr]).predict(x.iloc[te])
        grid.append({"max_depth": depth, "tweedie_variance_power": power, "deviance": tweedie_deviance(y, out)})
    best = min(grid, key=lambda g: g["deviance"])
    return {**cfg["gbm"], **{k: best[k] for k in ("max_depth", "tweedie_variance_power")}}, grid


def predict_snapshot(
    all_rows: pd.DataFrame, rfm: pd.DataFrame, snapshot: str, params: dict[str, Any], horizon_months: int, seed: int
) -> pd.DataFrame:
    """Predict one snapshot with all five methods, training only on earlier snapshots with known outcomes.

    `all_rows` holds every customer known at each snapshot (for the BG/NBD fit); `rfm` holds the ones who
    ordered in the lookback window, which is the population being scored.
    """
    now = pd.Timestamp(snapshot)
    done = rfm["snapshot_date"] + pd.DateOffset(months=horizon_months) <= now
    train, target = add_features(rfm[done]), add_features(rfm[rfm["snapshot_date"] == now])
    if train.empty or target.empty:
        raise ValueError(f"no training or target rows for snapshot {snapshot}")
    y = train["net_next"].clip(lower=0)
    weeks = ((now + pd.DateOffset(months=horizon_months)) - now).days / WEEK
    out = target[["snapshot_date", "customer_id", "segment", "net_12m", "net_next"]].copy()
    out["run_rate"] = target["net_12m"].clip(lower=0) * horizon_months / 12
    out["same_season"] = target["sales_same_season"]
    out["segment_mean"] = target["segment"].map(train.groupby("segment")["net_next"].mean())
    out["bgnbd"] = bgnbd_predict(all_rows[all_rows["snapshot_date"] == now], target, weeks)
    out["gbm"] = _gbm(params, seed).fit(train[FEATURES], y).predict(target[FEATURES])
    return out.reset_index(drop=True)
