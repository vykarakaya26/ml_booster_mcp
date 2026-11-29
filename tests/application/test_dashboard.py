"""The overview screen reads the store only: nothing is invented, features match the panel's arithmetic."""

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from fakes import FakeProviderFactory, InMemoryObservationStore, InMemoryPanelStore
from mlbooster.bootstrap import Container
from mlbooster.domain.errors import DomainError
from mlbooster.domain.services.freshness import is_current

TODAY = date(2026, 11, 29)
MONTHS = pd.date_range("2024-01-31", "2026-10-31", freq="ME")


def _rows(source, series, values, dates, *, freq="M", metric="level", entity="", name=None, lag=0):
    return pd.DataFrame(
        {
            "source_id": source, "dataset_id": "x", "series_id": series, "entity_id": entity, "entity_name": name,
            "metric": metric, "date": [d.date() for d in dates], "freq": freq, "value": values, "unit": None,
            "currency": None, "is_proxy": False, "vintage_ts": datetime(2026, 11, 20, 8, 0, tzinfo=UTC),
            "publication_lag_days": lag,
        }
    )  # fmt: skip


@pytest.fixture
def store():
    return InMemoryObservationStore()


@pytest.fixture
def dashboard(catalog_repo, store):
    container = Container(
        catalog=catalog_repo, providers=FakeProviderFactory({}), observations=store,
        panels=InMemoryPanelStore(), overrides=catalog_repo,
    )  # fmt: skip
    return lambda sector, today=TODAY: container.dashboard(sector, today)


def _by_name(data):
    return {f["feature"]: f for f in data["features"]}


def test_empty_store_reports_missing_data_and_invents_nothing(dashboard):
    data = dashboard("otomotiv")
    assert data["stored_series"] == 0 and data["last_fetch"] is None and data["market_share"] is None
    assert all(f["value"] is None and f["history"] == [] for f in data["features"])
    counts = data["counts"]
    assert counts["current"] == counts["stale"] == 0
    assert counts["no_data"] + counts["pending"] + counts["not_stored"] == counts["features"]
    states = {s["id"]: s["state"] for s in data["sources"]}
    assert states["bkm"] == "not_stored" and states["odmd"] == "no_data" and len(states) == 14


def test_feature_values_follow_the_panel_arithmetic(dashboard, store):
    days = pd.bdate_range("2026-08-03", "2026-10-30")
    values = np.linspace(40.0, 43.0, len(days))
    store.write(_rows("evds3", "TP.DK.USD.A", values, days, freq="B"))
    feature = _by_name(dashboard("otomotiv"))["usdtry_logdiff"]
    monthly = pd.Series(values, index=days).resample("ME").mean()
    assert feature["value"] == pytest.approx(np.log(monthly.iloc[-1]) - np.log(monthly.iloc[-2]))
    assert feature["date"] == "2026-10-31" and feature["state"] == "stale"  # daily series, last day a month ago
    assert _by_name(dashboard("otomotiv", date(2026, 11, 2)))["usdtry_logdiff"]["state"] == "current"


def test_real_feature_waits_for_the_deflator(dashboard, store):
    weeks = pd.date_range("2024-01-05", "2026-11-20", freq="W-FRI")
    store.write(_rows("evds3", "TP.KKHARTUT.KT3", np.full(len(weeks), 100.0), weeks, freq="W"))
    waiting = _by_name(dashboard("otomotiv"))["kart_arac_reel_yoy"]
    assert waiting["value"] is None and waiting["reason"] == "deflator"
    store.write(_rows("evds3", "TP.TUKFIY2025.GENEL", np.full(len(MONTHS), 2.0), MONTHS, metric="pct_change"))
    ready = _by_name(dashboard("otomotiv"))["kart_arac_reel_yoy"]
    assert ready["value"] == pytest.approx((1 / 1.02**12 - 1) * 100)  # flat nominal spending, 2 % monthly inflation


def test_short_history_is_named(dashboard, store):
    store.write(_rows("evds3", "TP.UR.S08", [100.0, 101.0], MONTHS[-2:]))
    feature = _by_name(dashboard("otomotiv"))["osd_binek_uretim_yoy"]
    assert feature["value"] is None and feature["reason"] == "history"


def test_market_share_uses_stored_entities_over_twelve_months(dashboard, store):
    first = np.r_[np.full(len(MONTHS) - 12, 20.0), np.full(12, 30.0)]
    for entity, name, values in [("A", "TOYOTA", first), ("B", "BMW", 100 - first), ("", None, np.full(len(MONTHS), 100.0))]:
        store.write(_rows("odmd", "ODMD.TOPLAM", values, MONTHS, entity=entity, name=name))
    share = dashboard("otomotiv")["market_share"]
    assert share["basis"] == "ttm" and share["noun"] == "marka" and share["last"] == "2026-10-31"
    assert [(r["name"], round(r["share"], 6), round(r["change_pp"], 6)) for r in share["rows"]] == [
        ("BMW", 70.0, -10.0),
        ("Toyota", 30.0, 10.0),
    ]


def test_market_share_needs_a_full_window(dashboard, store):
    store.write(_rows("odmd", "ODMD.TOPLAM", [5.0] * 6, MONTHS[-6:], entity="A", name="TOYOTA"))
    assert dashboard("otomotiv")["market_share"] is None


def test_unknown_sector_is_refused(dashboard):
    with pytest.raises(DomainError):
        dashboard("yok_boyle_sektor")


@pytest.mark.parametrize(
    ("last", "freq", "lag", "expected"),
    [
        (date(2026, 10, 31), "M", 3, True),  # October is the newest month that can be published
        (date(2026, 8, 31), "M", 3, False),
        (date(2026, 6, 30), "Q", 99, True),  # a slow publisher stays current for long
        (date(2025, 12, 31), "Q", 45, False),
        (date(2026, 11, 27), "D", 0, True),
        (date(2026, 10, 30), "D", 0, False),
    ],
)
def test_freshness(last, freq, lag, expected):
    assert is_current(last, freq, lag, TODAY) is expected
