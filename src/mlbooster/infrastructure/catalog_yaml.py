"""YAML catalog repository. Files are strictly validated with pydantic schemas and converted to domain objects."""

from __future__ import annotations

import os
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from mlbooster.domain.errors import InconsistentCatalog
from mlbooster.domain.model import (
    Access,
    Aggregation,
    AuthKind,
    AuthSpec,
    BrandEntry,
    BrandGroup,
    BrandLexicon,
    BrandTarget,
    Catalog,
    EvidencePolicy,
    EvidenceTier,
    FeatureRecipe,
    Frequency,
    GroupMember,
    HistoryPolicy,
    LicenseSpec,
    MacroFeature,
    RateLimitSpec,
    RefusedSources,
    RestrictedDomain,
    Sector,
    SectorEvent,
    SeedSeries,
    SeriesKind,
    ShareSource,
    Source,
    StoragePolicy,
    Transform,
    Verification,
)
from mlbooster.domain.validation import series_code, slug
from mlbooster.infrastructure.settings import ensure_private_dir

MAX_YAML_BYTES = 256 * 1024
_REMOTE = re.compile(r"^[A-Za-z0-9_.@,+\-]{1,120}/[A-Za-z0-9_.+\-]{0,120}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AuthSchema(_Strict):
    type: AuthKind
    header_name: str | None = None
    env_var: str | None = None
    env_vars: list[str] = Field(default_factory=list)
    ticket_url: str | None = None
    ttl_hours: float | None = None


class RateLimitSchema(_Strict):
    rps: float | None = Field(default=None, gt=0, le=100)
    per_minute: int | None = None
    backoff: Literal["exponential", "fixed"] = "exponential"
    max_obs_per_call: int | None = Field(default=None, ge=1, le=100_000)
    blocked_seconds_on_429: int | None = None
    notes: str | None = None


class LicenseSchema(_Strict):
    commercial: bool | None = None
    redistribution: bool | None = None
    attribution: Literal["required", "recommended", "unknown"] = "unknown"
    notes: str


class StorageSchema(_Strict):
    raw: bool = True
    observations: bool = True


class HistorySchema(_Strict):
    default_years: int | None = Field(default=None, ge=1, le=30)
    revision_days: int | None = Field(default=None, ge=0, le=400)


class SeedSchema(_Strict):
    code: str
    name: str
    freq: Frequency
    kind: SeriesKind = SeriesKind.LEVEL
    unit: str | None = None
    currency: str | None = None
    datagroup: str | None = None
    publication_lag_days: int | None = Field(default=None, ge=0, le=730)
    canary: bool = False
    remote: str | None = None

    @field_validator("remote")
    @classmethod
    def _remote(cls, v: str | None) -> str | None:
        # SDMX path: "<dataflow>/<key>"; a single '/', no segment is '.' or '..' (prevents path traversal).
        # Note: in OECD keys '...' denotes empty dimensions and is legitimate.
        if v is not None and (not _REMOTE.fullmatch(v) or any(seg in {".", ".."} for seg in v.split("/"))):
            raise ValueError(f"Geçersiz remote yolu: {v!r}")
        return v

    @field_validator("code", "datagroup")
    @classmethod
    def _codes(cls, v: str | None) -> str | None:
        return series_code(v) if v is not None else v


class SourceSchema(_Strict):
    id: str
    name: str
    owner: str
    base_url: str
    access: Access
    auth: AuthSchema
    rate_limit: RateLimitSchema = Field(default_factory=RateLimitSchema)
    license: LicenseSchema
    frequency: list[str]
    formats: list[str]
    sectors: list[str]
    publication_lag_days: int = Field(ge=0, le=730)
    verification_status: Verification
    verification_notes: str | None = None
    known_breaks: list[str] = Field(default_factory=list)
    adapter: str | None = None
    priority: int = 99
    storage: StorageSchema = Field(default_factory=StorageSchema)
    history: HistorySchema = Field(default_factory=HistorySchema)
    # Response size limit in MB; raise it only for sources that publish large files (hard cap 200 MB).
    max_response_mb: int = Field(default=50, ge=1, le=200)
    entity_noun: Literal["şirket", "marka", "banka", "grup"] = "şirket"
    series: list[SeedSchema] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        return slug(v, "source")

    @field_validator("base_url")
    @classmethod
    def _https_only(cls, v: str) -> str:
        parts = urlsplit(v)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("base_url https olmalıdır")
        return v

    def to_domain(self) -> Source:
        a = self.auth
        return Source(
            id=self.id,
            name=self.name,
            owner=self.owner,
            base_url=self.base_url,
            access=self.access,
            auth=AuthSpec(
                a.type, a.header_name, tuple(a.env_vars or ([a.env_var] if a.env_var else [])), a.ticket_url, a.ttl_hours
            ),
            rate_limit=RateLimitSpec(
                self.rate_limit.rps,
                self.rate_limit.per_minute,
                self.rate_limit.max_obs_per_call,
                self.rate_limit.blocked_seconds_on_429,
                self.rate_limit.notes,
            ),
            license=LicenseSpec(
                self.license.commercial, self.license.redistribution, self.license.attribution, self.license.notes
            ),
            frequencies=tuple(self.frequency),
            formats=tuple(self.formats),
            sectors=tuple(self.sectors),
            publication_lag_days=self.publication_lag_days,
            verification=self.verification_status,
            verification_notes=self.verification_notes,
            known_breaks=tuple(self.known_breaks),
            provider=self.adapter,
            priority=self.priority,
            series=tuple(SeedSeries(**s.model_dump()) for s in self.series),
            storage=StoragePolicy(self.storage.raw, self.storage.observations),
            history=HistoryPolicy(self.history.default_years, self.history.revision_days),
            max_response_mb=self.max_response_mb,
            entity_noun=self.entity_noun,
        )


class FeatureSchema(_Strict):
    name: str
    source: str
    series: str | None = None
    transform: Transform = Transform.LEVEL
    agg: Aggregation | None = None
    real: bool = False
    discover_hint: str | None = None

    @field_validator("series")
    @classmethod
    def _series(cls, v: str | None) -> str | None:
        return series_code(v) if v is not None else v

    def to_domain(self) -> MacroFeature:
        if self.series is None and not self.discover_hint:
            raise InconsistentCatalog(f"{self.name}: series boşsa discover_hint zorunludur")
        return MacroFeature(**self.model_dump())


class ShareSchema(_Strict):
    source: str
    metric: str
    is_proxy: bool = False
    notes: str | None = None
    series: list[str] = Field(default_factory=list)
    entities_from: list[str] = Field(default_factory=list)
    segments: list[str] = Field(default_factory=list)
    history_years: int | None = Field(default=None, ge=1, le=30)

    @field_validator("series", "entities_from", "segments")
    @classmethod
    def _series(cls, v: list[str]) -> list[str]:
        return [series_code(code) for code in v]

    def to_domain(self) -> ShareSource:
        return ShareSource(
            self.source, self.metric, self.is_proxy, self.notes, tuple(self.series), tuple(self.entities_from),
            tuple(self.segments), self.history_years,
        )  # fmt: skip


class RecipeSchema(_Strict):
    name: str
    op: str
    inputs: list[str]
    window: int | None = None
    note: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return slug(v, "derived_feature")

    def to_domain(self) -> FeatureRecipe:
        return FeatureRecipe(self.name, self.op, tuple(self.inputs), self.window, self.note)


class EventSchema(_Strict):
    name: str
    start: str
    kind: Literal["pulse", "step"] = "step"
    end: str | None = None
    note: str | None = None
    source: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return slug(v, "event")

    def to_domain(self) -> SectorEvent:
        return SectorEvent(**self.model_dump())


class SectorSchema(_Strict):
    id: str
    name: str
    macro_features: list[FeatureSchema] = Field(default_factory=list)
    sector_sources: list[str] = Field(default_factory=list)
    market_share_sources: list[ShareSchema] = Field(default_factory=list)
    ml_use_cases: list[str] = Field(default_factory=list)
    feature_recipes: list[RecipeSchema] = Field(default_factory=list)
    events: list[EventSchema] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        return slug(v, "sector")

    def to_domain(self) -> Sector:
        return Sector(
            id=self.id,
            name=self.name,
            macro_features=tuple(f.to_domain() for f in self.macro_features),
            sector_sources=tuple(self.sector_sources),
            market_share_sources=tuple(m.to_domain() for m in self.market_share_sources),
            ml_use_cases=tuple(self.ml_use_cases),
            feature_recipes=self._recipes(),
            events=tuple(e.to_domain() for e in self.events),
        )

    def _recipes(self) -> tuple[FeatureRecipe, ...]:
        names = {f.name for f in self.macro_features}
        out = []
        for r in self.feature_recipes:
            unknown = set(r.inputs) - names
            if unknown:
                raise InconsistentCatalog(f"{self.id}/{r.name}: tarifte bilinmeyen feature var: {sorted(unknown)}")
            if r.name in names:
                raise InconsistentCatalog(f"{self.id}/{r.name}: tarif adı bir makro feature adıyla çakışıyor")
            out.append(r.to_domain())
        return tuple(out)


class BrandTargetSchema(_Strict):
    source: str
    entities: list[str] = Field(min_length=1)

    @field_validator("entities")
    @classmethod
    def _entities(cls, v: list[str]) -> list[str]:
        return [series_code(code) for code in v]


class BrandEntrySchema(_Strict):
    name: str = Field(min_length=2, max_length=80)
    aliases: list[str] = Field(default_factory=list)
    targets: list[BrandTargetSchema] = Field(default_factory=list)
    sector: str | None = None
    note: str | None = None

    def to_domain(self) -> BrandEntry:
        if not self.targets and self.sector is None:
            raise InconsistentCatalog(f"{self.name}: marka kaydında targets ya da sector olmalıdır")
        targets = tuple(BrandTarget(t.source, tuple(t.entities)) for t in self.targets)
        return BrandEntry(self.name, tuple(self.aliases), targets, self.sector, self.note)


class GroupMemberSchema(_Strict):
    entity: str = Field(pattern=r"^[A-Za-z0-9_.]{1,64}$")
    name: str = Field(min_length=2, max_length=80)
    url: str
    checked: date
    start: date | None = Field(default=None, alias="from")
    end: date | None = Field(default=None, alias="to")
    note: str | None = None
    ownership: float | None = Field(default=None, gt=0, le=1)

    @field_validator("url")
    @classmethod
    def _https_only(cls, v: str) -> str:
        if urlsplit(v).scheme != "https":
            raise ValueError("üyelik kaynağı https olmalıdır")
        return v

    def to_domain(self) -> GroupMember:
        return GroupMember(self.entity, self.name, self.url, self.checked, self.start, self.end, self.note, self.ownership)


class BrandGroupSchema(_Strict):
    id: str
    name: str = Field(min_length=2, max_length=80)
    source: str
    aliases: list[str] = Field(default_factory=list)
    members: list[GroupMemberSchema] = Field(min_length=2)
    note: str | None = None

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        return slug(v)

    def to_domain(self) -> BrandGroup:
        return BrandGroup(self.id, self.name, self.source, tuple(m.to_domain() for m in self.members), tuple(self.aliases), self.note)


class BrandsSchema(_Strict):
    """catalog_data/brands.yaml: name knowledge used to resolve brands against the entity-level sources."""

    legal_tokens: list[str] = Field(default_factory=list)
    generic_tokens: list[str] = Field(default_factory=list)
    sector_keywords: dict[str, list[str]] = Field(default_factory=dict)
    brands: list[BrandEntrySchema] = Field(default_factory=list)
    groups: list[BrandGroupSchema] = Field(default_factory=list)

    def to_domain(self) -> BrandLexicon:
        return BrandLexicon(
            tuple(b.to_domain() for b in self.brands), frozenset(self.legal_tokens), frozenset(self.generic_tokens),
            tuple((sector, tuple(words)) for sector, words in self.sector_keywords.items()),
            tuple(g.to_domain() for g in self.groups),
        )  # fmt: skip


def _read_yaml(path: Path) -> dict:
    if path.stat().st_size > MAX_YAML_BYTES:
        raise InconsistentCatalog(f"Katalog dosyası çok büyük: {path.name}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))  # safe_load: no object construction
    except yaml.YAMLError:
        raise InconsistentCatalog(f"Geçersiz YAML: {path.name}") from None
    if not isinstance(data, dict):
        raise InconsistentCatalog(f"Katalog dosyası bir anahtar-değer eşlemesi (mapping) olmalıdır: {path.name}")
    return data


class OverrideSeedSchema(SeedSchema):
    verified_at: str | None = None


_DOMAIN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
Confidence = Literal["low", "medium", "high"]


def _domains(values: list[str]) -> list[str]:
    bad = [v for v in values if not _DOMAIN.fullmatch(v)]
    if bad:
        raise ValueError(f"geçersiz alan adı: {bad}")
    return values


class EvidenceTierSchema(_Strict):
    id: Literal["official", "company", "press"]
    rank: int = Field(ge=1, le=3)
    label: str
    reason: str
    max_confidence: Confidence
    domains: list[str]
    requires_original: bool = False

    _check = field_validator("domains")(_domains)

    def to_domain(self) -> EvidenceTier:
        return EvidenceTier(self.id, self.rank, self.label, self.reason, self.max_confidence, tuple(self.domains), self.requires_original)


class BrandDomainRuleSchema(_Strict):
    min_letters: int = Field(ge=3)
    max_confidence: Confidence
    deny_words: list[str]


class RestrictedSchema(_Strict):
    domain: str
    tier: Literal["official", "company", "press"]
    path_pattern: str
    reason: str

    @field_validator("path_pattern")
    @classmethod
    def _pattern(cls, v: str) -> str:
        re.compile(v)
        return v


class RefusedSchema(_Strict):
    label: str
    reason: str
    domains: list[str]

    _check = field_validator("domains")(_domains)


class PaidResearchSchema(_Strict):
    reason: str
    names: list[str]
    domains: list[str]

    _check = field_validator("domains")(_domains)


class EvidenceSearchSchema(_Strict):
    max_searches: int = Field(ge=1, le=30)
    max_fetches: int = Field(ge=1, le=50)
    min_independent_sources: int = Field(ge=1, le=5)
    queries: dict[Literal["tr", "en"], list[str]]
    sector_terms: dict[str, dict[Literal["tr", "en"], str]] = Field(default_factory=dict)


class EvidenceSchema(_Strict):
    """catalog_data/evidence_sources.yaml: which web sources a published share figure may come from."""

    current_max_age_days: int = Field(ge=30)
    contradiction_pp: float = Field(gt=0)
    quote_max_words: int = Field(ge=5, le=15)
    tiers: list[EvidenceTierSchema]
    company_domains: dict[str, list[str]] = Field(default_factory=dict)
    brand_domain_rule: BrandDomainRuleSchema
    restricted: list[RestrictedSchema] = Field(default_factory=list)
    refused: list[RefusedSchema]
    paid_research: PaidResearchSchema
    search: EvidenceSearchSchema

    def to_domain(self) -> EvidencePolicy:
        rule, paid, search = self.brand_domain_rule, self.paid_research, self.search
        return EvidencePolicy(
            tiers=tuple(t.to_domain() for t in sorted(self.tiers, key=lambda t: t.rank)),
            company_domains=tuple((brand, tuple(_domains(sites))) for brand, sites in self.company_domains.items()),
            brand_rule_min_letters=rule.min_letters, brand_rule_max_confidence=rule.max_confidence,
            brand_rule_deny_words=tuple(rule.deny_words),
            restricted=tuple(RestrictedDomain(r.domain, r.tier, r.path_pattern, r.reason) for r in self.restricted),
            refused=tuple(RefusedSources(r.label, r.reason, tuple(r.domains)) for r in self.refused),
            paid_reason=paid.reason, paid_names=tuple(paid.names), paid_domains=tuple(paid.domains),
            current_max_age_days=self.current_max_age_days, contradiction_pp=self.contradiction_pp,
            quote_max_words=self.quote_max_words, max_searches=search.max_searches, max_fetches=search.max_fetches,
            min_independent_sources=search.min_independent_sources,
            queries=tuple((lang, tuple(templates)) for lang, templates in search.queries.items()),
            sector_terms=tuple((sector, tuple(terms.items())) for sector, terms in search.sector_terms.items()),
        )  # fmt: skip


class OverridesSchema(_Strict):
    """~/.mlbooster/catalog/overrides.yaml — series discovered by the user."""

    version: Literal[1] = 1
    seeds: dict[str, list[OverrideSeedSchema]] = Field(default_factory=dict)  # source → seed series
    features: dict[str, dict[str, str]] = Field(default_factory=dict)  # sector → existing feature → series code
    new_features: dict[str, list[FeatureSchema]] = Field(default_factory=dict)  # sector → added features

    @field_validator("features")
    @classmethod
    def _valid_codes(cls, v: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        for sector, mapping in v.items():
            slug(sector, "sector")
            for code in mapping.values():
                series_code(code)
        return v


class YamlCatalogRepository:
    """Packaged catalog + user overrides (if any). Implements the CatalogRepository and CatalogOverrides ports."""

    def __init__(self, root: Path, overrides_path: Path | None = None):
        self._root = root
        self._overrides_path = overrides_path
        self._cache: Catalog | None = None

    def load(self) -> Catalog:
        if self._cache is None:
            self._cache = self._load()
        return self._cache

    def _load(self) -> Catalog:
        try:
            sources = [SourceSchema.model_validate(_read_yaml(p)).to_domain() for p in self._files("sources")]
            sectors = [SectorSchema.model_validate(_read_yaml(p)).to_domain() for p in self._files("sectors")]
            overrides = self._read_overrides()
            brands_path = self._root / "brands.yaml"
            brands = BrandsSchema.model_validate(_read_yaml(brands_path)).to_domain() if brands_path.exists() else BrandLexicon()
            evidence_path = self._root / "evidence_sources.yaml"
            evidence = EvidenceSchema.model_validate(_read_yaml(evidence_path)).to_domain() if evidence_path.exists() else EvidencePolicy()
        except ValidationError as exc:
            raise InconsistentCatalog(f"Katalog schema hatası: {exc}") from None
        source_map = {s.id: s for s in sources}
        sector_map = {s.id: s for s in sectors}
        for source_id, seeds in overrides.seeds.items():
            if source_id in source_map:
                extra = {s.code: SeedSeries(**s.model_dump(exclude={"verified_at"})) for s in seeds}
                kept = tuple(s for s in source_map[source_id].series if s.code not in extra)
                source_map[source_id] = replace(source_map[source_id], series=kept + tuple(extra.values()))
        for sector_id, added in overrides.new_features.items():
            if sector_id not in sector_map:
                raise InconsistentCatalog(f"Override: bilinmeyen sektör {sector_id}")
            sector = sector_map[sector_id]
            existing = {f.name for f in sector.macro_features}
            extra = tuple(f.to_domain() for f in added if f.name not in existing)
            sector_map[sector_id] = replace(sector, macro_features=sector.macro_features + extra)
        for sector_id, mapping in overrides.features.items():
            if sector_id not in sector_map:
                raise InconsistentCatalog(f"Override: bilinmeyen sektör {sector_id}")
            sector = sector_map[sector_id]
            unknown = set(mapping) - {f.name for f in sector.macro_features}
            if unknown:  # fail explicitly instead of silently ignoring
                raise InconsistentCatalog(
                    f"Override: {sector_id} sektöründe bulunmayan feature'lar: {sorted(unknown)}. "
                    "Yeni bir feature için `catalog set-feature --create` kullanın."
                )
            features = tuple(
                replace(f, series=mapping[f.name]) if f.name in mapping else f for f in sector.macro_features
            )
            sector_map[sector_id] = replace(sector, macro_features=features)
        return Catalog(sources=source_map, sectors=sector_map, brands=brands, evidence=evidence)

    def _read_overrides(self) -> OverridesSchema:
        if self._overrides_path is None or not self._overrides_path.exists():
            return OverridesSchema()
        return OverridesSchema.model_validate(_read_yaml(self._overrides_path))

    def set_feature(
        self,
        sector_id: str,
        feature: str,
        seed: SeedSeries,
        source_id: str,
        new_feature: MacroFeature | None = None,
    ) -> str:
        if self._overrides_path is None:
            raise InconsistentCatalog("Override dosyası yapılandırılmamış")
        current = self._read_overrides().model_dump(mode="json")
        seeds = [s for s in current["seeds"].get(source_id, []) if s["code"] != seed.code]
        seeds.append(
            {
                "code": seed.code, "name": seed.name, "freq": seed.freq.value, "kind": seed.kind.value,
                "unit": seed.unit, "currency": seed.currency, "datagroup": seed.datagroup,
                "publication_lag_days": seed.publication_lag_days, "canary": False, "remote": seed.remote,
                "verified_at": date.today().isoformat(),
            }
        )  # fmt: skip
        current["seeds"][source_id] = seeds
        if new_feature is not None:
            added = [f for f in current["new_features"].get(sector_id, []) if f["name"] != feature]
            added.append(
                {
                    "name": new_feature.name, "source": new_feature.source, "series": seed.code,
                    "transform": new_feature.transform.value,
                    "agg": new_feature.agg.value if new_feature.agg else None,
                    "real": new_feature.real, "discover_hint": None,
                }
            )  # fmt: skip
            current["new_features"][sector_id] = added
        else:
            current["features"].setdefault(sector_id, {})[feature] = seed.code
        OverridesSchema.model_validate(current)  # validate before writing
        _atomic_write_yaml(self._overrides_path, current)
        self._cache = None  # so that the next load() sees the new value
        return str(self._overrides_path)

    def _files(self, kind: str) -> list[Path]:
        return sorted((self._root / kind).glob("*.yaml"))


def _atomic_write_yaml(path: Path, data: dict) -> None:
    ensure_private_dir(path.parent)
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(
        "# mlbooster user overrides — managed with `mlbooster catalog set-feature`.\n"
        + yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
