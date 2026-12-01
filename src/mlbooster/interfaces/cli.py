"""mlbooster CLI (typer). Calls only the use cases obtained from the composition root.

Help and output text is user-facing and therefore written in Turkish."""

from __future__ import annotations

import json
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from mlbooster.application.dto import FetchRequest
from mlbooster.application.errors import ResearchUnavailable
from mlbooster.application.use_cases.panel import DEFAULT_START
from mlbooster.bootstrap import Container, build_container
from mlbooster.domain.errors import DomainError
from mlbooster.domain.model import HealthStatus
from mlbooster.domain.numfmt import tr_num
from mlbooster.domain.services.feature_engineering import FeatureConfig
from mlbooster.domain.services.market_share import ShareConfig
from mlbooster.domain.services.preprocessing import PrepConfig
from mlbooster.interfaces.presenters import (
    BASIS_LABELS,
    HHI_CLASS_LABELS,
    SEVERITY_LABELS,
    TREND_LABELS,
    brand_features_dict,
    evidence_lines,
    features_dict,
    group_lines,
    mirror_lines,
    prep_dict,
    quality_dict,
    search_lines,
    sector_map_dict,
    sector_map_markdown,
)

app = typer.Typer(help="ML Booster Map: veri kaynaklarını makine öğrenmesi modelleri ve sektörel analizler için hazırlar", no_args_is_help=True)
catalog_app = typer.Typer(help="Kaynak kataloğu", no_args_is_help=True)
map_app = typer.Typer(help="Sektör → kaynak haritası", no_args_is_help=True)
evidence_app = typer.Typer(help="Yayımlanmış pazar payı bulguları (derlenmiş; hesaplanmış pay değildir)", no_args_is_help=True)
app.add_typer(catalog_app, name="catalog")
app.add_typer(map_app, name="map")
mirror_app = typer.Typer(help="Google Trends tablolarının isteğe bağlı yerel kopyası", no_args_is_help=True)
app.add_typer(mirror_app, name="trends-mirror")
app.add_typer(evidence_app, name="evidence")
skills_app = typer.Typer(help="Analiz skill'lerini yapay zekâ araçlarına kurma", no_args_is_help=True)
app.add_typer(skills_app, name="skills")


@cache
def container() -> Container:
    return build_container()


def _date(value: str | None) -> date | None:
    if value is None:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise typer.BadParameter(f"Tarih YYYY-AA veya YYYY-AA-GG biçiminde olmalıdır: {value}")


def _period_end(value: str | None) -> date | None:
    """Period bounds given as `YYYY-MM` are read as the last day of the month (e.g. 2022-12 → 2022-12-31)."""
    if value is None:
        return None
    parsed = _date(value)
    if len(value.strip()) == 7:
        return (pd.Timestamp(parsed) + pd.offsets.MonthEnd(0)).date()
    return parsed


def _fail(exc: Exception) -> None:
    typer.secho(f"Hata: {exc}", fg=typer.colors.RED, err=True)
    raise typer.Exit(1)


@catalog_app.command("list")
def catalog_list(sector: Annotated[str | None, typer.Option(help="Sektör kimliği (ör. bankacilik)")] = None):
    """Katalogdaki kaynakları listeler."""
    try:
        sources = container().list_sources(sector)
    except DomainError as exc:
        _fail(exc)
    ready = container().ready_providers()
    for s in sources:
        mark = "✓" if s.provider in ready else "—"
        typer.echo(f"{mark} {s.id:<8} {s.access.value:<14} {s.verification.value:<10} {s.name}")


@catalog_app.command("sectors")
def catalog_sectors():
    """Tanımlı sektörleri listeler."""
    for s in container().list_sectors():
        typer.echo(f"{s.id:<12} {s.name}")


@catalog_app.command("series")
def catalog_series(
    source: Annotated[str, typer.Option(help="Kaynak id")] = "evds3",
    datagroup: Annotated[str | None, typer.Option(help="EVDS veri grubu kodu (ör. bie_dkdovizgn)")] = None,
):
    """Serileri listeler. Veri grubu kodu verirseniz liste kaynaktan canlı çekilir; vermezseniz katalogdaki örnek seriler
    gösterilir."""
    try:
        df = container().discover_series(source, datagroup)
    except DomainError as exc:
        _fail(exc)
    typer.echo(df.to_string(index=False))


@map_app.command("show")
def map_show(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    format: Annotated[str, typer.Option(help="markdown | json")] = "markdown",
):
    """Bir sektörün veri kaynağı haritasını gösterir."""
    try:
        m = container().sector_map(sector)
    except DomainError as exc:
        _fail(exc)
    typer.echo(json.dumps(sector_map_dict(m), ensure_ascii=False, indent=2) if format == "json" else sector_map_markdown(m))


@app.command()
def fetch(
    series: Annotated[list[str], typer.Option(help="Seri kodu (birden fazla verilebilir)")],
    source: Annotated[str, typer.Option(help="Kaynak id")] = "evds3",
    start: Annotated[
        str | None,
        typer.Option(help="Başlangıç, YYYY-AA[-GG]. Verilmezse EPİAŞ için son 5 yıl, diğer kaynaklar için 2010-01 kullanılır"),
    ] = None,
    end: Annotated[str | None, typer.Option(help="YYYY-AA[-GG], varsayılan bugün")] = None,
    freq: Annotated[str | None, typer.Option(help="D,B,W,SM,M,Q,S,A")] = None,
    agg: Annotated[str | None, typer.Option(help="avg,min,max,first,last,sum")] = None,
    formula: Annotated[int, typer.Option(help="0 düzey, 1 yüzde değişim, 3 yıllık yüzde değişim, ...")] = 0,
    refresh: Annotated[bool, typer.Option(help="Yerel depoyu yok sayıp bütün aralığı kaynaktan yeniden çek")] = False,
):
    """Serileri çeker, yerel depoya yazar ve özetini gösterir. EPİAŞ gibi artımlı kaynaklarda depodaki dönemler yeniden
    çekilmez; yalnızca eksik geçmiş ve son günler istenir. İstekler, kaynağın izin verdiği tarih aralıklarına bölünür."""
    try:
        fetcher = container().fetch_series
        first = _date(start) if start else fetcher.default_start(source, DEFAULT_START)
        request = FetchRequest.create(source, series, first, _date(end), freq, agg, formula)
        summary = fetcher.summarize(request, max_rows=0, refresh=refresh)
    except DomainError as exc:
        _fail(exc)
    if summary.fetched:
        typer.echo("Kaynaktan çekilen dönem: " + ", ".join(f"{a} → {b}" for a, b in summary.fetched))
    else:
        typer.echo("Yerel depo güncel; kaynağa istek gönderilmedi.")
    if not summary.rows:
        typer.echo("Kaynaktan gözlem gelmedi.")
        return
    for row in summary.by_series:
        typer.echo(f"{row['series_id']:<20} {row['metric']:<12} {row['freq']:<3} {row['count']:>6}  {row['min']} → {row['max']}")
    typer.echo(summary.attribution)


@app.command("build-panel")
def build_panel(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    out: Annotated[Path | None, typer.Option(help="Ek olarak bu .parquet / .csv yoluna da yaz")] = None,
    start: Annotated[str, typer.Option(help="YYYY-AA[-GG]")] = DEFAULT_START.isoformat(),
    end: Annotated[str | None, typer.Option(help="YYYY-AA[-GG]")] = None,
    refresh: Annotated[bool, typer.Option(help="Yerel önbelleği yok sayıp veriyi yeniden çek")] = False,
    freq: Annotated[str, typer.Option(help="Panel frekansı: M (aylık), W (haftalık, Cuma), B (iş günü)")] = "M",
    raw: Annotated[str, typer.Option(help="Ham seriler: none, features (feature'ların serileri), all (sektör kaynaklarının bütün serileri)")] = "none",
):
    """Sektörün feature'larından point-in-time bir panel üretir (aylık, haftalık ya da iş günü)."""
    try:
        if out is not None:
            container().export_table.check(out)
        result = container().build_panel(sector, _date(start), _date(end), refresh, freq=freq, raw=raw)
        for name, reason in result.skipped.items():
            typer.secho(f"atlandı  {name}: {reason}", fg=typer.colors.YELLOW)
        if result.panel.empty:
            _fail(RuntimeError("Panel boş; atlanan feature'ları inceleyin."))
        location = result.location
        if out is not None:
            location = container().export_table(result.panel, out)
    except (DomainError, ValueError) as exc:
        _fail(exc)
    unit = {"M": "ay", "W": "hafta", "B": "iş günü"}.get(freq, "dönem")
    series = f" + {len(result.raw)} ham seri" if result.raw else ""
    typer.echo(f"{result.panel.shape[0]} {unit} × {result.panel.shape[1] - len(result.raw)} feature{series} → {location}")


@app.command()
def health(source: Annotated[str | None, typer.Option(help="Tek kaynak")] = None):
    """Bağlantı testi: her veri sağlayıcının kontrol serilerinden son gözlemleri çeker."""
    try:
        results = container().health(source)
    except DomainError as exc:
        _fail(exc)
    colors = {HealthStatus.OK: typer.colors.GREEN, HealthStatus.FAIL: typer.colors.RED, HealthStatus.SKIPPED: typer.colors.YELLOW}
    for r in results:
        typer.secho(f"{r.status.value:<8} {r.source_id:<8} {r.detail}", fg=colors[r.status])
    upd = container().check_updates()
    if upd["update_available"]:
        typer.secho(f"güncelleme v{upd['current']} → v{upd['latest']}: {upd['how']}", fg=typer.colors.CYAN)
    if any(r.status is HealthStatus.FAIL for r in results):
        raise typer.Exit(1)


def _write_json(data: dict, path: Path | None) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if path is None:
        typer.echo(text)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        typer.echo(f"JSON → {path}", err=True)


@catalog_app.command("search")
def catalog_search(
    text: Annotated[str, typer.Argument(help="Aranacak kelimeler (ör. 'kredi faiz')")],
    source: Annotated[str, typer.Option(help="Kaynak id")] = "evds3",
    limit: Annotated[int, typer.Option(help="En fazla sonuç sayısı")] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Çıktıyı JSON olarak ver")] = False,
):
    """Kaynakta veri grubu arar. Türkçe karakter ve büyük-küçük harf farkı önemsenmez."""
    try:
        df = container().search_series(text, source, limit)
    except DomainError as exc:
        _fail(exc)
    if as_json:
        typer.echo(df.to_json(orient="records", force_ascii=False, indent=2))
    elif df.empty:
        typer.echo("Sonuç yok.")
    else:
        for r in df.itertuples():
            tag = " [arşiv]" if r.archived else ""
            typer.echo(f"{r.datagroup:<24} {str(r.freq or ''):<3} {str(r.start or ''):>10} → {str(r.end or ''):<10} {r.name}{tag}")


@catalog_app.command("set-feature")
def catalog_set_feature(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    feature: Annotated[str, typer.Option(help="Feature adı (map show çıktısında görünen)")],
    series: Annotated[str, typer.Option(help="Seri kodu (canlı doğrulanır)")],
    name: Annotated[str | None, typer.Option(help="Seri açıklaması")] = None,
    kind: Annotated[str, typer.Option(help="level | flow")] = "level",
    lag: Annotated[int | None, typer.Option(help="Yayın gecikmesi (gün); verilmezse frekansa göre varsayılan değer kullanılır")] = None,
    datagroup: Annotated[str | None, typer.Option(help="Veri grubu kodu")] = None,
    create: Annotated[bool, typer.Option("--create", help="Feature sektörde yoksa yeni feature olarak ekle")] = False,
    transform: Annotated[str, typer.Option(help="--create ile: level | diff | log_diff | yoy_pct")] = "level",
    agg: Annotated[str | None, typer.Option(help="--create ile, yüksek frekanslı seriler için: avg | last | sum")] = None,
):
    """Bir feature'a seri kodu bağlar; --create ile yeni feature ekler. Değişiklik ~/.mlbooster/catalog/overrides.yaml
    dosyasına yazılır."""
    try:
        b = container().set_feature_series(
            sector, feature, series, name, kind, lag, datagroup, create=create, transform=transform, agg=agg
        )
    except DomainError as exc:
        _fail(exc)
    typer.echo(
        f"{b.sector_id}.{b.feature} ← {b.seed.code} (frekans {b.seed.freq.value}, yayın gecikmesi {b.seed.publication_lag_days} gün, "
        f"son gözlem {b.last_observation}) → {b.location}"
    )


@app.command()
def audit(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    start: Annotated[str, typer.Option(help="YYYY-AA[-GG]")] = DEFAULT_START.isoformat(),
    end: Annotated[str | None, typer.Option(help="YYYY-AA[-GG]")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="JSON raporu bu dosyaya yaz")] = None,
):
    """Sektör panelinin veri kalitesini denetler: güncellenmeyen seriler, eksik gözlemler, outlier'lar, yapısal kırılmalar
    ve yüksek korelasyon."""
    try:
        report, result = container().audit_panel(sector, _date(start), _date(end))
    except DomainError as exc:
        _fail(exc)
    data = quality_dict(report, result.skipped)
    if json_out is not None:
        _write_json(data, json_out)
    counts = report.counts
    typer.echo(f"{report.months} ay × {len(report.series)} feature — kritik {counts['high']}, uyarı {counts['medium']}, bilgi {counts['info']}")
    colors = {"high": typer.colors.RED, "medium": typer.colors.YELLOW, "info": typer.colors.BLUE}
    for i in report.issues:
        label = SEVERITY_LABELS.get(i.severity.value, i.severity.value)
        typer.secho(f"{label:<7} {i.feature:<28} {i.message}", fg=colors[i.severity.value])


def _prep_config(target, train_end, model, outliers, power, scaling, difference, max_gap) -> PrepConfig:
    return PrepConfig(target=target, train_end=_period_end(train_end), model_family=model, outliers=outliers, power=power,
                      scaling=scaling, difference=difference, max_gap=max_gap)  # fmt: skip


@app.command()
def prep(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    target: Annotated[str | None, typer.Option(help="Hedef sütun. Yalnızca eksik değerleri doldurulur, dağılımı değiştirilmez")] = None,
    train_end: Annotated[str | None, typer.Option(help="Eğitim penceresinin son ayı (YYYY-AA); parametreler yalnızca bu pencereden tahmin edilir")] = None,
    model: Annotated[str, typer.Option(help="Hedeflenen model ailesi: linear | tree | neural")] = "linear",
    outliers: Annotated[str, typer.Option(help="auto | flag | winsorize | none")] = "auto",
    power: Annotated[str, typer.Option(help="auto | yeo_johnson | log | none")] = "auto",
    scaling: Annotated[str, typer.Option(help="auto | standard | robust | none")] = "auto",
    difference: Annotated[str, typer.Option(help="auto (unit root varsa fark al) | none")] = "auto",
    max_gap: Annotated[int, typer.Option(help="Forward-fill ile doldurulacak en uzun boşluk (dönem)")] = 2,
    start: Annotated[str, typer.Option(help="YYYY-AA[-GG]")] = DEFAULT_START.isoformat(),
    end: Annotated[str | None, typer.Option(help="YYYY-AA[-GG]")] = None,
    out: Annotated[Path | None, typer.Option(help="Ön işlenmiş paneli bu .csv / .parquet yoluna yaz")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="Profil ve planı bu JSON dosyasına yaz")] = None,
):
    """Dağılıma dayalı ön işleme yapar: her feature'ın profilini çıkarır, işlem planını kurar ve planı leakage olmadan
    uygular."""
    try:
        config = _prep_config(target, train_end, model, outliers, power, scaling, difference, max_gap)
        if out is not None:
            container().export_table.check(out)
        result, panel = container().prepare_panel(sector, config, _date(start), _date(end))
        location = container().export_table(result.panel, out) if out is not None else None
    except (DomainError, ValueError) as exc:
        _fail(exc)
    data = prep_dict(result, sector, panel.skipped)
    if json_out is not None:
        _write_json(data, json_out)
    for note in result.notes:
        typer.secho(note, fg=typer.colors.YELLOW)
    for col in data["columns"]:
        steps = " → ".join(s["step"] for s in col["steps"]) or "değişiklik yok"
        typer.echo(f"{col['feature']:<30} {col['before']['center_scale']:<24} {steps}")
    if location:
        typer.echo(f"Ön işlenmiş panel → {location}")


@app.command()
def features(
    sector: Annotated[str, typer.Option(help="Sektör kimliği")],
    target: Annotated[str | None, typer.Option(help="Hedef sütun. Verilirse feature'lar, hedefin h dönem sonraki değerine göre taranır ve seçilir")] = None,
    horizon: Annotated[int, typer.Option(help="Hedefin kaç ay sonrasına göre taranacağı (horizon)")] = 1,
    train_end: Annotated[str | None, typer.Option(help="Eğitim penceresinin son ayı (YYYY-AA)")] = None,
    label: Annotated[str, typer.Option(help="Tarama etiketi: auto | level | change")] = "auto",
    max_features: Annotated[int | None, typer.Option(help="Seçilecek en fazla feature sayısı (varsayılan: eğitim gözlemi / 10)")] = None,
    prep: Annotated[bool, typer.Option("--prep/--no-prep", help="Önce dağılıma dayalı ön işleme uygula")] = True,
    model: Annotated[str, typer.Option(help="Ön işleme için model ailesi: linear | tree | neural")] = "linear",
    start: Annotated[str, typer.Option(help="YYYY-AA[-GG]")] = DEFAULT_START.isoformat(),
    end: Annotated[str | None, typer.Option(help="YYYY-AA[-GG]")] = None,
    out: Annotated[Path | None, typer.Option(help="Bütün feature matrisini bu .csv / .parquet yoluna yaz")] = None,
    selected_out: Annotated[Path | None, typer.Option("--selected-out", help="Hedefi ve seçilen feature'ları bu .csv / .parquet yoluna yaz")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="Feature kataloğunu ve tarama sonuçlarını bu JSON dosyasına yaz")] = None,
):
    """Sektöre özgü feature'ları otomatik üretir (gecikme, hareketli istatistik, sektör tarifi, takvim, olay) ve leakage
    olmadan ön seçim yapar."""
    try:
        fcfg = FeatureConfig(target=target, horizon=horizon, train_end=_period_end(train_end), label=label, max_features=max_features)
        pcfg = _prep_config(target, train_end, model, "auto", "auto", "auto", "auto", 2) if prep else None
        if selected_out is not None and not target:
            raise typer.BadParameter("--selected-out için --target gerekir")
        for path in (out, selected_out):
            if path is not None:
                container().export_table.check(path)
        result, _, panel = container().engineer_features(sector, fcfg, pcfg, _date(start), _date(end))
        if out is not None:
            container().export_table(result.features, out)
        if selected_out is not None:
            cols = list(dict.fromkeys([target, *result.selected]))
            container().export_table(result.features[cols], selected_out)
    except (DomainError, ValueError) as exc:
        _fail(exc)
    data = features_dict(result, sector, skipped_panel=panel.skipped)
    if json_out is not None:
        _write_json(data, json_out)
    fam = ", ".join(f"{k} {v}" for k, v in data["families"].items())
    typer.echo(f"{data['n_features']} feature üretildi ({fam})")
    for name, reason in result.skipped.items():
        typer.secho(f"atlandı  {name}: {reason}", fg=typer.colors.YELLOW)
    if target:
        typer.echo(f"Etiket: {result.label} · {len(result.selected)} feature seçildi")
        for row in data["screening"][: max(len(result.selected), 5)]:
            mark = "✓" if row.get("selected") else " "
            r = row.get("r")
            typer.echo(f" {mark} {row['name']:<40} r={r:+.2f} q={row.get('q', float('nan')):.3f}  {row.get('reason') or ''}" if r is not None
                       else f"   {row['name']:<40} {row.get('reason') or ''}")  # fmt: skip


@app.command("market-share")
def market_share(
    input: Annotated[Path | None, typer.Option("--input", help="Pazar payı tablosu (.csv/.json): entity, date, value[, segment]")] = None,
    source: Annotated[str | None, typer.Option(help="--input yerine katalog kaynağı (ör. bddk); --series ile birlikte")] = None,
    series: Annotated[str | None, typer.Option(help="Şirket/grup kırılımlı katalog serisi (ör. BDDK.AKTIF, BDDK.KREDI)")] = None,
    refresh: Annotated[bool, typer.Option(help="--source ile: yerel önbelleği yok sayıp veriyi yeniden çek")] = False,
    focus: Annotated[str | None, typer.Option(help="İncelenen şirket (rakip seti bu şirkete göre çıkarılır)")] = None,
    measure: Annotated[str, typer.Option(help="value (tutar/adet) | share (yüzde pay)")] = "value",
    kind: Annotated[str | None, typer.Option(help="flow (satış, prim gibi dönemlik akım) | stock (abone, mevduat gibi stok); varsayılan flow, --source ile katalogdaki seri türü")] = None,
    unit: Annotated[str, typer.Option(help="Değer birimi (ör. adet, TL, abone)")] = "",
    total_entity: Annotated[str, typer.Option(help="Pazar toplamını taşıyan satırların şirket adı (TOTAL da kabul edilir)")] = "TOPLAM",
    basis: Annotated[str, typer.Option(help="auto | period (dönemlik) | ttm (son 12 ay toplamı)")] = "auto",
    trend_years: Annotated[int, typer.Option(help="Trend penceresi (yıl)")] = 3,
    top_n: Annotated[int, typer.Option(help="Grafikte ayrı gösterilecek şirket sayısı")] = 8,
    sector: Annotated[str | None, typer.Option(help="Sektör kimliği. Verilirse pazar büyümesi makro panelle ilişkilendirilir")] = None,
    start: Annotated[str, typer.Option(help="Makro panel ve --source verisinin başlangıcı, YYYY-AA[-GG]")] = DEFAULT_START.isoformat(),
    end: Annotated[str | None, typer.Option(help="--source ile: bitiş, YYYY-AA[-GG], varsayılan bugün")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="Analizi bu JSON dosyasına yaz")] = None,
):
    """Pazar payını analiz eder: paylar, yoğunlaşma (HHI, CR-k), şirketlerin pay hareketleri, rakip seti ve segment bazında
    shift-share ayrıştırması. Girdi olarak bir tablo (--input) ya da şirket kırılımlı bir katalog serisi (--source bddk
    --series BDDK.AKTIF) verin."""
    if (input is None) == (source is None) or (source is None) != (series is None):
        _fail(ValueError("--input ya da --source ile --series birlikte verilmelidir (ikisi aynı anda değil)"))
    try:
        config = ShareConfig(focus=focus, measure=measure, kind=kind or "flow", total_entity=total_entity, basis=basis,
                             trend_years=trend_years, top_n=top_n, unit=unit)  # fmt: skip
        if source is not None:
            typer.echo(f"{source} kaynağından {series} çekiliyor (yerel önbellek kullanılır; ilk çekim birkaç dakika sürebilir)", err=True)
            result = container().market_share.from_source(source, series, config, _date(start), _date(end), sector, refresh, kind)
        else:
            result = container().market_share.from_file(input, config, sector, _date(start))
    except DomainError as exc:
        _fail(exc)
    if json_out is not None:
        _write_json(result, json_out)
    meta, conc = result["meta"], result["concentration"]["latest"]
    if src := meta.get("source"):
        typer.echo(f"{src['name']} · {src['attribution']}")
    typer.echo(f"Dönem {meta['first']} – {meta['last']} · taban: {BASIS_LABELS.get(meta['basis'], meta['basis'])} · {meta['entities']} {meta.get('entity_noun', 'şirket')}")
    typer.echo(f"HHI {tr_num(conc['hhi'], ',.0f')} ({HHI_CLASS_LABELS.get(conc['class'], conc['class'])}) · CR3 %{tr_num(conc['cr3'], '.1f')} · "
               f"eşdeğer şirket {tr_num(conc['equivalent_players'], '.1f')}")
    for p in result["players"][:top_n]:
        d, share = p.get("d_year_pp"), "%" + tr_num(p["share"], ".2f")
        trend = TREND_LABELS.get(p["trend"], p["trend"])
        horizon = f"{trend_years} yıllık trend: {trend}"
        typer.echo(f"{p['rank']:>3}. {p['entity']:<28} {share:>7}  son 1 yıl {tr_num(d, '+.2f')} puan · {horizon}" if d is not None
                   else f"{p['rank']:>3}. {p['entity']:<28} {share:>7}  {horizon}")  # fmt: skip
    for i in result["issues"]:
        typer.secho(f"{SEVERITY_LABELS.get(i['severity'], i['severity']):<7} {i['message']}", fg=typer.colors.YELLOW if i["severity"] != "info" else typer.colors.BLUE)


def _echo_candidates(out: dict) -> None:
    typer.echo(out["message"])
    for m in out["matches"]:
        typer.echo(f"  {m['id']:<32} {m['name']} · {m['sector']}")
    if out["total"] > len(out["matches"]):
        typer.echo(f"  … toplam {out['total']} aday; adı daraltın.")
    typer.echo('Seçim için: mlbooster brand "<ad>" --choice <aday kimliği>')


def _echo_evidence(out: dict) -> None:
    if section := out.get("evidence"):
        for line in evidence_lines(section):
            typer.echo(line)


def _echo_search(out: dict) -> None:
    if section := out.get("search_interest"):
        for line in search_lines(section):
            typer.echo(line)


def _echo_limits(out: dict) -> None:
    typer.echo(out["message"])
    if (section := out.get("evidence")) and (section["current"] or section["historical"]):
        _echo_evidence(out)
    for s in out["sector_candidates"]:
        typer.echo(f"Sektör adayı: {s['name']} ({s['sector']}). {s['reason']}.")
    for m in out["others"]:
        typer.echo(f"Benzer ad: {m['name']} ({m['id']})")
    typer.echo("Kullanılabilecekler:")
    for a in out["available"]:
        typer.echo(f"  - {a['message']}" + (f" Seri: {a['series']}" if a.get("series") else ""))
    _echo_search(out)


def _echo_brand(out: dict, top: int = 5) -> None:
    typer.echo(out["headline"])
    if out.get("group"):
        for line in group_lines(out["group"]):
            typer.echo(line)
    typer.echo(f"Sektör: {out['sector']['name']} · dönem {out['period']['first']} – {out['period']['last']}")
    for s in out["series"]:
        d = "—" if s["d_year_pp"] is None else f"{tr_num(s['d_year_pp'], '+.2f')} puan"
        typer.echo(f"  {s['series']:<28} %{tr_num(s['share'], '.2f'):>6}  {s['rank']}/{s['players']}  son 1 yıl {d} · "
                   f"{TREND_LABELS.get(s['trend'], s['trend'])}")  # fmt: skip
    conc = out["concentration"]
    typer.echo(f"HHI {tr_num(conc['hhi'], ',.0f')} ({HHI_CLASS_LABELS.get(conc['class'], conc['class'])}) · CR3 %{tr_num(conc['cr3'], '.1f')} · "
               f"CR5 %{tr_num(conc['cr5'], '.1f')}")  # fmt: skip
    typer.echo("Rakipler:")
    for c in out["competitors"][:top]:
        share = "—" if c["share"] is None else f"%{tr_num(c['share'], '.1f')}"
        typer.echo(f"  {c['entity']:<36} {share:>6}  {len(c['series'])} seride; ör. {c['reasons'][0]['reason']}")
    if out["others"]:
        typer.echo("Benzer adlar: " + ", ".join(f"{m['name']} ({m['id']})" for m in out["others"]))
    for i in out["issues"]:
        if i["severity"] != "info":
            typer.secho(f"{SEVERITY_LABELS.get(i['severity'], i['severity']):<7} {i['message']}", fg=typer.colors.YELLOW)
    for src in out["sources"]:
        typer.echo(f"{src['attribution']}. Lisans: {src['license']}")
    _echo_evidence(out)
    _echo_search(out)


def _search_web(result: dict, assistant: str | None = None) -> bool:
    """Runs the opt-in web search for what the name led to. A search that cannot start leaves the report as it is."""
    if result["status"] == "ambiguous":
        typer.secho("Web araması için önce adayı seçin (--choice).", fg=typer.colors.YELLOW, err=True)
        return False
    brand = result.get("brand") or {}
    candidates = result.get("sector_candidates") or [{}]
    seen: list[tuple] = []

    def progress(job: dict) -> None:
        counts = (job["searches"], job["pages"], job["records"])
        if not seen or seen[-1] != counts:
            seen.append(counts)
            typer.echo(f"{job['assistant_label']} · {job['label']}: {job['searches']} arama, {job['pages']} sayfa, {job['records']} kayıt", err=True)

    typer.echo("Web araması başlıyor. Kendi yapay zekâ aracınızın aboneliği kullanılır ve arama birkaç dakika sürer. Durdurmak için Ctrl+C.", err=True)
    try:
        job = container().web_research.run(brand.get("name") or result["query"], brand.get("sector") or candidates[0].get("sector"), progress, assistant)
    except ResearchUnavailable as exc:
        typer.secho(f"Web araması başlatılamadı: {exc}", fg=typer.colors.YELLOW, err=True)
        return False
    typer.echo(f"{job['label']}: {job['searches']} arama, {job['pages']} sayfa, {job['records']} yeni kayıt. {job['message']}", err=True)
    return True


@app.command()
def setup(client: Annotated[str, typer.Argument(help="claude-code, claude-desktop, codex, chatgpt, antigravity, gemini, cursor, vscode ya da other")]):
    """mlbooster MCP sunucusunu seçtiğiniz yapay zekâ aracına eklemek için gereken ayarı yazdırır. Hiçbir dosyayı
    değiştirmez."""
    try:
        typer.echo(container().setup_client(client))
    except DomainError as exc:
        _fail(exc)


@skills_app.command("install")
def skills_install(
    client: Annotated[str | None, typer.Option(help="claude-code, codex, gemini, antigravity, cursor ya da vscode: o istemcinin kullanıcı klasörüne kurar")] = None,
    project: Annotated[str | None, typer.Option(help="Proje klasörü: <proje>/.agents/skills altına kurar")] = None,
):
    """Rapor skill'lerini Agent Skills biçimini okuyan araçlara kurar. Claude Code'da plugin kullanıyorsanız bu adım
    gerekmez. Skill'leri dosya olarak yükleyen uygulamalar için `skills package` komutunu kullanın."""
    try:
        out = container().install_skills(client, project)
    except DomainError as exc:
        _fail(exc)
    typer.echo(f"{len(out['skills'])} skill kuruldu → {out['folder']}: {', '.join(out['skills'])}")


@skills_app.command("package")
def skills_package(
    out: Annotated[str, typer.Option(help="ZIP dosyalarının yazılacağı klasör")] = "mlbooster-skills",
):
    """Analiz yönergelerini ZIP dosyaları olarak hazırlar (ChatGPT ve Claude gibi skill yüklenen uygulamalar için). Bu
    yönergeler yalnızca mlbooster MCP araçlarını kullanır; uygulamada sunucunun da bağlı olması gerekir."""
    try:
        result = container().package_skills(out)
    except DomainError as exc:
        _fail(exc)
    typer.echo(f"{len(result['files'])} skill paketi hazır → {result['folder']}: {', '.join(result['files'])}")


@app.command()
def assistants():
    """Panelden ve `brand --web-search` ile web araması başlatabilen araçları ve hazır olup olmadıklarını gösterir. Token
    harcamaz."""
    for a in container().web_research.assistants():
        state = "hazır" if a["ready"] else f"hazır değil: {a['reason']} {a['next_step']}"
        typer.echo(f"{a['id']:8} {a['label']:18} {state}{' (varsayılan)' if a['preferred'] else ''}")
    typer.echo("Diğer araçlarda (ChatGPT, Gemini/Antigravity, Cursor vb.) aramayı sohbetten isteyin. Kurulum: `mlbooster setup <istemci>`.")


@app.command()
def brand(
    name: Annotated[str, typer.Argument(help="Marka ya da şirket adı (ör. Togg, Garanti, Anadolu Sigorta)")],
    choice: Annotated[str | None, typer.Option(help="Birden fazla aday çıktığında seçilen aday kimliği (ör. tsb:1005)")] = None,
    start: Annotated[str | None, typer.Option(help="Başlangıç, YYYY-AA[-GG]; varsayılan son beş yıl (BTK'da üç yıl)")] = None,
    end: Annotated[str | None, typer.Option(help="Bitiş, YYYY-AA[-GG]; varsayılan bugün")] = None,
    refresh: Annotated[bool, typer.Option(help="Yerel önbelleği yok sayıp veriyi yeniden çek")] = False,
    trend_years: Annotated[int, typer.Option(help="Trend penceresi (yıl)")] = 3,
    features: Annotated[bool, typer.Option("--features", help="Marka feature panelini de üret ve yerel veri dizinine yaz")] = False,
    out: Annotated[Path | None, typer.Option(help="--features ile: paneli ayrıca bu dosyaya yaz (.parquet/.csv)")] = None,
    web_search: Annotated[bool, typer.Option("--web-search", help="Yayımlanmış pay bulgularını kendi yapay zekâ aracınızla web'de ara (aboneliğinizi kullanır, birkaç dakika sürer)")] = False,
    ai: Annotated[str | None, typer.Option("--ai", help="--web-search aracı: claude ya da codex (varsayılan: MLBOOSTER_ASSISTANT, komutu çalıştıran araç ya da ilk hazır olan)")] = None,
    check_trends: Annotated[bool, typer.Option("--check-trends", help="Marka bulunmazsa terimi Google Trends listesinde ara (BigQuery sorgusu çalıştırır)")] = False,
    search_interest: Annotated[bool, typer.Option("--search-interest", help="Marka, rakip ve kategori terimlerini Google Trends listelerinde ara (BigQuery sorgusu çalıştırır; pazar payı değildir)")] = False,
    json_out: Annotated[Path | None, typer.Option("--json", help="Sonucu bu JSON dosyasına yaz")] = None,
):
    """Marka ya da şirket adından pazar payı raporu hazırlar. Adı, şirket bazında veri veren kaynaklarda arar; sektörü,
    sırayı, payı, rakipleri ve yoğunlaşmayı çıkarır. Birden fazla aday varsa seçmenizi ister. Ad bulunamazsa pay
    üretmez, kullanabileceğiniz verileri bildirir.
    --web-search, yayımlanmış bulguları kendi yapay zekâ aracınızla (--ai) arar; bunlar hesaplanan paylardan ayrı
    gösterilir."""
    try:
        if out is not None:
            container().export_table.check(out)
        typer.echo("Kaynaklar taranıyor (yerel önbellek kullanılır; ilk arama birkaç dakika sürebilir)", err=True)
        result = container().analyze_brand(name, choice, _date(start), _period_end(end), refresh, trend_years, search_interest)
        if web_search and _search_web(result, ai):
            result = container().analyze_brand(name, choice, _date(start), _period_end(end), False, trend_years, search_interest)
        if result["status"] == "not_found" and check_trends:
            result = container().resolve_brand(name, check_trends=True) | {"search_interest": result["search_interest"]}
        if result["status"] == "resolved" and features:
            built = container().brand_features(name, result["brand"]["id"], _date(start), _period_end(end), search_interest=search_interest)
            result["features"] = brand_features_dict(built)
            if out is not None:
                result["features"]["export"] = container().export_table(built.storable, out)
    except DomainError as exc:
        _fail(exc)
    if json_out is not None:
        _write_json(result, json_out)
    if result["status"] == "resolved":
        _echo_brand(result)
        if built_info := result.get("features"):
            typer.echo(f"Feature paneli: {built_info['months']} ay × {built_info['columns']} sütun → {built_info.get('export') or built_info['path']}")
    elif result["status"] == "ambiguous":
        _echo_candidates(result)
    elif result["status"] == "not_found":
        _echo_limits(result)
    else:
        typer.echo(result["message"])
        _echo_search(result)


def _echo_sync(out: dict) -> None:
    typer.echo(f"{out['days_added']} yeni gün eklendi; BigQuery {tr_num(out['gib'], '.2f')} GiB okudu ({out['queries']} sorgu).")
    for line in mirror_lines(out):
        typer.echo(line)


@mirror_app.command("status")
def mirror_status(offer: Annotated[bool, typer.Option("--offer", help="Kopyanın okuyacağı veriyi ücretsiz dry run ile ölç")] = False):
    """Yerel kopyanın durumu: açık mı, kaç gün, diskte ne kadar yer kaplıyor."""
    try:
        status = container().trends_mirror.status(offer)
    except DomainError as exc:
        _fail(exc)
    for line in mirror_lines(status):
        typer.echo(line)


@mirror_app.command("enable")
def mirror_enable(yes: Annotated[bool, typer.Option("--yes", help="Onay sorma (betikler için)")] = False):
    """Yerel kopyayı açar ve Türkiye satırlarını indirir. Önce ne okuyacağını söyler ve onayınızı ister."""
    try:
        if not yes:
            status = container().trends_mirror.status(offer=True)
            if status["state"] == "on":
                typer.echo("Yerel kopya zaten açık; yeni günler için: mlbooster trends-mirror update")
                return
            typer.echo(status["offer"])
            if not typer.confirm("Yerel kopya oluşturulsun mu?"):
                container().trends_mirror.decline()
                typer.echo("Oluşturulmadı; tercihiniz kaydedildi.")
                return
        typer.echo("Kopyalanıyor (birkaç dakika sürebilir)", err=True)
        out = container().trends_mirror.enable()
    except DomainError as exc:
        _fail(exc)
    _echo_sync(out)


@mirror_app.command("update")
def mirror_update():
    """Yerel kopyaya yalnızca eksik günleri ekler."""
    try:
        out = container().trends_mirror.update()
    except DomainError as exc:
        _fail(exc)
    _echo_sync(out)


@mirror_app.command("disable")
def mirror_disable(yes: Annotated[bool, typer.Option("--yes", help="Onay sorma (betikler için)")] = False):
    """Yerel kopyayı kapatır ve siler. Sonraki aramalar yeniden doğrudan BigQuery'ye gider."""
    try:
        status = container().trends_mirror.status()
        if not yes and not typer.confirm(f"Yerel kopya silinecek ({status['days']} gün, {tr_num(status['disk_mb'], '.1f')} MB). 30 günden eski listeler BigQuery'den geri alınamaz. Devam edilsin mi?"):
            typer.echo("Silinmedi.")
            return
        out = container().trends_mirror.disable()
    except DomainError as exc:
        _fail(exc)
    typer.echo(f"Yerel kopya kapatıldı ve silindi ({tr_num(out['removed_mb'], '.1f')} MB).")


@evidence_app.command("list")
def evidence_list(
    brand_name: Annotated[str | None, typer.Argument(metavar="[MARKA]", help="Marka ya da şirket adı; verilmezse bütün bulgular")] = None,
    max_age_days: Annotated[int | None, typer.Option(help="Güncel sayılacak azami yaş (gün); varsayılan katalogdadır")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="Sonucu bu JSON dosyasına yaz")] = None,
):
    """Kayıtlı pay bulgularını kaynaklarıyla listeler. Arama yapmaz; aramayı yapay zekâ aracınız share-research
    yönergesiyle yapar."""
    try:
        section = container().list_evidence(brand_name, max_age_days)
    except DomainError as exc:
        _fail(exc)
    if json_out is not None:
        _write_json(section, json_out)
    for line in evidence_lines(section, historical=True):
        typer.echo(line)


@evidence_app.command("remove")
def evidence_remove(
    evidence_id: Annotated[str, typer.Argument(help="Bulgu kimliği (evidence list çıktısında köşeli parantez içinde)")],
    reason: Annotated[str, typer.Option(help="Ret gerekçesi")],
):
    """Yanlış bir bulguyu siler. Aynı iddia yeniden kaydedilemez."""
    try:
        out = container().reject_evidence(evidence_id, reason)
    except DomainError as exc:
        _fail(exc)
    typer.echo(f"Silindi: {out['brand']} {out['claim']} ({out['publisher']}). Gerekçe: {out['reason']}")


@evidence_app.command("export")
def evidence_export(
    brand_name: Annotated[str, typer.Argument(metavar="MARKA", help="Marka ya da şirket adı")],
    out: Annotated[Path, typer.Option(help="Çıktı dosyası (.parquet/.csv)")],
):
    """Markanın pay bulgularını is_proxy=True işaretli, seyrek bir tablo olarak yazar. Tablo panellere ve feature'lara
    girmez. Farklı sayfalardaki rakamlar aynı tanımı kullanmadığı için tabloyu bir zaman serisi gibi okumayın."""
    try:
        container().export_table.check(out)
        location = container().export_table(container().evidence_table(brand_name), out)
    except DomainError as exc:
        _fail(exc)
    typer.echo(f"Seyrek proxy tablo → {location}")


@app.command()
def version(check: Annotated[bool, typer.Option("--check", help="GitHub'daki en son sürümle karşılaştır")] = False):
    """Kurulu sürümü gösterir; --check ile yeni sürüm olup olmadığını kontrol eder."""
    from mlbooster import __version__

    typer.echo(f"mlbooster {__version__}")
    if check:
        upd = container().check_updates()
        if upd["latest"] is None:
            typer.echo("En son sürüm bilgisi alınamadı (çevrimdışı ya da MLBOOSTER_NO_UPDATE_CHECK=1).")
        elif upd["update_available"]:
            typer.secho(f"Yeni sürüm: v{upd['latest']}. {upd['how']}", fg=typer.colors.CYAN)
        else:
            typer.echo("Kurulu sürüm güncel.")


def _free_port(start: int, attempts: int = 20) -> int | None:
    """First port on 127.0.0.1, starting at `start`, that can be bound."""
    import socket

    for port in range(start, min(start + attempts, 65536)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return None


@app.command()
def web(
    port: Annotated[int, typer.Option(min=1024, max=65535, help="Yerel port")] = 8765,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Tarayıcıda otomatik aç")] = True,
):
    """Yerel web panelini başlatır. Yalnızca bu bilgisayardan erişilebilir (127.0.0.1); durdurmak için Ctrl+C."""
    import threading
    import webbrowser

    import uvicorn

    from mlbooster.interfaces.web import create_app

    free = _free_port(port)
    if free is None:
        _fail(Exception(f"{port}–{port + 19} aralığında boş port yok; --port ile başka bir port verin."))
    if free != port:
        typer.echo(f"{port} numaralı port kullanımda; {free} kullanılıyor.")
    port = free
    url = f"http://127.0.0.1:{port}/"
    typer.echo(f"ML Booster paneli: {url}  (durdurmak için Ctrl+C)")
    if open_browser:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    uvicorn.run(create_app(container), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    app()
