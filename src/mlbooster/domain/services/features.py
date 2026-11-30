"""Feature transforms (on monthly series with a contiguous index)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mlbooster.domain.model import Transform

_RULES = {"M": "ME", "W": "W-FRI", "B": "B"}


def contiguous_monthly(s: pd.Series, freq: str = "M") -> pd.Series:
    """Fills missing periods with NaN; required for shift-based transforms."""
    if s.empty:
        return s
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq=_RULES[freq]))


def apply_transform(s: pd.Series, transform: Transform, freq: str = "M", year_ago: pd.Series | None = None) -> pd.Series:
    """`freq` is the panel frequency. On the monthly calendar the year-on-year change looks 12 rows back. A weekly
    or business-day calendar needs `year_ago`, what each row showed one year earlier (`to_frequency(...,
    years_back=1)`): there a fixed number of rows does not make a year."""
    s = contiguous_monthly(s, freq)
    match transform:
        case Transform.LEVEL:
            return s
        case Transform.DIFF:
            return s.diff()
        case Transform.LOG_DIFF:
            return np.log(s.where(s > 0)).diff()
        case Transform.YOY_PCT:
            if freq == "M":
                base = s.shift(12)
            elif year_ago is None:
                raise ValueError(f"{freq} takviminde yıllık değişim için bir yıl önceki seri gerekir")
            else:
                base = year_ago.reindex(s.index)
            return (s / base - 1) * 100
