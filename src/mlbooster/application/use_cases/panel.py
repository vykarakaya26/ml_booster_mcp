"""Sector gold panel: macro features → monthly, point-in-time aligned table."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd

from mlbooster.application.dto import FetchRequest, PanelResult
from mlbooster.application.errors import CredentialsMissing, ProviderError
from mlbooster.application.ports import CatalogRepository, ObservationStore, PanelStore, ProviderFactory
from mlbooster.application.use_cases.series import FetchSeries
from mlbooster.domain.errors import InvalidInput
from mlbooster.domain.model import Access, Aggregation, Catalog, Frequency, Sector, SeriesKind, Transform
from mlbooster.domain.services.deflation import deflate, index_from_pct_changes
from mlbooster.domain.services.features import apply_transform
from mlbooster.domain.services.frequency import to_frequency, to_monthly
from mlbooster.domain.validation import MAX_SERIES_PER_REQUEST, DateRange, slug

DEFAULT_START = date(2010, 1, 1)
CPI = ("evds3", "TP.TUKFIY2025.GENEL")  # deflator: monthly % change of CPI (TÜFE) (formula 1)
# Raw series beside the features: none, the series the features are built from, or every catalog series of the
# sector's sources.
RAW_MODES = ("none", "features", "all")
RAW_PREFIX = "ham_"


def raw_column(code: str) -> str:
    return RAW_PREFIX + code.lower().replace(".", "_").replace("-", "_")


class BuildPanel:
    def __init__(
        self,
        catalog: CatalogRepository,
        providers: ProviderFactory,
        store: ObservationStore,
        panels: PanelStore,
    ):
        self._catalog = catalog
        self._providers = providers
        self._store = store
        self._panels = panels
        self._fetch = FetchSeries(catalog, providers, store)

    def __call__(
        self,
        sector_id: str,
        start: date = DEFAULT_START,
        end: date | None = None,
        refresh: bool = False,
        save: bool = True,
        freq: str = "M",
        raw: str = "none",
    ) -> PanelResult:
        if raw not in RAW_MODES:
            raise InvalidInput(f"Ham seri seçeneği şunlardan biri olmalıdır: {', '.join(RAW_MODES)} (verilen: {raw})")
        if freq not in {"M", "W", "B"}:
            raise InvalidInput(f"Panel frekansı M (aylık), W (haftalık) ya da B (iş günü) olmalıdır: {freq}")
        period = DateRange(start, end or date.today())
        catalog = self._catalog.load()
        sector = catalog.sector(slug(sector_id, "sector"))
        available = self._providers.available()
        result = PanelResult(sector.id)
        columns: dict[str, pd.Series] = {}
        cpi: list[pd.Series] | None = None
        # A weekly or business-day calendar reads the year-on-year base from a second series, aligned a year later.
        years = (0,) if freq == "M" else (0, 1)
        wanted = [(f.source, f.series) for f in sector.macro_features if f.series] + _raw_series(catalog, sector, raw)
        fresh = self._prefetch(catalog, wanted, period, refresh, available)

        for feature in sector.macro_features:
            if not feature.is_resolved:
                result.skipped[feature.name] = f"seri kodu bekleniyor: {feature.discover_hint}"
                continue
            if catalog.source(feature.source).provider not in available:
                result.skipped[feature.name] = f"{feature.source} için henüz provider yok"
                continue
            try:
                needed = years if feature.transform is Transform.YOY_PCT else (0,)
                refetch = refresh and (feature.source, feature.series) not in fresh
                aligned = self._aligned(catalog, feature.source, feature.series, feature.agg, period, refetch, freq, needed)
                if feature.real:
                    cpi = cpi if cpi is not None else self._cpi_index(catalog, period, refresh, freq, years)
                    aligned = [deflate(s, index) for s, index in zip(aligned, cpi, strict=False)]
            except (ProviderError, InvalidInput) as exc:
                result.skipped[feature.name] = f"{type(exc).__name__}: {exc}"
                continue
            columns[feature.name] = apply_transform(aligned[0], feature.transform, freq, *aligned[1:])

        if raw != "none":
            self._add_raw(catalog, sector, raw, period, refresh, fresh, freq, available, columns, result)

        panel = pd.DataFrame(columns)
        if not panel.empty:
            panel = panel.loc[pd.Timestamp(period.start) : pd.Timestamp(period.end)]
            panel.index.name = "date"
        result.panel = panel
        if save and not panel.empty:
            name = sector.id if freq == "M" else f"{sector.id}_{freq.lower()}"
            result.location = self._panels.save(name if raw == "none" else f"{name}_ham", panel)
        return result

    def _prefetch(
        self, catalog: Catalog, wanted: list[tuple[str, str]], period: DateRange, refresh: bool, available: set[str]
    ) -> set[tuple[str, str]]:
        """A source read from files publishes its series in the same files: the series that have to be fetched are
        asked for in one request, so that each file is downloaded once. Returns what was fetched; a failed request is
        left to the per-series reads, which report it."""
        missing: dict[str, list[str]] = {}
        for source_id, code in dict.fromkeys(wanted):
            source = catalog.source(source_id)
            if source.access is not Access.FILE_DOWNLOAD or not source.storage.observations or source.provider not in available:
                continue
            if refresh or self._cached(catalog, source_id, code, period, "level") is None:
                missing.setdefault(source_id, []).append(code)
        fetched: set[tuple[str, str]] = set()
        for source_id, codes in missing.items():
            for at in range(0, len(codes), MAX_SERIES_PER_REQUEST):
                batch = codes[at : at + MAX_SERIES_PER_REQUEST]
                if len(batch) < 2:
                    continue
                request = FetchRequest.create(source_id, batch, _with_history(period.start), period.end)
                try:
                    self._fetch(request, refresh=refresh)
                except (ProviderError, InvalidInput):
                    continue
                fetched.update((source_id, code) for code in batch)
        return fetched

    def _add_raw(
        self, catalog: Catalog, sector: Sector, raw: str, period: DateRange, refresh: bool,
        fresh: set[tuple[str, str]], freq: str, available: set[str], columns: dict[str, pd.Series], result: PanelResult,
    ) -> None:  # fmt: skip
        """Adds untransformed series, point-in-time like the features: no deflation, and a higher-frequency series is
        averaged into the period, so that an incomplete week or month does not look like a fall. A source that cannot
        be read is reported once under its id."""
        blocked: set[str] = set()
        for source_id, code in dict.fromkeys(_raw_series(catalog, sector, raw)):
            source = catalog.source(source_id)
            if source_id in blocked:
                continue
            if source.provider not in available:
                result.skipped[source_id] = f"{source_id} için henüz provider yok"
                blocked.add(source_id)
                continue
            if not source.storage.observations:  # the panel is written to disk and exported
                result.skipped[source_id] = "kaynağın kullanım koşulları ham veriyi saklamaya izin vermiyor"
                blocked.add(source_id)
                continue
            column = raw_column(code)
            try:
                refetch = refresh and (source_id, code) not in fresh
                series = self._aligned(catalog, source_id, code, Aggregation.AVG, period, refetch, freq, (0,))[0]
            except CredentialsMissing as exc:
                result.skipped[source_id] = f"{type(exc).__name__}: {exc}"
                blocked.add(source_id)
                continue
            except (ProviderError, InvalidInput) as exc:
                result.skipped[column] = f"{type(exc).__name__}: {exc}"
                continue
            columns[column] = series
            result.raw[column] = (source_id, code)

    def sector(self, sector_id: str):
        """Sector definition (used by the analysis use cases for feature metadata)."""
        return self._catalog.load().sector(slug(sector_id, "sector"))

    def _observations(
        self, catalog: Catalog, source_id: str, code: str, period: DateRange, metric: str, formula: int, refresh: bool
    ) -> pd.DataFrame:
        """Reads from the store first; refetches from the provider if the store does not cover the requested start.
        Reduces to a single frequency (e.g. previously fetched quarterly copies do not mix with monthly data)."""
        seed = catalog.source(source_id).seed(code)
        df = None if refresh else self._cached(catalog, source_id, code, period, metric)
        if df is None:  # fetch with a buffer; for the cache the requested start is sufficient
            request = FetchRequest.create(source_id, [code], _with_history(period.start), period.end, formula=formula)
            df = single_series(self._fetch(request, refresh=refresh), metric, seed.freq.value if seed else None)
        if df.empty:
            raise ProviderError(f"{code}: veri yok")
        return df

    def _cached(self, catalog: Catalog, source_id: str, code: str, period: DateRange, metric: str) -> pd.DataFrame | None:
        """The stored series if it covers the requested start and is fresh enough, otherwise None."""
        seed = catalog.source(source_id).seed(code)
        df = single_series(self._store.read(source_id, [code]), metric, seed.freq.value if seed else None)
        if df.empty or _is_stale(df):
            return None
        asked = self._store.requested_start(source_id, code, metric)
        return df if _covers_start(df, period.start) or _asked_from(asked, period.start) else None

    def _aligned(
        self, catalog: Catalog, source_id: str, code: str, agg: Aggregation | None, period: DateRange, refresh: bool,
        freq: str, years: tuple[int, ...],
    ) -> list[pd.Series]:  # fmt: skip
        """One series on the panel calendar, once for each entry of `years` (years back)."""
        df = self._observations(catalog, source_id, code, period, "level", 0, refresh)
        seed = catalog.source(source_id).seed(code)
        s = pd.Series(df["value"].astype(float).to_numpy(), index=pd.to_datetime(df["date"]))
        return [
            to_frequency(
                s,
                Frequency(df["freq"].iloc[0]),
                freq,
                agg,
                seed.kind if seed else SeriesKind.LEVEL,
                int(df["publication_lag_days"].iloc[0] or 0),
                back,
            )
            for back in years
        ]

    def _cpi_index(self, catalog: Catalog, period: DateRange, refresh: bool, freq: str, years: tuple[int, ...]) -> list[pd.Series]:
        source_id, code = CPI
        df = self._observations(catalog, source_id, code, period, "pct_change", 1, refresh)
        pct = pd.Series(df["value"].astype(float).to_numpy(), index=pd.to_datetime(df["date"]))
        lag = int(df["publication_lag_days"].iloc[0] or 0)
        index = index_from_pct_changes(to_monthly(pct, Frequency.MONTHLY, publication_lag_days=lag))
        if freq == "M":
            return [index]
        return [to_frequency(index, Frequency.MONTHLY, freq, years_back=back) for back in years]  # already lagged


def _raw_series(catalog: Catalog, sector: Sector, raw: str) -> list[tuple[str, str]]:
    """(source id, series code) of the raw columns asked for."""
    if raw == "features":
        return [(f.source, f.series) for f in sector.macro_features if f.series]
    if raw == "all":
        return [(i, seed.code) for i in sector.referenced_sources() for seed in catalog.source(i).series]
    return []


def single_series(df: pd.DataFrame, metric: str, freq: str | None) -> pd.DataFrame:
    """One metric at one frequency, aggregate rows only (series with entity rows, e.g. BDDK bank groups, keep their
    total under an empty entity_id)."""
    if df.empty:
        return df
    df = df[(df["metric"] == metric) & (df["entity_id"].fillna("") == "")]
    if df.empty:
        return df
    return df[df["freq"] == (freq or df["freq"].iloc[0])]


def _covers_start(df: pd.DataFrame, start: date) -> bool:
    """Is the first observation at most one period (+10%) after the requested start?"""
    freq = Frequency(df["freq"].iloc[0])
    tolerance = max(7, int(freq.min_period_days * 1.1))
    return pd.Timestamp(df["date"].min()) <= pd.Timestamp(start) + pd.Timedelta(days=tolerance)


def _asked_from(requested: date | None, start: date) -> bool:
    """If the provider was already asked from `start` or earlier, the series simply begins later than `start`
    even though the first cached observation is after it; fetching again would bring no new data."""
    return requested is not None and requested <= start


HISTORY_DAYS = 550  # buffer before the start for yoy_pct: a year + publication lag + one quarter


def _with_history(start: date) -> date:
    """Buffer history so that transforms (year-on-year change, difference) are populated in the first panel months too."""
    from datetime import timedelta

    return max(date(1950, 1, 1), start - timedelta(days=HISTORY_DAYS))


def _is_stale(df: pd.DataFrame, now: datetime | None = None) -> bool:
    """Has the most recent cached pull exceeded the freshness window for the series frequency? (self-refresh)"""
    now = now or datetime.now(UTC)
    last_pull = pd.Timestamp(df["vintage_ts"].max())
    if last_pull.tzinfo is None:
        last_pull = last_pull.tz_localize("UTC")
    ttl = Frequency(df["freq"].iloc[0]).cache_ttl_hours
    return (pd.Timestamp(now) - last_pull) > pd.Timedelta(hours=ttl)
