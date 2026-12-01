"""Ports: the capabilities the core expects from the outside world. Infrastructure implements them."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from threading import Event
from typing import Protocol

import pandas as pd

from mlbooster.application.dto import FetchRequest, ResearchEvent, ResearchOutcome, RunnerReadiness, Skill
from mlbooster.domain.model import Catalog, HealthResult, MacroFeature, SeedSeries, ShareEvidence, Source
from mlbooster.domain.services.brand_resolution import EntityScan


class CatalogRepository(Protocol):
    def load(self) -> Catalog: ...


class CredentialCheck(Protocol):
    """Tells whether a credential is configured. Callers only test for presence."""

    def get(self, env_var: str) -> object | None: ...


class CatalogOverrides(Protocol):
    """Persists series codes discovered by the user without touching the packaged catalog."""

    def set_feature(
        self,
        sector_id: str,
        feature: str,
        seed: SeedSeries,
        source_id: str,
        new_feature: MacroFeature | None = None,
    ) -> str:
        """Writes the override and returns its location; the next `load()` sees the new value.
        If `new_feature` is given, a new feature is added to the sector."""
        ...


class SupportsSearch(Protocol):
    """Optional provider capability: keyword search over data groups/series."""

    def search(self, text: str, limit: int = 20) -> pd.DataFrame:
        """DataFrame[datagroup, name, freq, start, end]"""
        ...


class SeriesProvider(Protocol):
    """Access to a single data source. `fetch` returns an observation frame (domain.observations)."""

    def list_series(self, query: str | None = None) -> pd.DataFrame:
        """DataFrame[series_id, name, freq, start, end, datagroup]"""
        ...

    def fetch(self, request: FetchRequest) -> pd.DataFrame: ...

    def healthcheck(self) -> HealthResult: ...

    def close(self) -> None: ...


class ProviderFactory(Protocol):
    def available(self) -> set[str]:
        """`provider` keys of the sources that have an implemented provider."""
        ...

    def create(self, source: Source) -> SeriesProvider: ...


class ObservationStore(Protocol):
    def write(self, observations: pd.DataFrame) -> None: ...

    def read(
        self,
        source_id: str,
        series_ids: list[str] | None = None,
        as_of: datetime | None = None,
    ) -> pd.DataFrame:
        """For each key, the latest vintage up to the `as_of` instant."""
        ...

    def record_requested_start(self, source_id: str, series_ids: list[str], metric: str, start: date) -> None:
        """Records that the provider was asked for the full history of these series from `start` onwards.
        The record is only ever moved to an earlier date."""
        ...

    def requested_start(self, source_id: str, series_id: str, metric: str) -> date | None:
        """Earliest start the provider was asked for, for this series and metric; None without a record.
        If the series' first observation is later than this date, the source has no earlier data."""
        ...


class EntityDirectory(Protocol):
    def scan(self, refresh: bool = False) -> EntityScan:
        """Players of the entity-level sources, and the sources that could not be read."""
        ...


class EvidenceStore(Protocol):
    """Published share figures found on the web. Kept apart from the observation store: these are not observations."""

    def add(self, evidence: ShareEvidence) -> bool:
        """False if the same URL and claim is already stored."""
        ...

    def list(self, brand_keys: list[str] | None = None) -> list[ShareEvidence]: ...

    def remove(self, evidence_id: str, reason: str, at: date) -> ShareEvidence | None:
        """Deletes the record and remembers its id, so that the same wrong claim is not recorded again.
        Returns the removed record; None if the id is unknown."""
        ...

    def rejection(self, evidence_id: str) -> str | None:
        """The reason a claim was rejected earlier; None if it was not."""
        ...


class ResearchRunner(Protocol):
    """Runs the evidence search through one AI assistant outside the package. The package itself has no LLM."""

    assistant: str  # id, e.g. "claude"
    label: str  # name shown to users

    def readiness(self) -> RunnerReadiness:
        """Local check that spends nothing."""
        ...

    def run(self, brand: str, sector: str | None, on_event: Callable[[ResearchEvent], None], cancel: Event) -> ResearchOutcome: ...


class ResearchRunners(Protocol):
    """The assistants installed on this computer."""

    def options(self) -> list[dict]:
        """id, label, ready, reason, next_step, preferred of every assistant; local checks only."""
        ...

    def select(self, assistant: str | None) -> ResearchRunner:
        """The named assistant, or the best default. Unknown ids are refused."""
        ...


class SkillRepository(Protocol):
    """The analysis guides shipped with the package, by name."""

    def load(self) -> dict[str, Skill]: ...


class ClientIntegrator(Protocol):
    """Registers the MCP server with AI clients (as text) and installs the skills."""

    def clients(self) -> list[str]: ...

    def instructions(self, client: str) -> str: ...

    def skill_targets(self) -> list[str]: ...

    def install_skills(self, client: str | None, project: str | None) -> dict: ...

    def package_skills(self, skills: list[Skill], folder: str) -> dict: ...


class DocumentReader(Protocol):
    def read(self, url: str) -> list[str]:
        """Text of each page of one public document. Held in memory only."""
        ...


class PanelStore(Protocol):
    def save(self, sector_id: str, panel: pd.DataFrame) -> str:
        """Persists the panel and returns its location."""
        ...

    def export(self, panel: pd.DataFrame, path: Path) -> str:
        """Exports to a path explicitly given by the user (local CLI only)."""
        ...


class UpdateSource(Protocol):
    def latest_version(self) -> str | None:
        """Latest published version (e.g. '0.4.0'); None if unknown."""
        ...


class TableReader(Protocol):
    def read(self, path: Path) -> pd.DataFrame:
        """Reads a local CSV/JSON table supplied by the user (CLI only; MCP does not accept file paths)."""
        ...

    def parse(self, text: str, fmt: str) -> pd.DataFrame:
        """Parses CSV/JSON table text held in memory (fmt: 'csv' | 'json'); writes nothing to disk."""
        ...
