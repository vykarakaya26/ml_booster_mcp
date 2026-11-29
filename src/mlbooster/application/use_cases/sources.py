"""What every data source offers and what it needs, and the series already stored. Nothing here touches the network:
an assistant uses it to pick a source, see what is missing and read data that was fetched earlier."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pandas as pd

from mlbooster.application.ports import CatalogRepository, CredentialCheck, ObservationStore, ProviderFactory
from mlbooster.domain.errors import InvalidInput
from mlbooster.domain.model import Catalog, Source
from mlbooster.domain.services.brand_resolution import fold
from mlbooster.domain.validation import series_code, slug

# Read by the provider when present; the source also works without them (Google ADC file).
OPTIONAL_VARIABLES = frozenset({"GOOGLE_APPLICATION_CREDENTIALS"})
# Code families whose members are not all listed in the catalog.
OPEN_PREFIXES = (("TP.", "evds3"), ("BQT.", "bq_trends"))
ROW_COLUMNS = ("series_id", "entity_id", "entity_name", "metric", "date", "freq", "value", "unit", "is_proxy")
MAX_ROWS = 1000
MAX_MATCHES = 200


class SourceGuide:
    def __init__(self, catalog: CatalogRepository, providers: ProviderFactory, credentials: CredentialCheck | None):
        self._catalog = catalog
        self._providers = providers
        self._credentials = credentials

    def overview(self, sector: str | None = None) -> list[dict]:
        catalog = self._catalog.load()
        wanted = slug(sector, "sector") if sector else None
        if wanted:
            catalog.sector(wanted)  # an unknown sector is an error, not an empty list
        ready = self._providers.available()
        return [self._entry(catalog, s, ready) for s in catalog.sources.values() if wanted is None or wanted in _sectors_of(catalog, s)]

    def describe(self, source_id: str) -> dict:
        catalog = self._catalog.load()
        source = catalog.source(slug(source_id, "source"))
        shares = [
            {"sector": sector.id, "series": list(m.series), "segments": list(m.segments), "is_proxy": m.is_proxy, "notes": m.notes}
            for sector in catalog.sectors.values() for m in sector.market_share_sources if m.source == source.id
        ]  # fmt: skip
        features = [
            {"sector": sector.id, "feature": f.name, "series": f.series}
            for sector in catalog.sectors.values() for f in sector.macro_features if f.source == source.id
        ]  # fmt: skip
        return self._entry(catalog, source, self._providers.available()) | {
            "base_url": source.base_url,
            "publication_lag_days": source.publication_lag_days,
            "verification_status": source.verification.value,
            "verification_notes": source.verification_notes,
            "known_breaks": list(source.known_breaks),
            "license_terms": {
                "commercial": source.license.commercial, "redistribution": source.license.redistribution,
                "attribution": source.license.attribution, "notes": source.license.notes,
            },
            "default_history_years": source.history.default_years,
            "series": [_series(source, s) for s in source.series],
            "market_share": shares,
            "features": features,
        }  # fmt: skip

    def find_series(self, text: str = "", source_id: str | None = None, limit: int = 50) -> dict:
        """Catalog series of every source whose code or name holds all the words; diacritics are ignored."""
        catalog = self._catalog.load()
        only = catalog.source(slug(source_id, "source")).id if source_id else None
        words = fold(text[:100]).split()
        found = [
            _series(source, seed) | {"source": source.id}
            for source in catalog.sources.values() if only is None or source.id == only
            for seed in source.series
            if all(w in fold(f"{seed.code} {seed.name} {source.name}") for w in words)
        ]  # fmt: skip
        top = max(1, min(limit, MAX_MATCHES))
        return {"matches": len(found), "series": found[:top]}

    def source_of(self, series_ids: Sequence[str]) -> str:
        """The one source the codes belong to, so that a caller does not have to name it."""
        if not series_ids:
            raise InvalidInput("En az bir seri kodu verin")
        catalog = self._catalog.load()
        known = {seed.code: source.id for source in catalog.sources.values() for seed in source.series}
        found = set()
        for raw in series_ids:
            code = series_code(raw)
            owner = known.get(code) or next((sid for prefix, sid in OPEN_PREFIXES if code.startswith(prefix)), None)
            if owner is None:
                raise InvalidInput(f"{code} katalogda yok; source parametresini verin ya da find_series ile kodu arayın")
            found.add(owner)
        if len(found) > 1:
            raise InvalidInput(f"Seriler farklı kaynaklara ait ({', '.join(sorted(found))}); her kaynak için ayrı çağrı yapın")
        return found.pop()

    def _entry(self, catalog: Catalog, source: Source, ready: set[str]) -> dict:
        required = [v for v in source.auth.env_vars if v not in OPTIONAL_VARIABLES]
        missing = [v for v in required if self._credentials is None or self._credentials.get(v) is None]
        has_provider = source.provider in ready
        return {
            "id": source.id,
            "name": source.name,
            "owner": source.owner,
            "access": source.access.value,
            "frequency": list(source.frequencies),
            "provider_ready": has_provider,
            "credentials_required": required,
            "credentials_missing": missing,  # names only; values are never returned
            "usable": has_provider and not missing,
            "series_count": len(source.series),
            "sectors": _sectors_of(catalog, source),
            "stores_data": source.storage.observations,
        }


def _sectors_of(catalog: Catalog, source: Source) -> list[str]:
    used = set(source.sectors)
    for sector in catalog.sectors.values():
        if any(f.source == source.id for f in sector.macro_features) or any(m.source == source.id for m in sector.market_share_sources):
            used.add(sector.id)
    return sorted(used)


def _series(source: Source, seed) -> dict:
    lag = seed.publication_lag_days if seed.publication_lag_days is not None else source.publication_lag_days
    return {
        "series_id": seed.code, "name": seed.name, "freq": seed.freq.value, "kind": seed.kind.value,
        "unit": seed.unit, "publication_lag_days": lag,
    }  # fmt: skip


class ReadStoredSeries:
    """Rows of the local store: what earlier fetches brought, including the entity (company, brand, group) breakdown."""

    def __init__(self, catalog: CatalogRepository, store: ObservationStore):
        self._catalog = catalog
        self._store = store

    def __call__(
        self, source_id: str, series_ids: Sequence[str], start: date | None = None, end: date | None = None,
        entity: str | None = None, limit: int = 200,
    ) -> dict:  # fmt: skip
        source = self._catalog.load().source(slug(source_id, "source"))
        if not source.storage.observations:
            raise InvalidInput(f"{source.name}: kullanım koşulları gereği veriler saklanmaz; fetch_series ile kaynaktan çekin")
        codes = [series_code(c) for c in series_ids]
        if not codes:
            raise InvalidInput("En az bir seri kodu verin")
        frame = self._store.read(source.id, codes)
        if not frame.empty:
            dates = pd.to_datetime(frame["date"])
            keep = pd.Series(True, index=frame.index)
            if start:
                keep &= dates >= pd.Timestamp(start)
            if end:
                keep &= dates <= pd.Timestamp(end)
            if entity:
                wanted = fold(entity[:80])
                names = frame["entity_name"].fillna("").map(fold)
                keep &= (frame["entity_id"].fillna("").map(fold) == wanted) | names.str.contains(wanted, regex=False)
            frame = frame[keep]
        top = max(1, min(limit, MAX_ROWS))
        if frame.empty:
            return {"rows": 0, "data": [], "entities": [], "truncated": False,
                    "note": "Yerel depoda eşleşen gözlem yok; önce fetch_series ile çekin."}  # fmt: skip
        frame = frame.sort_values(["date", "series_id", "entity_id"])
        rows = frame.tail(top)[[c for c in ROW_COLUMNS if c in frame.columns]]
        entities = sorted({str(n) for n in frame["entity_name"].dropna() if str(n)})
        return {
            "rows": len(frame),
            "data": rows.astype({"date": str}).to_dict(orient="records"),
            "entities": entities[:MAX_MATCHES],
            "truncated": len(frame) > top,
            "attribution": f"Kaynak: {source.owner} — {source.name}",
        }
