"""The overview screen: what the local store holds for a sector and for every source, and what needs attention.
Nothing here calls a source; a value that is not stored is reported as missing, never filled.

Feature values are computed like the panel's (frequency conversion, deflation, transform) but labelled with the
observation period: the publication lag is not applied, so a card says which period it describes."""

from __future__ import annotations

from datetime import date

import pandas as pd

from mlbooster.application.ports import CatalogRepository, ObservationStore
from mlbooster.application.use_cases.panel import CPI, single_series
from mlbooster.application.use_cases.sources import SourceGuide
from mlbooster.domain.model import Catalog, Frequency, MacroFeature, Sector, SeriesKind
from mlbooster.domain.services.brand_report import brand_label
from mlbooster.domain.services.deflation import deflate, index_from_pct_changes
from mlbooster.domain.services.features import apply_transform
from mlbooster.domain.services.frequency import to_monthly
from mlbooster.domain.services.freshness import is_current
from mlbooster.domain.validation import slug

SPARK_POINTS = 24
TOP_PLAYERS = 5

CURRENT, STALE, NO_DATA, NOT_STORED, PENDING = "current", "stale", "no_data", "not_stored", "pending"


class Dashboard:
    def __init__(self, catalog: CatalogRepository, store: ObservationStore, guide: SourceGuide):
        self._catalog = catalog
        self._store = store
        self._guide = guide

    def __call__(self, sector_id: str, today: date | None = None) -> dict:
        catalog = self._catalog.load()
        sector = catalog.sector(slug(sector_id, "sector"))
        today = today or date.today()
        frames = {s.id: self._read(s.id) for s in catalog.sources.values() if s.storage.observations}
        sources = [self._source(entry, frames.get(entry["id"]), today) for entry in self._guide.overview()]
        cpi = _cpi_index(frames)
        features = [_feature(catalog, f, frames, cpi, today) for f in sector.macro_features]
        counts = {state: sum(f["state"] == state for f in features) for state in (CURRENT, STALE, NO_DATA, NOT_STORED, PENDING)}
        used = {f.source for f in sector.macro_features} | {m.source for m in sector.market_share_sources}
        stored = [f for f in frames.values() if not f.empty]
        return {
            "sector": {"id": sector.id, "name": sector.name},
            "as_of": today.isoformat(),
            "stored_series": sum(int(f["series_id"].nunique()) for f in stored),
            "last_fetch": max((pd.Timestamp(f["vintage_ts"].max()) for f in stored), default=None),
            "counts": counts | {"features": len(features)},
            "features": features,
            "missing_credentials": [
                {"source": s["id"], "name": s["name"], "variables": s["credentials_missing"]}
                for s in sources if s["id"] in used and s["credentials_missing"]
            ],
            "market_share": _market_share(catalog, sector, frames),
            "sources": sources,
        }  # fmt: skip

    def _read(self, source_id: str) -> pd.DataFrame:
        frame = self._store.read(source_id)
        if not frame.empty:
            frame = frame.assign(date=pd.to_datetime(frame["date"]))
        return frame

    @staticmethod
    def _source(entry: dict, frame: pd.DataFrame | None, today: date) -> dict:
        out = entry | {"state": NO_DATA, "last_observation": None, "last_fetch": None, "series_stored": 0, "series_stale": 0}
        if frame is None:
            return out | {"state": NOT_STORED}
        if frame.empty:
            return out
        newest = frame.sort_values("date").groupby("series_id").tail(1)
        stale = sum(
            not is_current(row.date.date(), row.freq, _lag(row.publication_lag_days), today) for row in newest.itertuples()
        )
        return out | {
            "state": STALE if stale else CURRENT,
            "last_observation": frame["date"].max().date().isoformat(),
            "last_fetch": pd.Timestamp(frame["vintage_ts"].max()),
            "series_stored": len(newest),
            "series_stale": int(stale),
        }


def _lag(value) -> int:
    return 0 if pd.isna(value) else int(value)


def _cpi_index(frames: dict[str, pd.DataFrame]) -> pd.Series | None:
    """The panel's deflator from the stored monthly CPI changes; None if they are not stored."""
    frame = frames.get(CPI[0])
    if frame is None or frame.empty:
        return None
    rows = single_series(frame[frame["series_id"] == CPI[1]], "pct_change", Frequency.MONTHLY.value)
    if rows.empty:
        return None
    pct = pd.Series(rows["value"].astype(float).to_numpy(), index=rows["date"])
    return index_from_pct_changes(to_monthly(pct, Frequency.MONTHLY))


def _feature(
    catalog: Catalog, feature: MacroFeature, frames: dict[str, pd.DataFrame], cpi: pd.Series | None, today: date
) -> dict:
    out = {"feature": feature.name, "source": feature.source, "series": feature.series, "state": NO_DATA, "reason": None,
           "value": None, "previous": None, "date": None, "freq": None, "history": []}  # fmt: skip
    if feature.series is None:
        return out | {"state": PENDING}
    if feature.source not in frames:
        return out | {"state": NOT_STORED}
    frame = frames[feature.source]
    if frame.empty:
        return out
    seed = catalog.sources[feature.source].seed(feature.series)
    rows = single_series(frame[frame["series_id"] == feature.series], "level", seed.freq.value if seed else None)
    rows = rows.dropna(subset=["value"]).sort_values("date") if not rows.empty else rows
    if rows.empty:
        return out
    if feature.real and cpi is None:
        return out | {"reason": "deflator"}
    freq = Frequency(rows["freq"].iloc[0])
    observed = pd.Series(rows["value"].astype(float).to_numpy(), index=rows["date"])
    monthly = to_monthly(observed, freq, feature.agg, seed.kind if seed else SeriesKind.LEVEL)
    if feature.real:
        monthly = deflate(monthly, cpi)
    values = apply_transform(monthly, feature.transform)
    if freq.is_low:  # one point per published period, not per forward-filled month
        values = values[values.index.isin(observed.index.to_period("M").to_timestamp(how="end").normalize())]
    values = values.dropna()
    if values.empty:
        return out | {"reason": "history"}
    last = rows.iloc[-1]
    current = is_current(last["date"].date(), freq.value, _lag(last["publication_lag_days"]), today)
    return out | {
        "state": CURRENT if current else STALE,
        "value": float(values.iloc[-1]),
        "previous": float(values.iloc[-2]) if len(values) > 1 else None,
        "date": values.index[-1].date().isoformat(),
        "freq": freq.value,
        "history": [{"date": d.date().isoformat(), "value": float(v)} for d, v in values.tail(SPARK_POINTS).items()],
    }


def _market_share(catalog: Catalog, sector: Sector, frames: dict[str, pd.DataFrame]) -> dict | None:
    """Largest players of the sector's first stored share series: the last twelve months of a flow, else the newest
    period of a stock, each next to the same measure a year earlier."""
    for share in sector.market_share_sources:
        frame = frames.get(share.source)
        if frame is None or frame.empty or not share.series:
            continue
        source = catalog.sources[share.source]
        for code in share.series:
            seed = source.seed(code)
            rows = frame[(frame["series_id"] == code) & (frame["metric"] == "level")]
            entities = rows[rows["entity_id"].fillna("") != ""]
            if seed is None or entities.empty:
                continue
            flow = seed.kind is SeriesKind.FLOW
            last = entities["date"].max()
            published = seed.unit == "percent"  # the source gives shares; they are shown as published
            now = _shares(rows, last, flow, published)
            if now is None:
                continue
            before = _shares(rows, last - pd.DateOffset(years=1), flow, published)
            names = entities.sort_values("date").groupby("entity_id")["entity_name"].last()
            top = now.sort_values(ascending=False).head(TOP_PLAYERS)
            show = brand_label if source.entity_noun == "marka" else str
            return {
                "source": source.id, "source_name": source.name, "series": code, "name": seed.name, "noun": source.entity_noun,
                "basis": "ttm" if flow else "last", "last": last.date().isoformat(),
                "rows": [
                    {"name": show(str(names.get(entity, entity)).strip()), "share": float(value),
                     "change_pp": float(value - before.get(entity, 0.0)) if before is not None else None}
                    for entity, value in top.items()
                ],
            }  # fmt: skip
    return None


def _shares(rows: pd.DataFrame, end: pd.Timestamp, flow: bool, published: bool = False) -> pd.Series | None:
    """Percentage shares at `end`; None if the window is not fully stored."""
    if published:
        flow = False
    if flow:
        window = rows[(rows["date"] > end - pd.DateOffset(months=12)) & (rows["date"] <= end)]
        needed = 4 if (window["freq"] == "Q").all() else 12
        if window["date"].nunique() < needed:
            return None
    else:
        window = rows[rows["date"] == rows.loc[rows["date"] <= end, "date"].max()]
        if window.empty or (end - window["date"].max()).days > 100:
            return None
    ids = window["entity_id"].fillna("")
    players = window[ids != ""].groupby("entity_id")["value"].sum()
    if published:
        return players if not players.empty else None
    total = window.loc[ids == "", "value"].sum() or players.sum()
    return players / total * 100 if total > 0 else None
