"""The value models, the scores and the raw-file checks."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from retailkpi import analysis, evaluate, value
from retailkpi.validate import DataValidationError, validate_raw

TRUE = (0.8, 6.0, 0.8, 2.5)


def simulate(n: int, weeks: float, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Draw customers from the BG/NBD story: buy at a personal rate, maybe quit after each repeat order."""
    rng = np.random.default_rng(seed)
    r, alpha, a, b = TRUE
    rate, quit_p = rng.gamma(r, 1 / alpha, n), rng.beta(a, b, n)
    x, t_x = np.zeros(n), np.zeros(n)
    for i in range(n):
        t = rng.exponential(1 / rate[i])
        while t <= weeks:
            x[i], t_x[i] = x[i] + 1, t
            if rng.random() < quit_p[i]:
                break
            t += rng.exponential(1 / rate[i])
    return x, t_x, np.full(n, weeks)


def test_bgnbd_recovers_expected_orders():
    data = simulate(4000, 40)
    truth, fitted = value.BGNBD(*TRUE), value.BGNBD.fit(*data)
    assert fitted.expected_orders(13, *data).mean() == pytest.approx(truth.expected_orders(13, *data).mean(), rel=0.1)


def test_bgnbd_prefers_recent_buyers():
    recent, stale = value.BGNBD(*TRUE).expected_orders(
        13, np.array([5.0, 5.0]), np.array([38.0, 8.0]), np.array([40.0, 40.0])
    )
    assert recent > stale > 0


def test_gamma_gamma_pulls_thin_histories_to_the_mean():
    one, many = value.GammaGamma(p=6.0, q=4.0, v=150.0).expected_value(
        np.array([1.0, 50.0]), np.array([1000.0, 1000.0])
    )
    population_mean = 6.0 * 150.0 / 3.0
    assert population_mean < one < many < 1000


def test_tweedie_deviance_is_zero_only_for_a_perfect_fit():
    y = np.array([1.0, 5.0, 20.0])
    assert value.tweedie_deviance(y, y) == pytest.approx(0, abs=1e-9)
    assert value.tweedie_deviance(y, y * 2) > 0


def test_capture():
    actual = np.array([90.0, 10.0, 0.0, 0.0])
    assert evaluate.capture(actual, np.array([4, 3, 2, 1]), 0.25) == pytest.approx(0.9)
    assert evaluate.capture(actual, np.array([1, 2, 3, 4]), 0.5) == 0


def test_growth_interval_is_exact_when_every_week_grows_the_same():
    base = np.linspace(100, 200, 52)
    assert evaluate.growth_ci(base, base * 1.1, 200, 1) == pytest.approx([0.1, 0.1])
    with pytest.raises(ValueError, match="equally long"):
        evaluate.growth_ci(base, base[:-1], 10, 1)


def test_scores_compare_models_on_the_same_resamples():
    rng = np.random.default_rng(3)
    y, noise = rng.gamma(0.3, 100, 300), rng.random(300)
    pred = pd.DataFrame(
        {
            "snapshot_date": pd.Timestamp("2011-03-01"),
            "customer_id": range(300),
            "net_next": y,
            "base": noise,
            "copy": noise,
            "good": y,
        }
    )
    s = evaluate.score_models(pred, ["base", "copy", "good"], 0.1, 50, 1)
    assert s["copy"]["vs_baseline_ci"] == [0, 0]
    assert s["good"]["capture"] == pytest.approx(s["perfect"]["capture"])
    assert s["good"]["vs_baseline_ci"][0] > 0


def test_predictions_never_train_on_unfinished_outcomes(con, cfg):
    """Corrupting every outcome that was not yet known at the snapshot must not change a prediction."""
    rows, rfm = analysis.load_snapshots(con)
    params = {**cfg["value"]["gbm"], "max_depth": 2, "tweedie_variance_power": 1.5}
    before = value.predict_snapshot(rows, rfm, "2011-06-01", params, 3, 1)
    broken = rfm.copy()
    broken.loc[broken["snapshot_date"] > "2011-03-01", "net_next"] = 1e6
    after = value.predict_snapshot(rows, broken, "2011-06-01", params, 3, 1)
    pd.testing.assert_frame_equal(before[list(value.LABELS)], after[list(value.LABELS)])


def test_validate_profiles_a_good_file(raw):
    assert validate_raw(raw, min_rows=100)["rows"] == len(raw)


@pytest.mark.parametrize(
    "damage, message",
    [
        (lambda d: d.drop(columns="Price"), "missing columns"),
        (lambda d: d.assign(Price=d["Price"].astype(str)), "Price is not numeric"),
        (lambda d: d.assign(InvoiceDate=d["InvoiceDate"] + pd.Timedelta(days=900)), "dates run"),
        (lambda d: d.assign(Invoice="abc"), "unknown format"),
        (lambda d: d.assign(StockCode=None), "StockCode has"),
        (lambda d: pd.concat([d, d]), "are duplicates"),
        (lambda d: d.head(10), "only 10 rows"),
    ],
)
def test_validate_fails_loudly(raw, damage, message):
    with pytest.raises(DataValidationError, match=message):
        validate_raw(damage(raw), min_rows=100)
