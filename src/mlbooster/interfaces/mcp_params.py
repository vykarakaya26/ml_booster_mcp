"""Parameter types of the MCP tools with the descriptions every assistant reads (user-facing, therefore Turkish).

Allowed values are published as `enum` through `json_schema_extra`: the model sees them, while validation stays at the
use case gate and keeps its Turkish messages."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from mlbooster.application.use_cases.panel import RAW_MODES
from mlbooster.domain.model import Aggregation, Transform
from mlbooster.domain.services.evidence import BASIS_LABELS, CLAIMS, CONFIDENCE, QUALIFIERS
from mlbooster.domain.services.market_share import BASES, KINDS, MEASURES
from mlbooster.domain.services.preprocessing import FAMILIES


def _doc(kind: Any, text: str, values: Any = None) -> Any:
    return Annotated[kind, Field(description=text, json_schema_extra={"enum": list(values)} if values else None)]


_AGGREGATIONS = ", ".join(a.value for a in Aggregation)

# --- sectors, sources, series
Sector = _doc(str, "Sektör kimliği: list_sectors sonucundaki id (ör. otomotiv, bankacilik).")
SectorFilter = _doc(str | None, "Yalnızca bu sektörün kaynakları listelenir; verilmezse bütün kaynaklar.")
SectorForMacro = _doc(str | None, "Verilirse pazar büyümesinin bu sektörün makro feature'larıyla gecikmeli korelasyonu da hesaplanır.")
SectorHint = _doc(str | None, "Markanın sektörü (list_sectors id); verilmezse katalogdan bulunmaya çalışılır.")
Source = _doc(str, "Kaynak kimliği: list_sources sonucundaki id (ör. evds3, bddk, odmd).")
SourceFilter = _doc(str | None, "Aramayı tek kaynağa daraltır (list_sources id).")
SourceForFetch = _doc(str | None, "Kaynak kimliği; verilmezse seri kodlarından bulunur.")
SourceForHealth = _doc(str | None, "Yalnızca bu kaynak sınanır; verilmezse bütün kaynaklar.")
SourceToDiscover = _doc(str, "Serileri listelenecek kaynak kimliği.")
SourceToSearch = _doc(str, "Veri grubu aranacak kaynak kimliği.")
SearchText = _doc(str, "Aranan sözcükler (ör. 'konut kredisi', 'motorin'). Boş bırakılırsa seriler listelenir.")
GroupText = _doc(str, "Veri grubu adında aranan sözcükler (ör. 'kredi faiz').")
SeriesCodes = _doc(list[str], "Seri kodları: find_series ya da describe_source sonucundaki kodlar.")
SeriesCode = _doc(str, "Seri kodu: find_series ya da describe_source sonucundaki kod.")
ShareSeriesCode = _doc(str, "Şirket ya da grup kırılımlı seri kodu (describe_source sonucundaki pay serileri).")
DataGroup = _doc(str | None, "EVDS veri grubu kodu (ör. bie_dkdovizgn). Verilmezse katalogdaki örnek seriler döner.")
Entity = _doc(str | None, "Tek şirket, marka ya da grup için süzgeç (ad ya da kod).")
RowLimit = _doc(int, "Döndürülecek en yeni satır sayısı (en fazla 1000).")
SearchLimit = _doc(int, "Döndürülecek en fazla sonuç sayısı.")
MaxRows = _doc(int, "Yanıtta döndürülecek son satır sayısı (en fazla 500).")

# --- periods
StartOptional = _doc(str | None, "Başlangıç tarihi, YYYY-AA-GG; verilmezse varsayılan geçmiş kullanılır.")
EndOptional = _doc(str | None, "Bitiş tarihi, YYYY-AA-GG; verilmezse bugün.")
Start = _doc(str, "Başlangıç tarihi, YYYY-AA-GG.")
Frequency = _doc(str | None, "Kaynaktan istenecek frekans: D, B, W, SM, M, Q, S, A.")
Aggregate = _doc(str | None, f"Düşük frekansa çevirirken yöntem: {_AGGREGATIONS}.")
Formula = _doc(int, "EVDS formülü: 0 düzey, 1 yüzde değişim, 3 yıllık yüzde değişim.")
Refresh = _doc(bool, "true ise yerel depo yok sayılır ve veri kaynaktan yeniden çekilir.")

# --- panel, preparation, features
PanelFrequency = _doc(str, "Panel frekansı: M aylık, W haftalık (cuma), B iş günü.", ("M", "W", "B"))
RawMode = _doc(str, "Ham seriler: none yalnızca feature'lar, features feature'ların ham serileri, all sektör kaynaklarının bütün serileri.", RAW_MODES)
Target = _doc(str | None, "Hedef sütun adı: build_panel sonucundaki features listesinden.")
TrainEnd = _doc(str | None, "Eğitim penceresinin son günü, YYYY-AA-GG; parametreler yalnızca bu tarihe kadarki veriden tahmin edilir.")
ModelFamily = _doc(str, "Ön işlemenin hedeflediği model ailesi.", FAMILIES)
Horizon = _doc(int, "Tahmin ufku: hedefin kaç ay sonraki değerine göre tarama yapılacağı.")
WithPrep = _doc(bool, "true ise ön işleme planı da uygulanır.")

# --- feature binding
Feature = _doc(str, "Bağlanacak feature adı (show_map sonucundaki ad; create=true ise yeni ad).")
SeriesName = _doc(str | None, "Serinin okunur adı; verilmezse kaynaktaki ad.")
SeriesKind = _doc(str, "Seri türü: level (stok, fiyat, oran) ya da flow (dönem toplamı).", ("level", "flow"))
PublicationLag = _doc(int | None, "Dönem sonundan yayım gününe kadar geçen gün sayısı; point-in-time hizalama için kullanılır.")
SeriesGroup = _doc(str | None, "Serinin EVDS veri grubu kodu.")
CreateFeature = _doc(bool, "true ise sektöre yeni bir feature eklenir.")
TransformName = _doc(str, "Feature dönüşümü.", [t.value for t in Transform])
FeatureAggregate = _doc(str | None, "Yüksek frekanslı seriyi aya çevirme yöntemi: avg, last, sum.")

# --- market share and brands
Records = _doc(list[dict[str, Any]], "Satırlar: {entity, date, value, segment?}; date YYYY-AA, YYYY-Qn, YYYY ya da YYYY-AA-GG.")
Focus = _doc(str | None, "İncelenecek şirket ya da marka; rakip adayları buna göre çıkarılır.")
Measure = _doc(str, "value: tutar ya da adet; share: yüzde pay.", MEASURES)
FlowKind = _doc(str, "flow: dönem toplamı; stock: dönem sonu büyüklüğü.", KINDS)
Unit = _doc(str, "Değerlerin birimi (ör. adet, milyon TL).")
TotalEntity = _doc(str, "Pazar toplamını veren satırların adı.")
Basis = _doc(str, "Pay dönemi: auto, period (tek dönem) ya da ttm (son 12 ay).", BASES)
BrandQuery = _doc(str, "Marka ya da şirket adı.")
Brand = _doc(str, "Bulgunun ait olduğu marka ya da şirket adı.")
BrandOptional = _doc(str | None, "Yalnızca bu markanın bulguları; verilmezse hepsi.")
Choice = _doc(str | None, "Birden fazla aday varsa: analyze_brand sonucundaki matches listesinden seçilen id.")
SearchInterest = _doc(bool, "true ise Google Trends (BigQuery) sorgusu da çalışır; yalnızca kullanıcı isterse.")
Competitors = _doc(list[str] | None, "Karşılaştırılacak marka adları; verilmezse sektörün katalogdaki markaları.")
Offer = _doc(bool, "true ise kullanıcıya gösterilecek teklif metni de döner; kopya başlatılmaz.")
Enable = _doc(bool, "true ise yerel kopya açılır; yalnızca kullanıcının açık onayıyla.")

# --- published evidence
IncludeGuide = _doc(bool, "true ise araştırma yönergesi de döner.")
Url = _doc(str, "Rakamı okuduğunuz sayfanın ya da PDF'in https adresi; izin verilen bir alan adında olmalıdır.")
Terms = _doc(list[str] | None, "PDF'te aranacak en fazla 5 sözcük.")
Page = _doc(int | None, "Metni istenen sayfa numarası.")
Value = _doc(float, "Sayfada yazan rakam: share için yüzde (0–100), rank için sıra.")
EvidenceBasis = _doc(str, "Rakamın ölçüsü.", BASIS_LABELS)
Period = _doc(str, "Rakamın ait olduğu, sona ermiş dönem: YYYY, YYYY-Qn, YYYY-AA, YYYY-AA-GG ya da YYYY-AA/YYYY-AA.")
Published = _doc(str, "Yayım tarihi, YYYY-AA-GG.")
Publisher = _doc(str, "Yayımlayan kurum ya da yayın.")
Quote = _doc(str, "Rakamı içeren, en fazla 15 sözcüklük alıntı (KAP'ta boş).")
Claim = _doc(str, "share: pay, rank: sıra.", CLAIMS)
ValueHigh = _doc(float | None, "qualifier=range ise aralığın üst sınırı.")
Qualifier = _doc(str, "Rakamın niteliği.", QUALIFIERS)
Geography = _doc(str, "Rakamın kapsadığı coğrafya.")
Segment = _doc(str | None, "Kısa pazar tanımı.")
SecondHand = _doc(bool, "true ise rakam asıl kaynaktan değil, onu aktaran bir yayından okunmuştur.")
OriginalSource = _doc(str | None, "Asıl kaynağın kurum adı; basın haberinde zorunludur.")
OriginalDate = _doc(str | None, "Asıl yayımın tarihi, YYYY-AA-GG; basın haberinde zorunludur.")
Confidence = _doc(str, "Güven düzeyi.", CONFIDENCE)
MaxAge = _doc(int | None, "Yalnızca bu kadar günden yeni bulgular güncel sayılır.")
EvidenceId = _doc(str, "list_share_evidence sonucundaki bulgu kimliği.")
Reason = _doc(str, "Silme gerekçesi.")

# --- guides
SkillName = _doc(str | None, "Yönerge adı; verilmezse yönergelerin listesi döner.")
SkillDocument = _doc(str, "Yönergenin belgesi: SKILL.md ya da listedeki bir references/ belgesi.")
