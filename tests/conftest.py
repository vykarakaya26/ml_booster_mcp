from __future__ import annotations

from pathlib import Path

import pytest

from mlbooster.infrastructure.catalog_yaml import YamlCatalogRepository
from mlbooster.infrastructure.settings import PACKAGE_DIR

TEST_KEY = "test-key-not-real-0123456789"


@pytest.fixture
def catalog_repo() -> YamlCatalogRepository:
    return YamlCatalogRepository(PACKAGE_DIR / "catalog_data")


@pytest.fixture
def pending_repo(tmp_path) -> YamlCatalogRepository:
    """The packaged catalog plus two features that still wait for a series code (added as user overrides)."""
    overrides = tmp_path / "pending-overrides.yaml"
    overrides.write_text(
        "version: 1\n"
        "new_features:\n"
        "  bankacilik:\n"
        "    - {name: bekleyen_faiz, source: evds3, discover_hint: \"Kredi faizi veri grubu: seri listesinden bulunup bağlanacak\"}\n"
        "  otomotiv:\n"
        "    - {name: bekleyen_guven, source: evds3, discover_hint: \"Güven göstergesi\"}\n",
        encoding="utf-8",
    )
    return YamlCatalogRepository(PACKAGE_DIR / "catalog_data", overrides)


@pytest.fixture
def catalog(catalog_repo):
    return catalog_repo.load()


@pytest.fixture
def api_key(monkeypatch) -> str:
    monkeypatch.setenv("EVDS_API_KEY", TEST_KEY)
    return TEST_KEY


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture(autouse=True)
def _no_dotenv(request, monkeypatch):
    """Offline tests must not see the real key in the developer's .env (no live requests)."""
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setattr("mlbooster.infrastructure.settings.load_dotenv", lambda *a, **k: False)
    home = request.getfixturevalue("tmp_path") / "mlbooster-home"
    monkeypatch.setenv("MLBOOSTER_HOME", str(home))  # overrides must not be written to the real ~/.mlbooster
    monkeypatch.delenv("MLBOOSTER_OVERRIDES", raising=False)
    monkeypatch.setenv("MLBOOSTER_NO_UPDATE_CHECK", "1")  # offline tests must not call GitHub
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
