"""The readings restate computed figures: no forecasts, no suffix on names, nothing said without enough data."""

import numpy as np
import pandas as pd

from mlbooster.domain.services.commentary import (
    LEVEL,
    LOG,
    PCT,
    change,
    headline,
    read_calendar,
    read_heat,
    read_market_share,
    read_panel,
    read_relations,
    read_series,
    show,
)
from mlbooster.domain.services.relations import relations

MONTHS = pd.date_range("2021-01-31", periods=60, freq="ME")


def _series(values):
    return pd.Series(values, index=MONTHS[: len(values)], dtype=float)


def test_values_are_written_in_turkish_notation():
    assert (show(0.016, LOG), show(-0.011, LOG), show(29.771, PCT), show(-4.09, PCT)) == ("+%1,6", "−%1,1", "%29,77", "−%4,09")
    assert (show(1234567, LEVEL), show(140.77, LEVEL), show(-2.5, LEVEL)) == ("1.234.567", "140,77", "−2,50")
    assert (change(-0.0001, LOG), change(1.5, PCT)) == ("0,0 puan", "+1,50 puan")


def test_series_reading_names_period_extreme_and_streak():
    text = " ".join(read_series(_series(np.arange(60)), LEVEL))
    assert "Aralık 2025 değeri 59,00" in text and "ortalamanın belirgin üzerinde" in text
    assert "3 ay öncesine göre +3,00" in text and "bir yıl öncesine göre +12,00" in text
    assert "59 dönemdir kesintisiz yükseliyor" in text and "Son 24 ayın en yüksek değeri" in text
    assert headline(_series(-np.arange(60)), LEVEL) == "Son 24 ayın en düşük değeri."
    assert read_series(_series([1.0, 2.0]), LEVEL) == ["Yorum için yeterli gözlem yok."]


def test_daily_series_is_dated_by_day():
    days = pd.bdate_range("2026-01-01", "2026-03-04")
    assert read_series(pd.Series(np.ones(len(days)), index=days), LEVEL)[0].startswith("04.03.2026 değeri")


def test_log_changes_are_summarised_over_a_year():
    values = np.tile([0.02, -0.01], 30)
    assert "düşüş görülen dönem sayısı 6" in " ".join(read_series(_series(values), LOG))


def test_calendar_compares_years_and_the_same_month():
    text = " ".join(read_calendar(_series(np.arange(60)), LEVEL))
    assert "En yüksek yıl ortalaması 2025 yılında" in text and "en düşük 2021 yılında" in text
    assert "bir yıl önce aynı ayda 47,00 (+12,00)" in text


def test_heat_and_panel_readings_point_at_the_outliers():
    quiet = np.r_[np.tile([1.0, 2.0], 29), 1.5, 1.5]
    jump = quiet.copy()
    jump[-1] = 20.0
    heat = read_heat({"Sakin": _series(quiet), "Sıçrayan": _series(jump)})
    assert heat["now"] == ["Son gözleminde kendi ortalamasının belirgin üzerinde olan: Sıçrayan."]
    panel = pd.DataFrame({"a": _series(quiet), "b": _series(jump)})
    reading = read_panel(panel, {"a": "Sakin", "b": "Sıçrayan"}, {"a": LEVEL, "b": LEVEL})
    assert "Sıçrayan (z = +" in reading["table"][0] and "Sakin" not in reading["table"][0]
    assert set(reading["series"]) == set(reading["calendar"]) == {"a", "b"}


def test_market_share_reading():
    rows = [{"name": "A", "share": 12.7, "change_pp": 2.6}, {"name": "B", "share": 8.5, "change_pp": -1.4}]
    text = " ".join(read_market_share({"rows": rows, "noun": "marka"}))
    assert "İlk sırada A: %12,7." in text and "fark 4,2 puan" in text and "İlk 2 marka toplam %21,2" in text
    assert "en çok artış A (+2,6 puan), en çok düşüş B (−1,4 puan)" in text


def test_relation_readings_cover_every_view_and_pair():
    rng = np.random.default_rng(5)
    a = rng.normal(size=60)
    lead = np.r_[rng.normal(size=2), a[:-2]]
    panel = pd.DataFrame(
        {"a": a, "twin": a + 0.1 * rng.normal(size=60), "curve": a**2, "late": lead + 0.1 * rng.normal(size=60)}, index=MONTHS
    )
    result = relations(panel, make_stationary=False)
    names = {"a": "Alfa", "twin": "İkiz", "curve": "Eğri", "late": "Geciken"}
    text = read_relations(result, names)
    assert set(text["measures"]) == {"pearson", "spearman", "distance", "partial", "recent", "covariance"}
    assert len(text["pairs"]) == 4 * 5 // 2 and set(text["lags"]) == set(result.features)
    i, j = sorted((result.features.index("a"), result.features.index("twin")))
    assert text["pairs"][f"{i}-{j}"][0].startswith("Korelasyon güçlü ve aynı yönlü")
    assert "Alfa, 2 ay önceki değeriyle" in " ".join(text["lags"]["late"])
    assert "Alfa" in " ".join(text["vif"]) and "Eğri" in " ".join(text["measures"]["distance"])
    everything = str(text)
    assert not any(word in everything.lower() for word in ("tahmin edilir", "artacak", "düşecek"))
