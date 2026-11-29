"""Relations between features: each measure answers its own question on data with a known structure."""

import numpy as np
import pandas as pd
import pytest

from mlbooster.domain.errors import InvalidInput
from mlbooster.domain.services.relations import describe, ledoit_wolf, relations, stationary_form

MONTHS = pd.date_range("2008-01-31", periods=216, freq="ME")


@pytest.fixture
def rng():
    return np.random.default_rng(11)


def _frame(**columns):
    return pd.DataFrame(columns, index=MONTHS)


def _at(result, matrix, a, b):
    return getattr(result, matrix)[result.features.index(a), result.features.index(b)]


def test_distance_correlation_sees_what_pearson_misses(rng):
    x = rng.uniform(-1, 1, len(MONTHS))
    result = relations(_frame(x=x, squared=x**2, noise=rng.normal(size=len(MONTHS))), make_stationary=False)
    assert abs(_at(result, "pearson", "x", "squared")) < 0.2
    assert _at(result, "distance", "x", "squared") > 0.4
    assert _at(result, "distance", "x", "noise") < 0.15


def test_partial_correlation_removes_a_shared_driver(rng):
    driver = rng.normal(size=len(MONTHS))
    a, b = driver + 0.4 * rng.normal(size=len(MONTHS)), driver + 0.4 * rng.normal(size=len(MONTHS))
    result = relations(_frame(a=a, b=b, driver=driver), make_stationary=False)
    assert _at(result, "pearson", "a", "b") > 0.75
    assert abs(_at(result, "partial", "a", "b")) < 0.2
    assert result.partial_from_shrunk is False


def test_redundant_features_show_in_vif_components_and_order(rng):
    a, c = rng.normal(size=len(MONTHS)), rng.normal(size=len(MONTHS))
    result = relations(
        _frame(a=a, other=c, twin=a + 0.05 * rng.normal(size=len(MONTHS)), free=rng.normal(size=len(MONTHS))),
        make_stationary=False,
    )
    vif = dict(zip(result.features, result.vif, strict=True))
    assert vif["a"] > 10 and vif["twin"] > 10 and vif["free"] < 2
    assert abs(result.features.index("a") - result.features.index("twin")) == 1  # clustered together
    assert sum(result.explained) == pytest.approx(1) and result.components_for_target == 3
    assert result.loadings.shape == (4, 4)


def test_exact_linear_dependence_is_reported_not_numbered(rng):
    a, b = rng.normal(size=len(MONTHS)), rng.normal(size=len(MONTHS))
    result = relations(_frame(a=a, b=b, total=a + b), make_stationary=False)
    assert result.vif == (None, None, None)
    assert result.condition_number is None and result.partial_from_shrunk
    assert np.isfinite(result.partial).all()


def test_covariance_keeps_units_and_shrinkage_stays_between(rng):
    a = rng.normal(scale=10, size=len(MONTHS))
    result = relations(_frame(a=a, b=a + rng.normal(scale=10, size=len(MONTHS))), make_stationary=False)
    assert _at(result, "covariance", "a", "a") == pytest.approx(np.var(a, ddof=1))
    assert 0 <= result.shrinkage <= 1
    assert abs(_at(result, "covariance_shrunk", "a", "b")) <= abs(_at(result, "covariance", "a", "b")) * 1.01
    z = rng.normal(size=(30, 12))
    assert 0 < ledoit_wolf(z - z.mean(axis=0))[1] <= 1


def test_lead_lag_finds_the_delay(rng):
    driver = rng.normal(size=len(MONTHS))
    follower = np.r_[rng.normal(size=3), driver[:-3]] + 0.1 * rng.normal(size=len(MONTHS))
    lags = relations(_frame(driver=driver, follower=follower), make_stationary=False).lags["follower"]["driver"]
    assert int(np.argmax(lags)) == 3 and lags[3] > 0.9


def test_trending_series_are_differenced_first(rng):
    walks = _frame(a=np.cumsum(rng.normal(0.5, 1, len(MONTHS))), b=np.cumsum(rng.normal(0.5, 1, len(MONTHS))))
    assert abs(_at(relations(walks, make_stationary=False), "pearson", "a", "b")) > 0.8  # spurious
    result = relations(walks)
    assert set(result.differenced) == {"a", "b"} and abs(_at(result, "pearson", "a", "b")) < 0.25
    assert stationary_form(_frame(n=rng.normal(size=len(MONTHS))))[1] == ()


def test_unusable_columns_are_named_and_short_data_is_refused(rng):
    short = np.full(len(MONTHS), np.nan)
    short[-6:] = 1.0
    noise = rng.normal(size=len(MONTHS))
    result = relations(_frame(a=noise, b=rng.normal(size=len(MONTHS)), flat=np.ones(len(MONTHS)), new=short), False)
    assert result.dropped == {"flat": "constant", "new": "short"} and result.rows == len(MONTHS)
    with pytest.raises(InvalidInput):
        relations(_frame(a=noise, flat=np.ones(len(MONTHS))), False)


def test_recent_window_shows_a_relation_that_flipped(rng):
    a = rng.normal(size=len(MONTHS))
    b = np.r_[a[:-36], -a[-36:]] + 0.1 * rng.normal(size=len(MONTHS))
    result = relations(_frame(a=a, b=b), make_stationary=False)
    assert _at(result, "pearson", "a", "b") > 0.4 and _at(result, "recent", "a", "b") < -0.9


def test_describe_counts_gaps_inside_the_observed_span():
    values = np.arange(len(MONTHS), dtype=float)
    values[:12] = values[20] = np.nan
    stats = describe(_frame(a=values, empty=np.full(len(MONTHS), np.nan)))
    assert stats["empty"] == {"n": 0}
    assert stats["a"]["n"] == len(MONTHS) - 13 and stats["a"]["missing_ratio"] == pytest.approx(1 / (len(MONTHS) - 12))
    assert stats["a"]["latest"] == len(MONTHS) - 1 and stats["a"]["first"] == "2009-01-31"
