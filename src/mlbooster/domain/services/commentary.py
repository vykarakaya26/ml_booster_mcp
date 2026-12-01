"""Plain-language readings of computed figures, the way an analyst would note them next to a chart or a matrix.

Every sentence restates a figure that was measured or calculated; nothing is forecast and no cause is claimed. The text
is Turkish (user facing); a suffix is never attached to a series or company name, a fixed noun carries it. No I/O.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping

import numpy as np
import pandas as pd

from mlbooster.domain.numfmt import tr_num
from mlbooster.domain.services.feature_engineering import lineage
from mlbooster.domain.services.relations import RECENT_ROWS, Relations

MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
LOG, PCT, LEVEL = "log", "pct", "level"  # how a value is written: log change, percent, plain number
FAR_Z, NEAR_Z = 1.0, 0.5
STREAK = 3
EXTREME_MONTHS = 24
CHANGED_GAP, NONLINEAR_GAP, RANK_GAP = 0.2, 0.2, 0.1
VIF_HIGH, VIF_WATCH = 10, 5
LOADING = 0.6


def month_name(day: pd.Timestamp) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


def _when(valid: pd.Series) -> str:
    """The last observation's period: a month name on a monthly series, otherwise the date."""
    day = valid.index[-1]
    return month_name(day) if valid.index.is_month_end.all() else f"{day:%d.%m.%Y}"


def _signed(value: float, digits: int) -> str:
    text = tr_num(abs(value), f",.{digits}f")
    if float(text.replace(".", "").replace(",", ".")) == 0:
        return text
    return ("+" if value > 0 else "−") + text


def show(value: float, kind: str) -> str:
    if kind == LOG:
        text = _signed(value * 100, 2 if abs(value) < 0.01 else 1)  # daily changes are small
        return f"{text[0]}%{text[1:]}" if text[0] in "+−" else f"%{text}"
    if kind == PCT:
        return ("−" if value < 0 and round(value, 2) != 0 else "") + "%" + tr_num(abs(value), ",.2f")
    digits = 0 if abs(value) >= 1000 else 2 if abs(value) >= 1 else 4
    return ("−" if value < 0 else "") + tr_num(abs(value), f",.{digits}f")


def change(delta: float, kind: str) -> str:
    if kind == LOG:
        return f"{_signed(delta * 100, 1)} puan"
    if kind == PCT:
        return f"{_signed(delta, 2)} puan"
    return _signed(delta, 0 if abs(delta) >= 1000 else 2 if abs(delta) >= 1 else 4)


def _names(items: list[str], limit: int = 3) -> str:
    head = ", ".join(items[:limit])
    return head if len(items) <= limit else f"{head} ve {len(items) - limit} feature daha"


def _z(valid: pd.Series) -> float:
    std = valid.std()
    return 0.0 if not std or math.isnan(std) else float((valid.iloc[-1] - valid.mean()) / std)


def _position(z: float) -> str:
    if abs(z) <= NEAR_Z:
        return "ortalamaya yakın"
    side = "üzerinde" if z > 0 else "altında"
    return f"ortalamanın belirgin {side}" if abs(z) > FAR_Z else f"ortalamanın {side}"


def _streak(values: np.ndarray) -> int:
    """Length of the unbroken rise (positive) or fall (negative) that ends at the last value."""
    steps = np.sign(np.diff(values))
    if not len(steps) or steps[-1] == 0:
        return 0
    run = 0
    for step in steps[::-1]:
        if step != steps[-1]:
            break
        run += 1
    return int(run * steps[-1])


def _extreme(valid: pd.Series) -> str | None:
    window = valid[valid.index > valid.index[-1] - pd.DateOffset(months=EXTREME_MONTHS)]
    if len(window) < 6 or window.nunique() < 2 or valid.index[0] > window.index[0]:
        return None
    if valid.iloc[-1] >= window.max():
        return f"Son {EXTREME_MONTHS} ayın en yüksek değeri."
    if valid.iloc[-1] <= window.min():
        return f"Son {EXTREME_MONTHS} ayın en düşük değeri."
    return None


def headline(values: pd.Series, kind: str) -> str:
    """The single most notable fact about the latest value."""
    valid = values.dropna()
    if len(valid) < 3:
        return "Yorum için yeterli gözlem yok."
    if text := _extreme(valid):
        return text
    streak = _streak(valid.to_numpy(dtype=float))
    if kind != LOG and abs(streak) >= STREAK:
        return f"{abs(streak)} dönemdir kesintisiz {'yükseliyor' if streak > 0 else 'düşüyor'}."
    return f"Son değer, gösterilen dönemde {_position(_z(valid))} (ortalama {show(valid.mean(), kind)})."


def read_series(values: pd.Series, kind: str) -> list[str]:
    valid = values.dropna()
    if len(valid) < 3:
        return ["Yorum için yeterli gözlem yok."]
    last, when = float(valid.iloc[-1]), valid.index[-1]
    out = [
        f"{_when(valid)} değeri {show(last, kind)}. {len(valid)} dönemin ortalaması {show(valid.mean(), kind)}; "
        f"son değer {_position(_z(valid))}."
    ]
    if len(valid) >= 12:
        below = round(float((valid.iloc[:-1] < last).mean()) * 100)
        out.append(f"Son değer, önceki dönemlerin %{below} kadarından yüksek.")
    if kind == LOG:
        year = valid[valid.index > when - pd.DateOffset(months=12)]
        out.append(
            f"Son 12 ayda ortalama dönemlik değişim {show(year.mean(), kind)}; düşüş görülen dönem sayısı {int((year < 0).sum())}."
        )
    else:
        parts = []
        for months, label in ((3, "3 ay öncesine göre"), (12, "bir yıl öncesine göre")):
            earlier = valid.asof(when - pd.DateOffset(months=months))
            if pd.notna(earlier):
                parts.append(f"{label} {change(last - float(earlier), kind)}")
        if parts:
            out.append("Değişim: " + ", ".join(parts) + ".")
    streak = _streak(valid.to_numpy(dtype=float))
    if kind != LOG and abs(streak) >= STREAK:
        out.append(f"{abs(streak)} dönemdir kesintisiz {'yükseliyor' if streak > 0 else 'düşüyor'}.")
    if text := _extreme(valid):
        out.append(text)
    return out


def read_calendar(values: pd.Series, kind: str) -> list[str]:
    """Reading of a year × month heatmap."""
    valid = values.dropna()
    if valid.empty:
        return []
    monthly = valid.groupby([valid.index.year, valid.index.month]).last()
    yearly = monthly.groupby(level=0).agg(["mean", "count"])
    full = yearly[yearly["count"] >= 6]["mean"]
    out = []
    if len(full) >= 2:
        out.append(
            f"En yüksek yıl ortalaması {full.idxmax()} yılında ({show(full.max(), kind)}), "
            f"en düşük {full.idxmin()} yılında ({show(full.min(), kind)})."
        )
    when = valid.index[-1]
    current, previous = when.year, when.year - 1
    if current in yearly.index and previous in yearly.index:
        out.append(
            f"{current} yılında şimdiye kadarki ortalama {show(yearly.loc[current, 'mean'], kind)}; "
            f"{previous} yılının ortalaması {show(yearly.loc[previous, 'mean'], kind)}."
        )
    if (previous, when.month) in monthly.index:
        before, now = float(monthly.loc[(previous, when.month)]), float(monthly.loc[(current, when.month)])
        out.append(
            f"{month_name(when)} değeri {show(now, kind)}; bir yıl önce aynı ayda {show(before, kind)} ({change(now - before, kind)})."
        )
    return out


def read_heat(series: Mapping[str, pd.Series]) -> dict[str, list[str]]:
    """Reading of a features × months heatmap where every row is coloured against its own mean: what stands out in the
    latest observations ("now") and across the months shown ("pattern")."""
    frame = pd.DataFrame({name: s.dropna() for name, s in series.items() if s.notna().sum() >= 6})
    if frame.empty:
        return {"now": [], "pattern": []}
    frame = frame.resample("ME").last()
    z = (frame - frame.mean()) / frame.std().replace(0, np.nan)
    latest = pd.Series({name: z[name].dropna().iloc[-1] for name in z if z[name].notna().any()})
    above = list(latest[latest > FAR_Z].sort_values(ascending=False).index)
    below = list(latest[latest < -FAR_Z].sort_values().index)
    out = []
    if above:
        out.append(f"Son gözleminde kendi ortalamasının belirgin üzerinde olan: {_names(above)}.")
    if below:
        out.append(f"Son gözleminde kendi ortalamasının belirgin altında olan: {_names(below)}.")
    if not above and not below:
        out.append("Son gözlemde hiçbir feature kendi ortalamasından belirgin sapmıyor.")
    pattern = []
    far = (z.abs() > FAR_Z).sum(axis=1)
    if far.max() >= 2:
        month = far[far == far.max()].index[-1]
        pattern.append(f"En çok feature'ın aynı anda saptığı ay {month_name(month)} ({int(far.max())} / {z.shape[1]}).")
    pattern.append("Sapma, feature'ın yalnızca gösterilen aylardaki ortalamasına ve standart sapmasına göre ölçülür.")
    return {"now": out, "pattern": pattern}


def read_panel(panel: pd.DataFrame, names: Mapping[str, str], kinds: Mapping[str, str]) -> dict:
    series = {c: read_series(panel[c], kinds[c]) for c in panel.columns}
    scores = {c: _z(panel[c].dropna()) for c in panel.columns if panel[c].notna().sum() >= 3}
    far = sorted((c for c, z in scores.items() if abs(z) > FAR_Z), key=lambda c: -abs(scores[c]))
    table = []
    if far:
        listed = [f"{names[c]} (z = {_signed(scores[c], 1)})" for c in far]
        table.append(f"Güncel değeri dönem ortalamasından en uzak seriler: {_names(listed)}.")
    else:
        table.append("Güncel değerlerin tamamı dönem ortalamasına bir standart sapmadan yakın.")
    gaps = [c for c in panel.columns if panel[c].dropna().size and panel[c].loc[panel[c].first_valid_index() : panel[c].last_valid_index()].isna().any()]
    table.append(
        f"İçinde eksik değer olan seri sayısı: {len(gaps)} ({_names([names[c] for c in gaps])})." if gaps
        else "Serilerin gözlem aldığı dönemlerde eksik değer yok."
    )  # fmt: skip
    return {"series": series, "table": table, "calendar": {c: read_calendar(panel[c], kinds[c]) for c in panel.columns}}


def read_market_share(share: Mapping) -> list[str]:
    rows, noun = share["rows"], share["noun"]
    if not rows:
        return []
    first = rows[0]
    out = [f"İlk sırada {first['name']}: %{tr_num(first['share'])}."]
    if len(rows) > 1:
        out[0] += f" İkinci sıradaki {rows[1]['name']} ile arasındaki fark {tr_num(first['share'] - rows[1]['share'])} puan."
        out.append(f"İlk {len(rows)} {noun} toplam %{tr_num(sum(r['share'] for r in rows))} pay alıyor.")
    moved = [r for r in rows if r["change_pp"] is not None]
    if moved:
        up, down = max(moved, key=lambda r: r["change_pp"]), min(moved, key=lambda r: r["change_pp"])
        parts = []
        if up["change_pp"] > 0.05:
            parts.append(f"en çok artış {up['name']} ({_signed(up['change_pp'], 1)} puan)")
        if down["change_pp"] < -0.05:
            parts.append(f"en çok düşüş {down['name']} ({_signed(down['change_pp'], 1)} puan)")
        out.append(f"Bir yılda, ilk {len(rows)} içinde " + ", ".join(parts) + "." if parts else "Bir yılda payı belirgin değişen yok.")
    return out


# --- relations -----------------------------------------------------------------------------------------------------


def _r(value: float) -> str:
    return "0,00" if abs(value) < 0.005 else ("−" if value < 0 else "") + tr_num(abs(value), ".2f")


def strength(r: float) -> str:
    size = abs(r)
    return "güçlü" if size >= 0.7 else "orta düzeyde" if size >= 0.4 else "zayıf" if size >= 0.2 else "yok denecek kadar zayıf"


def _direction(r: float) -> str:
    return "aynı yönlü" if r >= 0 else "ters yönlü"


def read_relations(r: Relations, names: Mapping[str, str]) -> dict:
    labels = [names[f] for f in r.features]
    size = len(labels)
    threshold = 1.96 / math.sqrt(r.rows)  # rough 95 % band for a correlation of unrelated series
    pairs = [(i, j) for i in range(size) for j in range(i + 1, size)]

    def pair(i: int, j: int) -> str:
        return f"{labels[i]} ve {labels[j]}"

    def listed(chosen, matrix) -> str:
        return "; ".join(f"{pair(i, j)} ({_r(matrix[i, j])})" for i, j in chosen[:3])

    measures: dict[str, list[str]] = {}
    ranked = sorted(pairs, key=lambda p: -abs(r.pearson[p]))
    strong = [p for p in pairs if abs(r.pearson[p]) >= 0.7]
    noticeable = [p for p in pairs if abs(r.pearson[p]) > threshold]
    measures["pearson"] = [
        f"{len(pairs)} çiftin {len(strong)} tanesinde güçlü (|r| ≥ 0,70) doğrusal korelasyon var; "
        f"{len(noticeable)} tanesi yaklaşık anlamlılık eşiğinin (|r| > {_r(threshold)}) üzerinde.",
        f"En yüksek mutlak korelasyonlar: {listed(ranked, r.pearson)}.",
    ]
    negative = [p for p in ranked if r.pearson[p] < -threshold]
    if negative:
        measures["pearson"].append(f"Ters yönlü hareket eden başlıca çiftler: {listed(negative, r.pearson)}.")
    rank_gap = sorted((p for p in pairs if abs(r.spearman[p] - r.pearson[p]) >= RANK_GAP), key=lambda p: -abs(r.spearman[p] - r.pearson[p]))
    measures["spearman"] = (
        [f"Sıra korelasyonu Pearson değerinden en az {_r(RANK_GAP)} ayrılan çift sayısı: {len(rank_gap)}. Başlıcaları: "
         + "; ".join(f"{pair(*p)} (Pearson {_r(r.pearson[p])}, Spearman {_r(r.spearman[p])})" for p in rank_gap[:3]) + ".",
         "Bu fark, outlier'ların ya da doğrusal olmayan bir biçimin ilişkiyi etkilediğini gösterir. Saçılım grafiğine bakın."]
        if rank_gap else ["Spearman ve Pearson birbirine yakın: korelasyonlar outlier'lardan belirgin etkilenmiyor."]
    )  # fmt: skip
    curved = sorted((p for p in pairs if r.distance[p] - abs(r.pearson[p]) >= NONLINEAR_GAP), key=lambda p: -(r.distance[p] - abs(r.pearson[p])))
    measures["distance"] = (
        [f"Pearson'ın göremediği bağımlılık adayı: {len(curved)} çift. Başlıcaları: {listed(curved, r.distance)}.",
         "Bu çiftlerde dönüşüm (log, kare, eşik) denemeden feature elemeyin."]
        if curved else ["Mesafe korelasyonu Pearson ile uyumlu: belirgin doğrusal olmayan bağımlılık görünmüyor."]
    )  # fmt: skip
    hidden = [p for p in ranked if abs(r.pearson[p]) >= 0.4 and abs(r.partial[p]) < abs(r.pearson[p]) / 2]
    direct = sorted(pairs, key=lambda p: -abs(r.partial[p]))
    measures["partial"] = [f"Diğer feature'lar sabit tutulduğunda en güçlü kalan korelasyonlar: {listed(direct, r.partial)}."]
    if hidden:
        measures["partial"].append(
            f"Kısmi korelasyonda yarıdan fazlası kaybolan çiftler: {listed(hidden, r.partial)}. Bu çiftlerde ortak etkenlerin payı büyük."
        )
    known = [p for p in pairs if math.isfinite(r.recent[p])]
    moved = sorted((p for p in known if abs(r.recent[p] - r.pearson[p]) >= CHANGED_GAP), key=lambda p: -abs(r.recent[p] - r.pearson[p]))
    flipped = [p for p in moved if r.recent[p] * r.pearson[p] < 0 and abs(r.recent[p]) > 0.2]
    measures["recent"] = (
        [f"Son {RECENT_ROWS} ayda bütün döneme göre en az {_r(CHANGED_GAP)} değişen çift sayısı: {len(moved)}. En büyük değişimler: "
         + "; ".join(f"{pair(*p)} ({_r(r.pearson[p])} → {_r(r.recent[p])})" for p in moved[:3]) + "."]
        if moved else [f"Korelasyonlar son {RECENT_ROWS} ayda bütün döneme benzer."]
    )  # fmt: skip
    if r.rows <= RECENT_ROWS:
        measures["recent"] = [f"Ortak dönem {r.rows} ay olduğu için bu görünüm bütün dönemle aynıdır."]
    elif flipped:
        measures["recent"].append(f"Yön değiştiren çiftler: {listed(flipped, r.recent)}.")
    measures["covariance"] = [
        "Kovaryans serilerin birimine bağlıdır; büyüklükleri farklı çiftler arasında karşılaştırmayın, bunun için korelasyonu kullanın.",
        f"Shrinkage katsayısı {_r(r.shrinkage)}: "
        + ("örneklem tahmini gürültülü, model girdisi olarak shrinkage uygulanmış matrisi tercih edin." if r.shrinkage >= 0.3
           else "örneklem tahmini görece kararlı."),
    ]  # fmt: skip

    readings = {}
    for i, j in pairs + [(i, i) for i in range(size)]:
        if i == j:
            readings[f"{i}-{j}"] = ["Bir feature'ın kendisiyle korelasyonu her zaman 1 olur. İki farklı feature seçin."]
            continue
        p, s, part, late, dist = (float(m[i, j]) for m in (r.pearson, r.spearman, r.partial, r.recent, r.distance))
        text = [
            f"Korelasyon {strength(p)} ve {_direction(p)} (r = {_r(p)}, {r.rows} ay)."
            if abs(p) > threshold else
            f"Doğrusal korelasyon yaklaşık anlamlılık eşiğinin altında (r = {_r(p)}, eşik {_r(threshold)})."
        ]  # fmt: skip
        if dist - abs(p) >= NONLINEAR_GAP:
            text.append(f"Mesafe korelasyonu belirgin yüksek ({_r(dist)}): doğrusal olmayan bir bağımlılık olabilir.")
        if abs(s) <= abs(p) - RANK_GAP:
            text.append(f"Sıra korelasyonu daha düşük ({_r(s)}): korelasyonun bir bölümünü outlier niteliğindeki dönemler taşıyor.")
        elif abs(s) >= abs(p) + RANK_GAP:
            text.append(f"Sıra korelasyonu daha yüksek ({_r(s)}): bağımlılık tek yönlü ama doğrusal olmayabilir ya da outlier'lar zayıflatıyor.")
        if abs(p) >= 0.4:
            text.append(
                f"Diğer feature'lar sabit tutulduğunda korelasyon belirgin zayıflıyor ({_r(part)}): ortak etkenlerin payı var."
                if abs(part) < abs(p) / 2 else f"Diğer feature'lar sabit tutulduğunda korelasyon sürüyor ({_r(part)})."
            )  # fmt: skip
        if r.rows > RECENT_ROWS and math.isfinite(late) and abs(late - p) >= CHANGED_GAP:
            word = "yön değiştirdi" if late * p < 0 else "güçlendi" if abs(late) > abs(p) else "zayıfladı"
            text.append(f"Son {RECENT_ROWS} ayda korelasyon {word} ({_r(late)}).")
        readings[f"{i}-{j}"] = text

    vifs = [(labels[i], v) for i, v in enumerate(r.vif)]
    high = [name for name, v in vifs if v is None or v > VIF_HIGH]
    watch = [name for name, v in vifs if v is not None and VIF_WATCH < v <= VIF_HIGH]
    vif_text = []
    if high:
        vif_text.append(f"Diğerleriyle büyük ölçüde açıklanan feature'lar (VIF > {VIF_HIGH} ya da tam bağımlı): {_names(high)}. Birlikte kullanmayın.")
    if watch:
        vif_text.append(f"İzlenmesi gerekenler (VIF {VIF_WATCH} ile {VIF_HIGH} arasında): {_names(watch)}.")
    if not high and not watch:
        vif_text.append(f"Bütün VIF değerleri {VIF_WATCH} altında: çoklu doğrusal bağlantı sorunu görünmüyor.")

    pca = [
        f"İlk bileşen değişkenliğin %{tr_num(r.explained[0] * 100)} kadarını açıklıyor; %90 için {r.components_for_target} bileşen gerekiyor "
        f"({size} feature).",
        "Feature'ların bilgisi büyük ölçüde örtüşüyor; boyut azaltma düşünülebilir." if r.components_for_target <= max(1, size // 2)
        else "Feature'lar büyük ölçüde farklı bilgi taşıyor; boyut azaltmanın kazancı sınırlı olur.",
    ]  # fmt: skip
    loadings = []
    for k in range(r.loadings.shape[1]):
        members = sorted((i for i in range(size) if abs(r.loadings[i, k]) >= LOADING), key=lambda i: -abs(r.loadings[i, k]))
        if members:
            loadings.append(f"Bileşen {k + 1} ile en çok ilişkili: " + _names([f"{labels[i]} ({_r(r.loadings[i, k])})" for i in members]) + ".")
    loadings = loadings or [f"Hiçbir bileşende mutlak yükü {_r(LOADING)} üzerinde olan feature yok."]

    lags = {}
    for target, drivers in r.lags.items():
        def best(from_lag: int, drivers=drivers):
            found = [(abs(v), d, k, v) for d, values in drivers.items() for k, v in enumerate(values) if k >= from_lag and v is not None]
            return max(found) if found else None

        same, ahead = best(0), best(1)
        text = []
        if same and same[2] == 0 and same[0] > threshold:
            text.append(f"En güçlü korelasyon eş zamanlı: {names[same[1]]} (r = {_r(same[3])}). Eş zamanlı korelasyon öncü gösterge sayılmaz.")
        if ahead and ahead[0] > threshold:
            text.append(
                f"En güçlü gecikmeli korelasyon: {names[ahead[1]]}, {ahead[2]} ay önceki değeriyle (r = {_r(ahead[3])}). "
                "Çok sayıda gecikme tarandığı için bu değeri başka bir dönemde doğrulayın; neden sonuç ilişkisi göstermez."
            )
        else:
            text.append(f"1 ile 12 ay gecikmede yaklaşık anlamlılık eşiğini (|r| > {_r(threshold)}) aşan korelasyon yok.")
        lags[target] = text

    return {"measures": measures, "pairs": readings, "vif": vif_text, "pca": pca, "loadings": loadings, "lags": lags}


def read_features(result, target: str | None) -> list[str]:
    """Reading of generated features: how many there are, and what the screening against the target found."""
    families = Counter(s.family for s in result.specs)
    made = len(result.specs) - families["base"]
    out = [
        f"Panel değişkenlerinden {made} yeni feature üretildi; bunların {families['sector_recipe']} tanesi sektöre özel "
        "hesap, kalanı gecikme, hareketli pencere, momentum, takvim ve olay göstergesi."
    ]
    if not target:
        out.append("Modele hangilerinin katkı verebileceğini görmek için bir hedef seçin.")
        return out
    if not result.selected:
        out.append(
            "Hiçbir aday seçim eşiklerini geçmedi. Bu, ilişki olmadığını kanıtlamaz; daha uzun bir dönem seçerek yeniden deneyin."
        )
        return out
    specs = {s.name: s for s in result.specs}
    own = [n for n in result.selected if target in lineage(n, specs)]
    out.append(f"Eşikleri geçen feature sayısı: {len(result.selected)}. Hedefin kendi geçmişinden türeyen: {len(own)}.")
    if len(own) == len(result.selected):
        out.append("Seçilenlerin tamamı hedefin geçmişinden geliyor: diğer değişkenler bu dönemde ayrıca bir ilişki göstermedi.")
    else:
        out.append("Hedef dışındaki değişkenlerden gelenler, hedefin geçmişine eklenebilecek aday bilgilerdir.")
    out.append("Tarama bir ön elemedir: modelde katkıyı kendi doğrulama döneminizde ölçün.")
    return out
