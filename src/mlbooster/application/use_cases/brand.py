"""Brand-first market share: find a name among the entity-level sources, report its position, build its features."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from mlbooster.application.dto import FetchRequest
from mlbooster.application.errors import ProviderError
from mlbooster.application.ports import (
    CatalogRepository,
    EntityDirectory,
    ObservationStore,
    PanelStore,
    ProviderFactory,
)
from mlbooster.application.use_cases.evidence import ListEvidence
from mlbooster.application.use_cases.market_share import AnalyzeMarketShare, SourceShareTable
from mlbooster.application.use_cases.panel import BuildPanel
from mlbooster.application.use_cases.search_interest import SOURCE_ID as TRENDS_SOURCE
from mlbooster.application.use_cases.search_interest import SearchInterest, run_search, search_not_run
from mlbooster.application.use_cases.series import FetchSeries
from mlbooster.domain.errors import DomainError, InvalidInput
from mlbooster.domain.model import Catalog, Frequency, SeedSeries, SeriesKind, ShareSource, Source
from mlbooster.domain.services import brand_groups
from mlbooster.domain.services import brand_report as report
from mlbooster.domain.services.brand_features import (
    BRAND_COLUMNS,
    brand_metrics,
    monthly_grid,
    panel_id,
    point_in_time,
)
from mlbooster.domain.services.brand_resolution import (
    AMBIGUOUS,
    NOT_FOUND,
    RESOLVED,
    BrandMatch,
    BrandResolution,
    EntityRecord,
    EntityScan,
    is_placeholder,
    pick,
    resolve,
    sector_hints,
    trends_code,
)
from mlbooster.domain.services.calendar_tr import HOLIDAY_YEARS, uncovered_years
from mlbooster.domain.services.evidence import HOW_TO_SEARCH
from mlbooster.domain.services.feature_engineering import FeatureConfig, FeatureSpec, generate
from mlbooster.domain.services.market_share import ShareConfig
from mlbooster.domain.services.search_share import ARAMA_PAYI_WITHHELD, PROXY_NOTE
from mlbooster.domain.validation import brand_choice, brand_query

INDEX_WINDOW_DAYS = 270  # covers the latest published period of every source, quarterly reports included
INDEX_TTL_DAYS = 35  # a player list older than this is read again; the old list stays if the source is down
DEFAULT_YEARS = 5
TRENDS_WINDOW_DAYS = 14
PERCENT_UNITS = {"percent"}  # series published as shares: the values are not amounts


class StoreEntityDirectory:
    """Player lists from the observation store. A source that has never been read is fetched for a short recent
    window, so the first search reads a few files per source and later searches read nothing."""

    def __init__(self, catalog: CatalogRepository, providers: ProviderFactory, fetch: FetchSeries, store: ObservationStore):
        self._catalog = catalog
        self._providers = providers
        self._fetch = fetch
        self._store = store

    def scan(self, refresh: bool = False) -> EntityScan:
        catalog = self._catalog.load()
        records: list[EntityRecord] = []
        skipped: dict[str, str] = {}
        for source_id, codes in self._index(catalog).items():
            source = catalog.source(source_id)
            frame, error = self._players(source, codes, refresh)
            records += _records(source.id, frame)
            if error and frame.empty:
                skipped[source.id] = error
        return EntityScan(tuple(records), skipped)

    def _index(self, catalog: Catalog) -> dict[str, list[str]]:
        ready = self._providers.available()
        out: dict[str, list[str]] = {}
        for sector in catalog.sectors.values():
            for share in sector.market_share_sources:
                if share.series and catalog.source(share.source).provider in ready:
                    known = out.setdefault(share.source, [])
                    known += [code for code in share.index_series if code not in known]
        return out

    def _players(self, source: Source, codes: list[str], refresh: bool) -> tuple[pd.DataFrame, str | None]:
        cached = pd.DataFrame() if refresh else self._levels(source.id, codes)
        if not refresh and _fresh(cached, codes):
            return cached, None
        today = date.today()
        try:
            fetched = self._fetch(FetchRequest.create(source.id, codes, today - timedelta(days=INDEX_WINDOW_DAYS), today), refresh=refresh)
        except (ProviderError, InvalidInput) as exc:
            return self._levels(source.id, codes), str(exc)
        return (self._levels(source.id, codes) if source.storage.observations else fetched), None

    def _levels(self, source_id: str, codes: list[str]) -> pd.DataFrame:
        df = self._store.read(source_id, codes)
        return df[df["metric"] == "level"] if not df.empty else df


def _fresh(cached: pd.DataFrame, codes: list[str]) -> bool:
    if cached.empty or set(codes) - set(cached["series_id"]):
        return False
    last_pull = pd.Timestamp(cached["vintage_ts"].max())
    last_pull = last_pull.tz_localize("UTC") if last_pull.tzinfo is None else last_pull
    return pd.Timestamp(datetime.now(UTC)) - last_pull <= pd.Timedelta(days=INDEX_TTL_DAYS)


def _records(source_id: str, frame: pd.DataFrame) -> list[EntityRecord]:
    if frame.empty:
        return []
    rows = frame[(frame["entity_id"].fillna("") != "") & frame["entity_name"].notna()].sort_values("date", ascending=False)
    out = []
    for entity_id, group in rows.groupby("entity_id", sort=True):
        names = tuple(dict.fromkeys(group["entity_name"]))
        if not is_placeholder(names[0]):
            out.append(EntityRecord(source_id, str(entity_id), names[0], names, tuple(sorted(set(group["series_id"]))), str(group["date"].iloc[0])))
    return out


def _sector_of(catalog: Catalog) -> dict[str, str]:
    """Source id → the sector whose market share list holds its entity series."""
    out: dict[str, str] = {}
    for sector in catalog.sectors.values():
        for share in sector.market_share_sources:
            if share.series:
                out.setdefault(share.source, sector.id)
    return out


class ResolveBrand:
    """Text → the brand, the candidates to choose from, or a plain statement of what is available instead."""

    def __init__(self, catalog: CatalogRepository, directory: EntityDirectory, fetch: FetchSeries | None = None, evidence: ListEvidence | None = None):
        self._catalog = catalog
        self._directory = directory
        self._fetch = fetch
        self._evidence = evidence

    def __call__(self, query: str, refresh: bool = False, check_trends: bool = False) -> dict:
        resolution, scan = self.resolution(query, refresh=refresh)
        return self.describe(resolution, scan, check_trends)

    def resolution(self, query: str, choice: str | None = None, refresh: bool = False) -> tuple[BrandResolution, EntityScan]:
        text = brand_query(query)
        scan = self._directory.scan(refresh)
        catalog = self._catalog.load()
        sector_of = _sector_of(catalog)
        if choice is not None:
            return pick(text, brand_choice(choice), scan, catalog.brands, sector_of), scan
        return resolve(text, scan, catalog.brands, sector_of), scan

    def describe(self, resolution: BrandResolution, scan: EntityScan, check_trends: bool = False) -> dict:
        out = {
            "query": resolution.query, "status": resolution.status,
            "matches": [m.as_dict() for m in resolution.matches], "others": [m.as_dict() for m in resolution.others],
            "total": resolution.total, "scanned_entities": len(scan.records), "skipped_sources": dict(scan.skipped),
        }  # fmt: skip
        if resolution.status == AMBIGUOUS:
            out["message"] = f"'{resolution.query}' adı birden fazla adaya uyuyor ya da eşleşme kesin değil. Devam etmek için bir aday seçin."
        elif resolution.status == NOT_FOUND:
            out.update(self._limits(resolution, scan, check_trends))
        return out

    def _limits(self, resolution: BrandResolution, scan: EntityScan, check_trends: bool) -> dict:
        catalog = self._catalog.load()
        hints = sector_hints(resolution.query, resolution.known, catalog.brands)
        sectors = [{"sector": s, "name": catalog.sector(s).name, "reason": reason} for s, reason in hints]
        message = f"'{resolution.query}' şirket bazında veri veren kaynaklarda bulunamadı; bu nedenle pazar payı hesaplanmadı."
        if resolution.known is not None and resolution.known.note:
            message += f" {resolution.known.note}"
        if scan.skipped:
            message += f" Şu kaynaklar okunamadığı için sonuç kesin değil: {', '.join(sorted(scan.skipped))}."
        return {
            "message": message, "sector_candidates": sectors,
            "evidence": self._evidence.section([resolution.query]) if self._evidence else None,
            "available": [{"kind": "web_evidence", "message": HOW_TO_SEARCH.format(brand=resolution.query)}]
            + _alternatives(catalog, [s["sector"] for s in sectors]) + [self._trends(resolution.query, check_trends)]
            + [{"kind": "user_table", "message": "Kendi pazar payı tablonuzu (entity, date, value) yükleyerek analiz yapabilirsiniz."}],
        }  # fmt: skip

    def _trends(self, query: str, check: bool) -> dict:
        code = trends_code(query, self._catalog.load().brands)
        out = {"kind": "google_trends", "series": code, "is_proxy": True, "listed": None,
               "message": "Google Trends yalnızca Türkiye Top 25 listelerine giren terimleri içerir; değer pazar payı değil, arama ilgisidir."}  # fmt: skip
        if not check or self._fetch is None or code is None:
            return out
        today = date.today()
        try:
            rows = self._fetch(FetchRequest.create("bq_trends", [code], today - timedelta(days=TRENDS_WINDOW_DAYS), today))
        except DomainError as exc:
            return {**out, "message": f"{out['message']} Kontrol edilemedi: {exc}"}
        return {**out, "listed": not rows.empty}


def _alternatives(catalog: Catalog, sector_ids: list[str]) -> list[dict]:
    out = []
    for sector_id in sector_ids:
        sector = catalog.sector(sector_id)
        out.append({"kind": "sector_panel", "sector": sector.id,
                    "message": f"{sector.name} sektörünün makro feature paneli hazırlanabilir."})  # fmt: skip
        for share in sector.market_share_sources:
            if not share.series:
                out.append({"kind": "share_source", "sector": sector.id, "source": share.source, "is_proxy": share.is_proxy,
                            "message": f"{catalog.source(share.source).name}: {share.metric}"})  # fmt: skip
    return out


@dataclass(frozen=True)
class SeriesPlan:
    """A series of the brand's source and the labels of the brand in it."""

    seed: SeedSeries
    focus: str
    siblings: tuple[str, ...]  # other entities of the same brand: they are not competitors
    match: BrandMatch | None = None
    labels: dict[str, str] = field(default_factory=dict)

    def reshape(self, table: pd.DataFrame) -> pd.DataFrame:
        """The table as the analysis sees it: the members of a group become one player."""
        group = self.match.group if self.match else None
        return brand_groups.merged_table(table, group, self.labels) if group else table


@dataclass(frozen=True)
class BrandPeriod:
    start: date
    end: date | None


class _BrandSeries:
    """Which series of its sector a resolved brand appears in."""

    def __init__(self, catalog: CatalogRepository, tables: SourceShareTable):
        self._catalog = catalog
        self._tables = tables

    def share_source(self, match: BrandMatch) -> ShareSource:
        sector = self._catalog.load().sector(match.sector)
        return next(s for s in sector.market_share_sources if s.source == match.source and s.series)

    def period(self, share: ShareSource, start: date | None, end: date | None) -> BrandPeriod:
        today = date.today()
        return BrandPeriod(start or date(today.year - (share.history_years or DEFAULT_YEARS), 1, 1), end)

    def plan(self, match: BrandMatch, period: BrandPeriod, refresh: bool) -> tuple[list[SeriesPlan], dict[str, str]]:
        """Series that list the brand; the others are returned with the reason. The series of the source are fetched
        in one pass; if that fails, what is already cached is used."""
        share = self.share_source(match)
        source = self._catalog.load().source(match.source)
        skipped: dict[str, str] = {}
        try:
            self._tables.prefetch(source.id, list(share.series), period.start, period.end, refresh)
        except (ProviderError, InvalidInput) as exc:
            skipped["fetch"] = str(exc)
        plans = []
        for code in share.series:
            labels = self._tables.labels(source.id, code, period.start, period.end)
            found = [labels[e] for e in match.entity_ids if e in labels]
            seed = source.seed(code)
            if seed is None:
                skipped[code] = "Katalogda seri tanımı yok"
            elif not found:
                skipped[code] = "Aranan marka ya da şirket bu seride yer almıyor"
            elif match.group:
                plans.append(SeriesPlan(seed, match.name, tuple(found), match, labels))
            else:
                plans.append(SeriesPlan(seed, found[0], tuple(found[1:])))
        return plans, skipped


def _config(plan: SeriesPlan, trend_years: int = 3) -> ShareConfig:
    measure = "share" if plan.seed.unit in PERCENT_UNITS else "value"
    return ShareConfig(focus=plan.focus, measure=measure, trend_years=trend_years)


def _display_names(catalog: Catalog, source_id: str, scan: EntityScan) -> dict[str, str]:
    """Source label → catalog brand name, for the players of one source."""
    brand_of: dict[str, str] = {}
    for entry in catalog.brands.entries:  # the first entry of an entity is the widest brand (Türk Telekom before TT Mobil)
        if len(entry.targets) == 1 and entry.targets[0].source == source_id:
            for entity in entry.targets[0].entities:
                brand_of.setdefault(entity, entry.name)
    records = [r for r in scan.records if r.source == source_id]
    if catalog.source(source_id).entity_noun != "marka":
        return {name: brand_of[r.entity_id] for r in records if r.entity_id in brand_of for name in r.names}
    for group in catalog.brands.groups:  # members carry the brand's own spelling
        if group.source == source_id:
            for member in group.members:
                brand_of.setdefault(member.entity, member.name)
    shown = {name: brand_of.get(r.entity_id) or report.brand_label(name) for r in records for name in r.names}
    return shown | {"Diğer şirketler": "Diğer markalar"}


def _relabel_summary(summary: dict, display: dict[str, str]) -> dict:
    return summary | {key: display.get(summary[key], summary[key]) for key in ("focus", "leader", "next_above", "next_below")}


def _relabel_history(history: dict, display: dict[str, str]) -> dict:
    return history | {"series": {display.get(name, name): values for name, values in history["series"].items()}}


def _relabel_segments(block: dict, display: dict[str, str]) -> dict:
    return block | {"segments": [s | {"leader": display.get(s["leader"], s["leader"])} for s in block["segments"]]}


def _source_notes(catalog: Catalog, match: BrandMatch, is_proxy: bool) -> list[dict]:
    return [report.source_note(catalog.source(match.source), is_proxy)]


class AnalyzeBrand:
    """Position, concentration, competitors and movers of a brand across the series of its sector. A text that does not
    lead to one brand returns the resolution (candidates or limits); no share is produced for it."""

    def __init__(
        self,
        catalog: CatalogRepository,
        resolver: ResolveBrand,
        market_share: AnalyzeMarketShare,
        tables: SourceShareTable,
        evidence: ListEvidence | None = None,
        search: Callable[[], SearchInterest] | None = None,
    ):
        self._catalog = catalog
        self._resolver = resolver
        self._share = market_share
        self._tables = tables
        self._evidence = evidence
        self._search = search
        self._series = _BrandSeries(catalog, tables)

    def __call__(
        self,
        query: str,
        choice: str | None = None,
        start: date | None = None,
        end: date | None = None,
        refresh: bool = False,
        trend_years: int = 3,
        search_interest: bool = False,
    ) -> dict:
        """`search_interest` runs BigQuery queries on the user's project, so it is asked for explicitly."""
        resolution, scan = self._resolver.resolution(query, choice, refresh)
        if resolution.status != RESOLVED:
            out = self._resolver.describe(resolution, scan)
            if resolution.status == NOT_FOUND:
                sectors = [s["sector"] for s in out["sector_candidates"]]
                out["search_interest"] = self._search_block(search_interest, resolution.query, sectors[0] if sectors else None)
            return out
        match = resolution.match
        share = self._series.share_source(match)
        period = self._series.period(share, start, end)
        plans, skipped = self._series.plan(match, period, refresh)
        results = self._analyses(match, plans, period, trend_years, skipped)
        if not results:
            return self._no_data(resolution, match, period, skipped) | {"search_interest": self._search_block(search_interest, match.name, match.sector)}
        segments = self._segments(match, share, results[0][0], period)
        out = self._assemble(resolution, scan, share, results, segments, skipped, period)
        return out | {"search_interest": self._search_block(search_interest, match.name, match.sector, [c["entity"] for c in out["competitors"]])}

    def _search_block(self, run: bool, name: str, sector: str | None, competitors: list[str] | None = None) -> dict:
        return run_search(self._search, name, sector, competitors) if run else search_not_run()

    def _analyses(self, match: BrandMatch, plans: list[SeriesPlan], period: BrandPeriod, trend_years: int, skipped: dict) -> list[tuple[SeriesPlan, dict]]:
        out = []
        for plan in plans:
            try:
                result = self._share.from_source(match.source, plan.seed.code, _config(plan, trend_years), period.start, period.end, reshape=plan.reshape)
            except (ProviderError, InvalidInput) as exc:
                skipped[plan.seed.code] = str(exc)
                continue
            player = next(p for p in result["players"] if p["entity"] == result["meta"]["focus"])
            if player["share"]:
                out.append((plan, result))
            else:
                skipped[plan.seed.code] = "Son dönemde bu seride satış ya da hacim görünmüyor"
        return out

    def _segments(self, match: BrandMatch, share: ShareSource, primary: SeriesPlan, period: BrandPeriod) -> dict | None:
        """Share analysis over the series that split the market: gives the segment mix, the overlap with other players
        and the shift-share of the brand. Segments the brand is not active in stay in, they weigh the market."""
        tables = []
        for code in share.segments:
            try:
                table = self._tables(match.source, code, period.start, period.end)[0]
                labels = self._tables.labels(match.source, code, period.start, period.end)
                tables.append(SeriesPlan(primary.seed, primary.focus, (), match, labels).reshape(table).assign(segment=code))
            except (ProviderError, InvalidInput):
                continue
        if len(tables) < 2:
            return None
        try:
            kind = "flow" if primary.seed.kind is SeriesKind.FLOW else "stock"
            return self._share(pd.concat(tables, ignore_index=True), ShareConfig(focus=primary.focus, kind=kind))
        except InvalidInput:
            return None

    def _no_data(self, resolution: BrandResolution, match: BrandMatch, period: BrandPeriod, skipped: dict) -> dict:
        return {
            "query": resolution.query, "status": "no_data", "brand": match.as_dict(), "skipped_series": skipped,
            "message": f"{match.name} kaynakta bulundu; ancak {period.start} sonrası için pay hesaplanabilecek veri alınamadı.",
            "evidence": self._published(resolution, match),
        }  # fmt: skip

    def _group(self, plan: SeriesPlan, result: dict, period: BrandPeriod) -> dict:
        """The group next to its members: the same series analysed with the brands apart."""
        group = plan.match.group
        apart = self._share.from_source(group.source, plan.seed.code, replace(_config(plan), focus=None), period.start, period.end)
        focus = next(p for p in result["players"] if p["entity"] == group.name)
        return brand_groups.summary(group, apart["players"], plan.labels, focus["share"], date.fromisoformat(result["meta"]["last"]))

    def _published(self, resolution: BrandResolution, match: BrandMatch, series: list[dict] | None = None, histories: dict[str, dict] | None = None) -> dict | None:
        """Published figures of the brand. They travel in their own block: no computed field is built from them."""
        if self._evidence is None:
            return None
        members = () if match.group else match.entity_names  # a member's findings are not the group's
        return self._evidence.section([match.name, resolution.query, *members], series, histories)

    def _assemble(
        self,
        resolution: BrandResolution,
        scan: EntityScan,
        share: ShareSource,
        results: list[tuple[SeriesPlan, dict]],
        segments: dict | None,
        skipped: dict,
        period: BrandPeriod,
    ) -> dict:
        catalog = self._catalog.load()
        match = resolution.match
        sector = catalog.sector(match.sector)
        summaries = [report.series_summary(r, p.seed.code, p.seed.name, set(p.siblings)) for p, r in results]
        for summary, (_, result) in zip(summaries, results, strict=True):
            summary["is_proxy"] = share.is_proxy or bool(result["meta"]["source"]["is_proxy"])
        primary_plan, primary = results[0]
        exclude = {label for p, _ in results for label in (p.focus, *p.siblings)}
        is_proxy = any(s["is_proxy"] for s in summaries)
        display = _display_names(catalog, match.source, scan)
        noun = catalog.source(match.source).entity_noun
        group = self._group(primary_plan, primary, period) if match.group else None
        # published figures are compared with the labels of the source, so they are read before anything is renamed
        published = self._published(resolution, match, summaries, {p.seed.code: r["shares"] for p, r in results})
        if match.group:
            title = report.group_headline(match.name, sector.name, summaries[0], len(match.entity_ids), noun, group["without_partial"])
        else:
            title = report.headline(match.name, sector.name, summaries[0], noun)
        # only brand names are respelled everywhere; operators of one company keep their own rows in the tables
        shown = display if noun == "marka" else {}
        summaries = [_relabel_summary(s, shown) for s in summaries]
        return {
            "query": resolution.query, "status": RESOLVED, "brand": match.as_dict(),
            "others": [m.as_dict() for m in resolution.others],
            "sector": {"id": sector.id, "name": sector.name, "coverage": share.metric, "notes": share.notes},
            "headline": title, "entity_noun": noun,
            "group": group,
            "position": summaries[0], "series": summaries,
            "concentration": summaries[0]["concentration"],
            "competitors": report.merge_competitors([(p.seed.code, r) for p, r in results], segments, exclude, display),
            "movers": report.movers(primary, set(primary_plan.siblings), display),
            "share_history": _relabel_history(primary["shares"], shown),
            "series_names": {code: seed.name for code in share.series if (seed := catalog.source(match.source).seed(code))},
            "segments": _relabel_segments(segments["segments"], shown) if segments else None,
            "period": {"requested_start": period.start.isoformat(), "first": primary["meta"]["first"], "last": primary["meta"]["last"]},
            "sources": _source_notes(catalog, match, is_proxy), "is_proxy": is_proxy,
            "issues": report.merged_issues([(p.seed.code, r) for p, r in results]),
            "skipped_series": skipped,
            "evidence": published,
        }  # fmt: skip


@dataclass
class BrandFeatures:
    brand: dict
    panel: pd.DataFrame = field(default_factory=pd.DataFrame)
    specs: list[FeatureSpec] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    is_proxy: bool = False
    location: str | None = None
    withheld: list[str] = field(default_factory=list)  # columns not written to disk: their source's terms forbid storing

    @property
    def panel_id(self) -> str:
        return panel_id(self.brand["name"], self.brand["id"])

    @property
    def storable(self) -> pd.DataFrame:
        """The panel as it may leave memory (saved or exported)."""
        return self.panel.drop(columns=self.withheld)


class BuildBrandFeatures:
    """Monthly point-in-time panel of a resolved brand plus the macro features of its sector. The full brand metrics
    come from the primary series; the other series add their share only."""

    def __init__(
        self,
        catalog: CatalogRepository,
        resolver: ResolveBrand,
        tables: SourceShareTable,
        build_panel: BuildPanel,
        panels: PanelStore,
        search: Callable[[], SearchInterest] | None = None,
    ):
        self._catalog = catalog
        self._resolver = resolver
        self._tables = tables
        self._build = build_panel
        self._panels = panels
        self._search = search
        self._series = _BrandSeries(catalog, tables)

    def __call__(
        self,
        query: str,
        choice: str | None = None,
        start: date | None = None,
        end: date | None = None,
        refresh: bool = False,
        save: bool = True,
        search_interest: bool = False,
    ) -> BrandFeatures | dict:
        """Returns the resolution as a dict if the text does not lead to one brand. `search_interest` adds the Google
        Trends columns; it runs BigQuery queries on the user's project, so it is asked for explicitly."""
        resolution, scan = self._resolver.resolution(query, choice, refresh)
        if resolution.status != RESOLVED:
            return self._resolver.describe(resolution, scan)
        match = resolution.match
        catalog = self._catalog.load()
        share = self._series.share_source(match)
        period = self._series.period(share, start, end)
        plans, skipped = self._series.plan(match, period, refresh)
        primary, extra, is_proxy = self._metrics(catalog, match, plans, period, skipped)
        if primary is None:
            raise InvalidInput(f"{match.name} için {period.start} sonrasında feature üretilecek pay verisi yok")
        macro = self._build(match.sector, period.start, period.end, save=False)
        skipped.update(macro.skipped)
        last = pd.Timestamp(period.end or date.today()) + pd.offsets.MonthEnd(0)
        grid = monthly_grid([primary, *extra.values(), macro.panel], pd.Timestamp(period.start), last)
        joined = pd.concat([primary.reindex(grid), macro.panel.reindex(grid)], axis=1)
        sector = catalog.sector(match.sector)
        panel, specs, recipe_skips = generate(joined, sector.feature_recipes, FeatureConfig(), sector.events)
        skipped.update(recipe_skips)
        specs = [_described(s) for s in specs]
        for name, series in extra.items():
            panel[name] = series.reindex(grid)
            specs.append(FeatureSpec(name, "base", (name,), f"Markanın {name.removeprefix('marka_pay_')} serisindeki payı (%)"))
        panel.index.name = "date"
        result = BrandFeatures(match.as_dict(), panel, specs, skipped, _notes(grid), _source_notes(catalog, match, is_proxy), is_proxy)
        result.withheld = _withheld(catalog, sector, specs)
        self._add_search(result, match, grid, search_interest)
        if save:
            result.location = self._panels.save(result.panel_id, result.storable)
        return result

    def _add_search(self, result: BrandFeatures, match: BrandMatch, grid: pd.DatetimeIndex, run: bool) -> None:
        """Search-interest columns, kept apart from the share columns (family search_interest, always a proxy)."""
        if not run:
            result.notes.append("Arama ilgisi feature'ları üretilmedi; isteğe bağlıdır ve BigQuery sorgusu çalıştırır.")
            return
        try:
            if self._search is None:
                raise InvalidInput("Arama ilgisi bu kurulumda kullanılamıyor")
            found = self._search()(match.name, match.sector)
        except DomainError as exc:
            result.skipped["search_interest"] = str(exc)
            return
        for name, description in found["feature_notes"].items():
            result.panel[name] = found["features"][name].reindex(grid)
            result.specs.append(FeatureSpec(name, "search_interest", (name,), description))
        result.notes += [PROXY_NOTE, ARAMA_PAYI_WITHHELD]
        if found["feature_notes"]:
            result.sources.append(report.source_note(self._catalog.load().source(TRENDS_SOURCE), True))

    def _metrics(self, catalog: Catalog, match: BrandMatch, plans: list[SeriesPlan], period: BrandPeriod, skipped: dict) -> tuple[pd.DataFrame | None, dict[str, pd.Series], bool]:
        source = catalog.source(match.source)
        primary: pd.DataFrame | None = None
        extra: dict[str, pd.Series] = {}
        is_proxy = self._series.share_source(match).is_proxy
        for plan in plans:
            code = plan.seed.code
            try:
                table, meta = self._tables(source.id, code, period.start, period.end)
                metrics = brand_metrics(plan.reshape(table), replace(_config(plan), kind="flow" if plan.seed.kind is SeriesKind.FLOW else "stock"), plan.siblings)
            except (ProviderError, InvalidInput) as exc:
                skipped[code] = str(exc)
                continue
            if not (metrics["marka_pay"].iloc[-1] > 0):
                skipped[code] = "Son dönemde bu seride satış ya da hacim görünmüyor"
                continue
            is_proxy = is_proxy or bool(meta["is_proxy"])
            monthly = point_in_time(metrics, Frequency(plan.seed.freq), source.lag_for(code))
            if primary is None:
                primary = monthly
            else:
                extra[f"marka_pay_{_suffix(code, source.id)}"] = monthly["marka_pay"]
        return primary, extra, is_proxy


def _suffix(code: str, source_id: str) -> str:
    return code.lower().removeprefix(f"{source_id}.").replace(".", "_")


def _described(spec: FeatureSpec) -> FeatureSpec:
    return replace(spec, family="brand", description=BRAND_COLUMNS[spec.name]) if spec.name in BRAND_COLUMNS else spec


def _notes(grid: pd.DatetimeIndex) -> list[str]:
    notes = ["Her satır yalnızca o ayın sonuna kadar yayımlanmış veriyi içerir; rakip_pay her dönemin kendi sıralamasından hesaplanır."]
    if missing := uncovered_years(grid):
        notes.append(f"Dini bayram tablosu {HOLIDAY_YEARS[0]}–{HOLIDAY_YEARS[1]} yıllarını kapsıyor; {', '.join(map(str, missing))} yıllarında takvim sütunları boş.")
    return notes


def _withheld(catalog: Catalog, sector, specs: list[FeatureSpec]) -> list[str]:
    """Columns built from a source whose terms forbid keeping its data (BKM). Specs come inputs first."""
    held = {f.name for f in sector.macro_features if not catalog.source(f.source).storage.observations}
    out = []
    for spec in specs:
        if spec.name in held or held & set(spec.inputs):
            held.add(spec.name)
            out.append(spec.name)
    return out
