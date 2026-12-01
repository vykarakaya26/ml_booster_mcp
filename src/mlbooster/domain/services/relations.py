"""Relations between features, for data understanding: dependence, redundancy, shared structure and lead-lag.

Every matrix is computed on the same rows (the months where all included features exist), so the measures are
comparable. Descriptive statistics only: nothing here fits or compares a model. No I/O; numpy and pandas.

Trending series correlate whether or not they are related, so by default a persistent series is differenced first.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from mlbooster.domain.errors import InvalidInput
from mlbooster.domain.services.distribution import diagnose

MIN_ROWS = 24
MAX_LAG = 12
RECENT_ROWS = 36
PERSISTENT_AC1 = 0.9
ILL_CONDITIONED = 1e6
COMPONENTS_SHOWN = 4
VARIANCE_TARGET = 0.9


@dataclass(frozen=True)
class Relations:
    features: tuple[str, ...]  # similar features next to each other (cluster order); matrices follow this order
    rows: int
    first: date
    last: date
    differenced: tuple[str, ...]
    dropped: dict[str, str]  # feature → "short" | "constant"
    data: pd.DataFrame  # the series the measures were computed from (after differencing), in `features` order
    pearson: np.ndarray
    recent: np.ndarray  # Pearson on the last RECENT_ROWS rows, to show whether a relation still holds
    spearman: np.ndarray
    distance: np.ndarray
    partial: np.ndarray
    covariance: np.ndarray
    covariance_shrunk: np.ndarray
    shrinkage: float  # Ledoit-Wolf intensity in [0, 1], on the standardised data
    condition_number: float | None  # of the correlation matrix; None if it is singular
    partial_from_shrunk: bool
    vif: tuple[float | None, ...]  # None: an exact linear combination of the others, or too few rows
    explained: tuple[float, ...]  # share of total variance per principal component
    components_for_target: int  # components needed for VARIANCE_TARGET
    loadings: np.ndarray  # features × first components: correlation of each feature with the component
    lags: dict[str, dict[str, list[float | None]]]  # target → driver → corr(driver[t-k], target[t]), k = 0..MAX_LAG


def stationary_form(panel: pd.DataFrame) -> tuple[pd.DataFrame, tuple[str, ...]]:
    """Differences the series that look non-stationary (unit root, or very persistent)."""
    out, changed = panel.copy(), []
    for name in panel.columns:
        valid = panel[name].dropna()
        if len(valid) < MIN_ROWS:
            continue
        ac1 = valid.autocorr(1)
        if diagnose(panel[name], name).stationarity == "unit_root" or (np.isfinite(ac1) and ac1 > PERSISTENT_AC1):
            out[name] = panel[name].diff()
            changed.append(name)
    return out, tuple(changed)


def ledoit_wolf(z: np.ndarray) -> tuple[np.ndarray, float]:
    """Covariance of centred data shrunk toward a scaled identity (Ledoit and Wolf, 2004): (matrix, intensity)."""
    n, p = z.shape
    sample = z.T @ z / n
    mu = np.trace(sample) / p
    target = mu * np.eye(p)
    d2 = np.sum((sample - target) ** 2) / p
    b2 = (np.sum(np.sum(z**2, axis=1) ** 2) - n * np.sum(sample**2)) / (n**2 * p)
    delta = 0.0 if d2 <= 0 else float(min(max(b2 / d2, 0.0), 1.0))
    return delta * target + (1 - delta) * sample, delta


def _u_centred(x: np.ndarray) -> np.ndarray:
    n = len(x)
    d = np.abs(x[:, None] - x[None, :])
    row = d.sum(axis=1) / (n - 2)
    out = d - row[:, None] - row[None, :] + d.sum() / ((n - 1) * (n - 2))
    np.fill_diagonal(out, 0.0)
    return out


def distance_correlation(data: np.ndarray) -> np.ndarray:
    """Bias-corrected distance correlation (Székely and Rizzo, 2013): 0 for independence, also sees non-linear
    dependence. Negative estimates of the squared value are reported as 0."""
    centred = [_u_centred(data[:, i]) for i in range(data.shape[1])]
    norms = [np.sum(c * c) for c in centred]
    out = np.eye(len(centred))
    for i in range(len(centred)):
        for j in range(i + 1, len(centred)):
            scale = np.sqrt(norms[i] * norms[j])
            squared = np.sum(centred[i] * centred[j]) / scale if scale > 0 else 0.0
            out[i, j] = out[j, i] = np.sqrt(min(max(squared, 0.0), 1.0))
    return out


def partial_correlation(precision_of: np.ndarray) -> np.ndarray:
    """Correlation of two features with every other feature held fixed, from the inverse of a correlation matrix."""
    precision = np.linalg.pinv(precision_of)
    scale = np.sqrt(np.abs(np.diag(precision)))
    scale[scale == 0] = 1.0
    out = np.clip(-precision / np.outer(scale, scale), -1.0, 1.0)
    np.fill_diagonal(out, 1.0)
    return out


def variance_inflation(z: np.ndarray) -> tuple[float | None, ...]:
    """VIF = 1 / (1 − R²) of each standardised column regressed on the others."""
    n, p = z.shape
    if p < 2:
        return (1.0,) * p
    out: list[float | None] = []
    for i in range(p):
        if n <= p + 1:
            out.append(None)
            continue
        others = np.delete(z, i, axis=1)
        beta, *_ = np.linalg.lstsq(others, z[:, i], rcond=None)
        unexplained = np.sum((z[:, i] - others @ beta) ** 2) / np.sum(z[:, i] ** 2)
        out.append(None if unexplained < 1e-10 else float(max(1.0, 1.0 / unexplained)))
    return tuple(out)


def _correlation(values: np.ndarray) -> np.ndarray:
    """Pearson matrix; NaN for a column that does not vary in these rows."""
    centred = values - values.mean(axis=0)
    norm = np.sqrt(np.sum(centred**2, axis=0))
    norm[norm == 0] = np.nan
    return np.clip(centred.T @ centred / np.outer(norm, norm), -1.0, 1.0)


def describe(panel: pd.DataFrame) -> dict[str, dict]:
    """Descriptive statistics per column, over the months from its first to its last observation."""
    out = {}
    for name in panel.columns:
        s = panel[name].replace([np.inf, -np.inf], np.nan)
        valid = s.dropna()
        if valid.empty:
            out[name] = {"n": 0}
            continue
        span = s.loc[valid.index.min() : valid.index.max()]
        out[name] = {
            "n": int(len(valid)), "missing_ratio": float(span.isna().mean()),
            "first": valid.index.min().date().isoformat(), "last": valid.index.max().date().isoformat(),
            "mean": float(valid.mean()), "std": float(valid.std()) if len(valid) > 1 else 0.0,
            "min": float(valid.min()), "median": float(valid.median()), "max": float(valid.max()),
            "latest": float(valid.iloc[-1]),
        }  # fmt: skip
    return out


def cluster_order(correlation: np.ndarray) -> list[int]:
    """Leaf order of average-linkage clustering on 1 − |r|, so related features sit next to each other."""
    distance = 1 - np.abs(correlation)
    clusters = [[i] for i in range(len(correlation))]
    while len(clusters) > 1:
        pairs = ((distance[np.ix_(a, b)].mean(), i, j) for i, a in enumerate(clusters) for j, b in enumerate(clusters) if i < j)
        _, i, j = min(pairs)
        clusters[i] = clusters[i] + clusters.pop(j)
    return clusters[0] if clusters else []


def lagged_correlations(frame: pd.DataFrame, max_lag: int = MAX_LAG) -> dict[str, dict[str, list[float | None]]]:
    """corr(driver[t − k], target[t]) on a gap-free monthly frame; a lag with fewer than MIN_ROWS pairs is None."""
    values = {name: frame[name].to_numpy(dtype=float) for name in frame.columns}

    def at(driver: np.ndarray, target: np.ndarray, k: int) -> float | None:
        x, y = driver[: len(driver) - k], target[k:]
        keep = np.isfinite(x) & np.isfinite(y)
        if keep.sum() < MIN_ROWS or np.std(x[keep]) == 0 or np.std(y[keep]) == 0:
            return None
        return float(np.corrcoef(x[keep], y[keep])[0, 1])

    return {
        t: {d: [at(values[d], values[t], k) for k in range(max_lag + 1)] for d in values if d != t} for t in values
    }


def relations(panel: pd.DataFrame, make_stationary: bool = True) -> Relations:
    """`panel`: monthly features indexed by month end."""
    if not panel.empty:  # lags and differences need a gap-free monthly index
        panel = panel.reindex(pd.date_range(panel.index.min(), panel.index.max(), freq="ME"))
    frame, differenced = stationary_form(panel) if make_stationary else (panel, ())
    frame = frame.replace([np.inf, -np.inf], np.nan)
    dropped = {}
    for name in frame.columns:
        valid = frame[name].dropna()
        if len(valid) < MIN_ROWS:
            dropped[name] = "short"
        elif valid.std() == 0:
            dropped[name] = "constant"
    frame = frame.drop(columns=list(dropped))
    complete = frame.dropna()
    if frame.shape[1] >= 2:
        for name in [c for c in complete.columns if complete[c].std() == 0]:  # constant inside the common period
            dropped[name] = "constant"
        frame, complete = frame.drop(columns=list(dropped), errors="ignore"), complete.drop(columns=list(dropped), errors="ignore")
    if frame.shape[1] < 2:
        raise InvalidInput(f"Korelasyon analizi için en az {MIN_ROWS} dönemlik iki feature gerekir. Başlangıç tarihini geriye alın.")
    if len(complete) < MIN_ROWS:
        raise InvalidInput(
            f"Feature'ların ortak dönemi {len(complete)} ay; en az {MIN_ROWS} ay gerekir. Başlangıç tarihini geriye alın."
        )

    pearson = np.corrcoef(complete.to_numpy(dtype=float), rowvar=False)
    order = cluster_order(pearson)
    names = [complete.columns[i] for i in order]
    complete, pearson = complete[names], pearson[np.ix_(order, order)]
    values = complete.to_numpy(dtype=float)
    std = values.std(axis=0, ddof=1)
    z = (values - values.mean(axis=0)) / values.std(axis=0)
    shrunk, delta = ledoit_wolf(z)

    eigenvalues, eigenvectors = np.linalg.eigh(pearson)
    eigenvalues, eigenvectors = np.clip(eigenvalues[::-1], 0, None), eigenvectors[:, ::-1]
    smallest = eigenvalues[-1]
    condition = float(eigenvalues[0] / smallest) if smallest > 1e-12 else None
    use_shrunk = condition is None or condition > ILL_CONDITIONED or len(complete) <= len(names) + 5
    explained = eigenvalues / eigenvalues.sum()
    shown = min(COMPONENTS_SHOWN, len(names))
    loadings = eigenvectors[:, :shown] * np.sqrt(eigenvalues[:shown])
    loadings = loadings * np.where(loadings[np.abs(loadings).argmax(axis=0), range(shown)] < 0, -1.0, 1.0)
    shrunk_corr = shrunk / np.sqrt(np.outer(np.diag(shrunk), np.diag(shrunk)))

    return Relations(
        features=tuple(names),
        rows=len(complete),
        first=complete.index.min().date(),
        last=complete.index.max().date(),
        differenced=tuple(n for n in differenced if n in names),
        dropped=dropped,
        data=frame[names].loc[complete.index.min() : complete.index.max()],
        pearson=pearson,
        recent=_correlation(values[-RECENT_ROWS:]),
        spearman=np.corrcoef(complete.rank().to_numpy(), rowvar=False),
        distance=distance_correlation(values),
        partial=partial_correlation(shrunk_corr if use_shrunk else pearson),
        covariance=np.cov(values, rowvar=False),
        covariance_shrunk=shrunk_corr * np.outer(std, std),
        shrinkage=delta,
        condition_number=condition,
        partial_from_shrunk=use_shrunk,
        vif=variance_inflation(z),
        explained=tuple(float(v) for v in explained),
        components_for_target=int(np.searchsorted(np.cumsum(explained), VARIANCE_TARGET - 1e-9) + 1),
        loadings=loadings,
        lags=lagged_correlations(frame[names]),
    )
