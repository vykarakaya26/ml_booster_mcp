# ML Booster Map: veriyi model ve analiz için hazırlayın

ML Booster Map; TCMB EVDS, TÜİK, BDDK, EPİAŞ ve diğer veri kaynaklarını **makine öğrenmesi modelleri ve farklı analizler için hazırlayan** ve bu veriyi komut satırından, web panelinden ya da yapay zekâ aracınızdan **kullandıran** açık kaynaklı bir araçtır.

## Hedef

Her kaynağın erişim yolu, dosya biçimi, frekansı ve yayın tarihi farklıdır. Modele ya da analize girecek tabloyu elle hazırlamak zaman alır; tarih hizalama hataları da look-ahead bias yaratır. ML Booster Map, kaynak seçiminden ML'e hazır tabloya kadar olan işi tek ve denetlenebilir bir akışta yapar.

| Teslim edilen | İçerik |
|---|---|
| Veri haritası | Sektör için hangi kaynak ve serilerin bulunduğu, hangilerinin hazır olduğu |
| Panel | Her değerin yayımlandığı aya yazıldığı (point-in-time) aylık, haftalık ya da iş günü tablosu; Parquet veya CSV |
| Kalite denetimi | Güncellenmeyen seri, eksik veri, outlier, yapısal kırılma ve yüksek korelasyon bulguları |
| Ön işleme ve feature'lar | Eğitim penceresinden tahmin edilen ön işleme planı, sektöre özgü feature üretimi ve ön seçim |
| Pazar analizi | Marka ya da şirket adından pazar payı, sıra, rakip seti ve yoğunlaşma |

**Kime göre:** veri bilimciler, analistler, strateji ve ürün ekipleri.

**Kapsam dışı:** tahmin üretmek, model eğitmek ve model karşılaştırmak. Araç modelin ve analizin girdisini hazırlar; modeli siz kurarsınız.

```mermaid
flowchart LR
    A[Veri kaynakları] --> B[Çekme ve saklama] --> C[Point-in-time panel] --> D[Kalite denetimi] --> E[Ön işleme ve feature] --> F[Modeliniz ya da analiziniz]
```

## Örnek kullanım senaryoları

Kurulum (Python 3.12 veya üstü):

```bash
pip install "git+https://github.com/vykarakaya26/ml_booster_mcp.git"
```

### 1. Erişim bilgisi olmadan deneyin

Bir markanın pazardaki yerini sorun:

```bash
mlbooster brand "Togg"
```

29 Kasım 2026'da alınan sonuç: Togg, Ekim 2026 itibarıyla son 12 ayda %4,6 pazar payıyla 55 marka arasında 10. sıradaydı; payı bir yılda 1,8 puan arttı. Pazar lideri Renault %12,7 paya sahipti ve HHI 588 ile yoğunlaşma düşüktü (kaynak: ODMD).

Banka gruplarının aktif paylarını çıkarın:

```bash
mlbooster market-share --source bddk --series BDDK.AKTIF --start 2019-01 --focus Katılım
```

Aynı gün alınan sonuçta katılım bankalarının payı Eylül 2026'da %9,6 idi ve bir yılda 0,7 puan artmıştı (kaynak: BDDK).

Makro paneli kurup denetleyin:

```bash
mlbooster build-panel --sector makro_genel --start 2020-01 --out panel.csv
mlbooster audit --sector makro_genel --start 2020-01
```

Erişim bilgisi tanımlı değilken panel 82 ay ve 6 feature ile kuruldu (politika faizi, reel efektif kur, iki OECD göstergesi, sanayi ve mesken elektrik tarifesi). Kalan feature'lar, eksik değişkenin adı yazılarak atlandı.

### 2. Otomotiv talep modeli için veri hazırlayın

Gerekli: [EVDS API anahtarı](#tcmb-evds). Soru: araç talebini hangi makro değişkenler önceden haber veriyor?

```bash
mlbooster map show --sector otomotiv                          # kaynaklar ve feature'lar
mlbooster build-panel --sector otomotiv --out otomotiv.csv    # point-in-time panel
mlbooster audit --sector otomotiv                             # veri kalitesi
mlbooster features --sector otomotiv --target kart_arac_reel_yoy --train-end 2024-12 --selected-out secilen.csv
```

Burada hedef, araç harcamasının reel yıllık değişimidir (talep proxy'si). Kendi satış verinizi kullanacaksanız paneli ay bazında birleştirin. Paneldeki bir satır o ayın sonunda bilinen bilgiyi taşır; gelecek ayı tahmin edecekseniz hedefi bir ay geri kaydırın:

```python
import pandas as pd

panel = pd.read_csv("otomotiv.csv", parse_dates=["date"], index_col="date")
sales = pd.read_csv("satislar.csv", parse_dates=["date"], index_col="date")  # date: ay sonu, sütun: satis
data = panel.join(sales["satis"].shift(-1).rename("satis_gelecek_ay"))
```

### 3. Yapay zekâ aracınızla çalışın

[Aracınızı bağladıktan](#yapay-zekâ-aracınıza-bağlayın) sonra istediğinizi yazmanız yeterlidir:

| Yazacağınız istek | Kullanılan araçlar |
|---|---|
| "Konut sektörü için hangi veriler var?" | `show_map`, `describe_source` |
| "Motorin satışı veren serileri bul ve son altı ayı getir." | `find_series`, `fetch_series`, `read_series` |
| "Sigorta panelini kur ve veri kalitesini denetle." | `build_panel`, `audit_panel` |
| "Togg'un pazar payını ve rakiplerini çıkar." | `analyze_brand` |

## Veri kaynakları

Katalogda 14 kaynak ve 174 seri vardır.

| Kaynak (`id`) | Ne sağlar | Frekans | Erişim bilgisi |
|---|---|---|---|
| TCMB EVDS (`evds3`) | Kur, faiz, enflasyon, kredi, güven, üretim, kartlı harcama | Günlükten yıllığa | `EVDS_API_KEY` |
| TÜİK (`tuik`) | TÜFE, işsizlik, sanayi üretimi, perakende satış hacmi | Aylık, çeyreklik, yıllık | Gerekmez |
| BIS (`bis`) | Politika faizi, efektif kur, konut fiyatı, kredi/GSYH | Günlük, aylık, çeyreklik | Gerekmez |
| OECD (`oecd`) | Öncü gösterge, tüketici ve iş dünyası güveni | Aylık, çeyreklik | Gerekmez |
| BDDK (`bddk`) | Banka grubuna göre aktif, kredi, mevduat, özkaynak | Aylık | Gerekmez |
| TBB (`tbb`) | Banka bazında aktif, kredi, mevduat, özkaynak | Çeyreklik | Gerekmez |
| TSB (`tsb`) | Şirket ve branş bazında sigorta prim üretimi | Aylık | Gerekmez |
| BKM (`bkm`) | Kartlı ödeme istatistikleri (yerel depoya yazılmaz) | Aylık | Gerekmez |
| ODMD (`odmd`) | Marka bazında otomobil ve hafif ticari satışları | Aylık | Gerekmez |
| EPDK (`epdk`) | Petrol ve LPG satışları, lisans sahibine göre | Aylık | Gerekmez |
| EPDK tarifeleri (`epdk_tarife`) | Elektrik tarifeleri: enerji, dağıtım ve güç bedeli | Aylık | Gerekmez |
| BTK (`btk`) | Telekom pazarı: abone ve gelir payları | Çeyreklik | Gerekmez |
| EPİAŞ (`epias`) | Elektrik ve doğal gaz piyasa fiyatları, tüketim, üretim | Saatlik, günlük | `EPIAS_USERNAME`, `EPIAS_PASSWORD` |
| Google Trends (`bq_trends`) | Arama ilgisi (pazar payı değildir) | Günlük, haftalık | `BQ_PROJECT_ID` ve Google girişi |

## Sektörler

| Sektör (`id`) | Hazır feature | Pazar payı kaynağı | Örnek kullanım |
|---|---|---|---|
| Bankacılık (`bankacilik`) | 14 / 16 | TBB, BDDK | Kredi riski, mevduat ve kredi hacmi |
| Sigorta (`sigorta`) | 6 / 7 | TSB | Prim üretimi, hasar enflasyonu |
| Telekom (`telekom`) | 4 / 5 | BTK | ARPU, churn |
| Otomotiv (`otomotiv`) | 8 / 10 | ODMD | Satış ve talep |
| Akaryakıt / LPG (`akaryakit`) | 6 / 7 | EPDK | Hacim, marj |
| Perakende / FMCG (`perakende`) | 14 / 14 | BKM | Satış, enflasyon geçişkenliği |
| Turizm / Seyahat (`turizm`) | 10 / 11 | BKM | Talep, sezon planlama |
| Konut / Gayrimenkul (`konut`) | 8 / 8 | TÜİK | Fiyat ve talep |
| Sanayi (`sanayi`) | 24 / 24 | Yok | Enerji maliyeti, üretim nowcasting |
| Makro genel (`makro_genel`) | 27 / 27 | Yok | Nowcasting, rejim tespiti |

Hazır feature, seri kodu katalogda bağlı olan feature'dır. Erişim bilgisi isteyen kaynaklardaki feature'lar için ilgili değişkeni tanımlamanız gerekir.

## Kullanım yolları

- **MCP sunucusu:** 14 kaynağın tamamına araç, prompt ve resource olarak erişim ([ayrıntı](#mcp-sunucusu)).
- **Skill'ler:** uçtan uca 6 analiz skill'i ve web araştırma skill'i; "Otomotiv sektörünü analiz et" gibi bir istek paylaşılabilir bir HTML rapor üretir.
- **CLI / Python paketi:** `mlbooster` ([komutlar](#cli)).
- **Yerel web paneli:** `mlbooster web`; yalnızca bu bilgisayarda (127.0.0.1) çalışır.

Belirli bir yapay zekâ sağlayıcısına bağlı değildir: Claude, ChatGPT/Codex, Gemini/Antigravity ve MCP destekleyen diğer araçlar aynı sunucuyu kullanır.

## Erişim bilgileri

Üç kaynak erişim bilgisi ister: TCMB EVDS, EPİAŞ ve Google Trends. Diğer on bir kaynak ek ayar istemez. Eksik bilgisi olan kaynaklar atlanır ve hangi değişkenin gerektiği yazılır.

### TCMB EVDS

API anahtarını [evds3.tcmb.gov.tr](https://evds3.tcmb.gov.tr) → Benim Sayfam → Profilim → `API KEY KOPYALA` yolundan alın. Tek bir yere koymanız yeterlidir; CLI, MCP sunucusu ve bütün skill'ler buradan okur:

```bash
mkdir -p ~/.mlbooster && echo "EVDS_API_KEY=ANAHTARINIZ" >> ~/.mlbooster/.env && chmod 600 ~/.mlbooster/.env
```

Key yalnızca HTTP header'ında ve yalnızca `evds3.tcmb.gov.tr` adresine gönderilir. URL'lere, log'lara ve ham veri manifest'ine yazılmaz.

### EPİAŞ

Elektrik piyasası verileri (PTF ve gündüz/puant/gece zaman blokları, SMF, YEKDEM birim maliyeti, doğal gaz referans fiyatı (GRF), tüketim, üretim) için [kayit.epias.com.tr](https://kayit.epias.com.tr) adresinden bir Şeffaflık Platformu hesabı açın ve aynı `.env` dosyasına `EPIAS_USERNAME` (kayıt e-postası) ile `EPIAS_PASSWORD` değerlerini yazın. Kimlik bilgileri yalnızca `giris.epias.com.tr` adresine gönderilir; alınan TGT yalnızca bellekte tutulur. Bu değerler yoksa EPİAŞ bağlantı testi atlanır.

EPİAŞ servisleri tek istekte en fazla 3 ay (üretim) ya da 1 yıl (PTF, SMF, tüketim) veri verir. `mlbooster fetch --source epias --series EPIAS.PTF` başlangıç tarihi verilmezse son 5 yılı bu sınırlara göre bölerek bir kez çeker ve yerel depoya yazar; sonraki çağrılar yalnızca eksik dönemi ve son 7 günü ister. Farklı bir geçmiş için `--start` verin (ör. son 2 yıl için `--start 2024-11-01`), bütün aralığı yeniden çekmek için `--refresh` kullanın.

### Google Trends (BigQuery)

Türkiye'nin günlük Google Trends listeleri (Top 25 ve yükselen 25 terim) Google'ın BigQuery'deki public dataset'inden çekilir (`--source bq_trends`). Kaynak yalnızca son 30 günün listelerini tutar; mlbooster her çekimde yeni günleri yerel depoya yazar, geçmiş orada birikir. `BQT.ILGI.<TERIM>` (ör. `BQT.ILGI.TOGG`) listeye girmiş bir terimin 5 yıllık haftalık arama ilgisini il kırılımıyla verir. İstenen herhangi bir terim sorgulanamaz. Değerler arama ilgisi proxy'sidir, pazar payı değildir.

1. Bir Google Cloud projesi açın ya da seçin (BigQuery sandbox kart bilgisi istemez).
2. `gcloud auth application-default login` çalıştırın ya da "BigQuery Job User" rolü olan bir service account anahtarının yolunu `GOOGLE_APPLICATION_CREDENTIALS` ile verin.
3. `.env` dosyasına `BQ_PROJECT_ID=<proje-kimliği>` yazın. Sorgular bu projeye faturalanır; ayda 1 TiB ücretsizdir ve her sorgu `BQ_MAX_BYTES_BILLED` tavanıyla (varsayılan 5 GiB) sınırlanır.
4. `mlbooster health --source bq_trends` ile bağlantıyı kontrol edin.

Yerel kopya (isteğe bağlı): `mlbooster trends-mirror enable` Google Trends'in Türkiye satırlarını yerel depoya indirir; liste geçmişi 30 günle sınırlı kalmaz. İlk kopya yaklaşık 42 GiB okur (ücretsiz aylık 1 TiB kotadan düşer), yaklaşık 8 dakika sürer ve diskte yaklaşık 16 MB yer kaplar; sonraki güncellemeler yalnızca yeni günleri okur. Kapatmak ve silmek için `mlbooster trends-mirror disable`. Kullanıcı onaylamadan kopya alınmaz. Veri setinin koşulları yerel saklamayı yasaklamıyor, ama açıkça da izin vermiyor.

## Yapay zekâ aracınıza bağlayın

Önce paketi kurun, sonra aracınızın yapılandırmasını yazdırın. `setup` yalnızca metin yazdırır, dosya değiştirmez.

```bash
pip install "git+https://github.com/vykarakaya26/ml_booster_mcp.git"
mlbooster setup codex        # claude-code, claude-desktop, codex, chatgpt, antigravity, gemini, cursor, vscode, other
mlbooster skills install --client codex   # codex, gemini, antigravity; ya da --project <klasör> (.agents/skills)
mlbooster assistants         # panelden ve CLI'dan web araması başlatabilen araçlar hazır mı
```

| Araç | MCP | Skill'ler | Web araması: sohbette | Web araması: panel ve CLI |
|---|---|---|---|---|
| Claude Code | plugin ya da `claude mcp add` | plugin | evet (`share-research` agent'ı) | evet (Claude planı) |
| Codex CLI / IDE, ChatGPT masaüstünde Codex | `~/.codex/config.toml` | `skills install --client codex` | evet | evet (ChatGPT planı, Codex CLI 0.172.0+) |
| ChatGPT web | OpenAI Secure MCP Tunnel | yok | evet (MCP yönergesiyle) | hayır |
| Antigravity (Gemini) | `~/.gemini/config/mcp_config.json` | `skills install --client antigravity` | evet | henüz yok |
| Gemini CLI (kurumsal / API anahtarı) | `~/.gemini/settings.json` | `skills install --client gemini` | evet | henüz yok |
| Claude Desktop, Cursor, VS Code, diğer | stdio MCP yapılandırması | Agent Skills destekliyorsa `--project` | aracın web araması varsa | hayır |

Notlar:
- ChatGPT web yerel sunucuya doğrudan bağlanamaz. Tunnel kurulumu için bir OpenAI tunnel_id ve runtime API anahtarı gerekir; tam MCP erişimi Business, Enterprise ve Edu planlarındadır (Pro'da yalnızca okuma) ve tek istek 120 saniyeyi aşamaz.
- Antigravity ve Gemini için panelden başlatma, aracın kısıtlamaları gerçek kurulumda doğrulanana kadar sunulmaz; arama sohbet içinden yapılır.
- İlk marka analizi birkaç dakika sürebilir; istemcinin araç zaman aşımını yükseltin (`setup` çıktısı bunu içerir).
- Sohbet içinden yapılan aramada araç izinlerini kullandığınız yapay zekâ aracı yönetir. Aşağıdaki araç kısıtları yalnızca panel ve CLI'dan başlatılan aramada uygulanır.

### Web araması güvenliği (panel ve CLI)
Hangi araçla başlatılırsa başlatılsın aynı kurallar geçerlidir: arama kendi aboneliğinizle çalışır (API anahtarı ve sağlayıcı ayarları alt sürece geçirilmez), alt süreç yalnızca web'de arama yapabilir, sayfa açabilir ve beş bulgu aracını çağırabilir; shell ve dosya aracı yoktur; kural dışı bir işlem aramayı durdurur; süre sınırı ve bilgisayar başına tek arama vardır. Codex'te bu, her aramadan önce modele açılan araç listesi bu bilgisayarda (token harcamadan) okunarak doğrulanır; doğrulanamazsa arama başlamaz. Araç seçimi: `--ai`, `MLBOOSTER_ASSISTANT`, komutu çalıştıran araç, ilk hazır olan.

### Claude Code plugin'i

[uv](https://docs.astral.sh/uv/) gerekir; MCP sunucusu `uvx` ile otomatik kurulur. Claude Code kullananlar için en kısa yoldur.

```bash
claude plugin install ml-booster --marketplace vykarakaya26/ml_booster_mcp
```

Claude Code içinden de kurulabilir: `/plugin install ml-booster --marketplace vykarakaya26/ml_booster_mcp`

**Otomatik güncelleme.** Plugin, `main` dalındaki her merge'ü yeni sürüm olarak görür; MCP sunucusu ve skill'ler plugin'in kendi kopyasından çalışır (`uvx --from ${CLAUDE_PLUGIN_ROOT}`). Üçüncü taraf marketplace'lerde otomatik güncelleme varsayılan olarak kapalıdır ve yalnızca kullanıcı açabilir; bir kez açmanız yeterlidir:

1. Claude Code'da `/plugin` → **Marketplaces** → `ml-booster-tools` → **Enable auto-update**.
2. Güncelleme indiğinde Claude Code `Plugin updated: ml-booster · Run /reload-plugins to apply` mesajını gösterir. `/reload-plugins` yeni sürümü hemen yükler; komut çalıştırılmazsa yeni sürüm bir sonraki oturumda yüklenir.

Ek olarak:
- `check_updates` MCP aracı ve `mlbooster version --check` komutu yeni sürüm olup olmadığını bildirir. Sonuç 24 saat önbellekte tutulur; kontrolü kapatmak için `MLBOOSTER_NO_UPDATE_CHECK=1` kullanın.
- **Veri önbelleğinin yenilenmesi.** Panel kurulurken yerel önbellek serinin frekansına göre belirlenen TTL'yi aşmışsa (günlük 12 saat, haftalık 1 gün, aylık 3 gün, çeyreklik 7 gün) veri kaynaktan yeniden çekilir. Her çekim ayrı bir vintage olarak saklanır; eski vintage'lar korunur.

| Skill | Ne yapar | Örnek istem |
|---|---|---|
| `sector-analysis` | Kaynak haritasını, feature panelini ve kalite özetini yorumlu bir HTML raporda birleştirir | "Otomotiv sektörü için veri analizi ve rapor hazırla" |
| `evds-series-discovery` | EVDS'de güncel seri kodunu bulur, canlı doğrular ve feature'a bağlar | "Bankacılıkta kredi faizi feature'ı eksik, EVDS'den bul" |
| `data-quality-audit` | Güncellenmeyen seri, eksik gözlem, outlier, yapısal kırılma ve collinearity denetimi yapar (HTML) | "Sigorta panelindeki verilerin kalitesini denetle" |
| `market-share` | Marka ya da şirket adından sektör, sıra, pay, rakip ve yoğunlaşma raporu; web'de yayımlanmış pay rakamlarını kaynak politikasına göre derler ve hesaplanmış paylardan ayrı gösterir (`share-research`; panelden ve CLI'dan kullanıcının Claude Code'u ya da Codex'i ile çalışır); ayrıca kullanıcının tablosuyla pazar payı analizi: paylar (aylık akımda son 12 ay tabanı), yoğunlaşma (HHI aralığı, CR3/CR5, istikrarsızlık endeksi), şirket bazında trend, veriye dayalı rakip seti (ikame korelasyonu, segment örtüşmesi) ve nitel rakip değerlendirmesi, shift-share ayrıştırması, pazar büyümesinin makro sürücüleri (HTML). Girdi sütunları `entity, date, value[, segment]`; pazar toplamı `TOPLAM` satırlarıyla verilir (`TOTAL` da kabul edilir) | "Elimdeki ODMD verisiyle Marka X'in pazar payını ve rakiplerini analiz et" |
| `data-prep` | Dağılıma dayalı ön işleme: her feature için eğitim penceresinde ortalama/standart sapma ile medyan/MAD/IQR arasında seçim, nedensel Hampel filtresiyle outlier'ları winsorize etme ya da işaretleme, log/Yeo–Johnson, birim kök varsa fark alma, standard/robust scaling; bütün parametreler yalnızca eğitim penceresinden tahmin edilir (HTML) | "Telekom panelini doğrusal model için hazırla; medyan mı ortalama mı karar ver" |
| `feature-engineering` | Sektöre özgü otomatik feature üretimi (lag, hareketli istatistik, momentum, z-score, reel faiz ve faiz farkı tarifleri, iş günü ve bayram takvimi, ÖTV/eşel mobil/deprem gibi olaylar) ve etkin örneklem + Benjamini–Hochberg ile leakage'sız seçim (HTML) | "Enflasyon modelim için 1 ay ilerisine göre feature üret ve seç" |

Raporlar çalışma dizininde `mlbooster-reports/<sektör>-<tarih>/` altına yazılır. Her rapor tek dosyadır, açık/koyu temayı destekler ve dış kaynak yüklemez.

### Varsayım ve dayanak yapısı
Analiz yapan skill'ler işe başlamadan önce kullanıcıdan şu girdileri alır:
- amaç ve desteklenen karar
- hedef değişken
- horizon
- nominal ya da reel çalışılacağı
- sektör varsayımları

Bu girdiler `assumptions.json` dosyasına kaydedilir. Raporun **Girdiler ve varsayımlar** bölümü her varsayımın türünü (kullanıcı onaylı, sektör varsayımı, onaysız varsayılan ya da veriden türetilmiş), güven düzeyini ve tarihini gösterir. 3 aydan eski bilgiler "güncel değil — doğrulanmalı" olarak işaretlenir. Rapordaki her ifade dört dayanaktan birine bağlanır: **veri**, **varsayım (A#)**, **model** ya da **yorum**. Onaysız bir varsayıma dayanan sonuç koşullu olarak yazılır.

Skill'ler tek bir analiz zincirinin halkalarıdır; aynı çalışma klasörünü, varsayım kaydını ve eğitim penceresini paylaşır: `sector-analysis` → `data-quality-audit` → `data-prep` → `feature-engineering`, şirket bazında `market-share` (ayrıntı: `skills/_shared/references/workflow.md`; O'Reilly ve serbest erişimli kitaplar dahil kaynakça: `skills/_shared/references/literature.md`).

### Metodoloji belgeleri (`skills/_shared/references/`)

| Belge | İçerik |
|---|---|
| `analysis-playbook.md` | Dağılım teşhisi (ADF ve KPSS birlikte, kalın kuyruk, volatilite rejimi, mevsimsellik); yüksek enflasyona özgü kurallar (log-fark, YoY baz etkisi, reel faiz, efektif politika duruşu, olay takvimi); leakage kontrol listesi |
| `assumptions-guide.md` | Analiz öncesinde sorulacak sorular, varsayım kaydı, veri/varsayım/model/yorum etiketleri, senaryo ve duyarlılık analizi, ölçülü olasılık dili, abartıya karşı kontrol listesi |
| `sector-assumptions.md` | Bankacılık, sigorta, telekom, otomotiv ve akaryakıt için belirleyiciler, açıkça yazılması gereken varsayımlar ve birincil kontrol kaynakları. Regülasyon rakamları sabit olarak gömülmez |

## MCP sunucusu

Sunucu `mlbooster-mcp` komutudur (stdio). İstemciye ekleme biçimi için `mlbooster setup <istemci>`. Yayımlanmış pay araştırması için `share_research` MCP prompt'u (prompt destekleyen istemciler) ya da `evidence_policy(include_guide=true)` aracı yönergeyi döndürür.

Araçlar: `list_sectors`, `list_sources`, `describe_source`, `find_series`, `read_series`, `show_map`, `search_series`, `discover_series`, `set_feature_series`, `fetch_series`, `build_panel`, `audit_panel`, `prepare_panel`, `engineer_features`, `analyze_brand`, `build_brand_features`, `analyze_search_interest`, `trends_mirror_status`, `trends_mirror_update`, `evidence_policy`, `read_evidence_pdf`, `record_share_evidence`, `list_share_evidence`, `reject_share_evidence`, `analyze_market_share`, `analyze_source_market_share`, `health`, `check_updates`.

Bütün veri kaynaklarına bu araçlarla erişilir:

| Adım | Araç |
|---|---|
| Hangi kaynak var, hangisinde erişim bilgisi eksik | `list_sources` |
| Bir kaynağın serileri, lisansı ve bilinen kırılmaları | `describe_source` |
| Bütün kaynakların kataloğunda arama | `find_series` (EVDS'de canlı arama: `search_series`, `discover_series`) |
| Kaynaktan veri çekme (kaynak, seri kodundan bulunur) | `fetch_series` |
| Daha önce çekilen veriyi şirket, marka ya da grup kırılımıyla okuma | `read_series` |

Hazır istekler (MCP prompt'u): `source_overview`, `source_check`, `sector_analysis`, `data_quality`, `data_prep`, `feature_engineering`, `series_discovery`, `market_share`, `share_research`. Prompt desteklemeyen istemcide aynı işi doğal dille isteyebilirsiniz.

Okunabilir belgeler (MCP resource'u): `mlbooster://sources`, `mlbooster://sources/{source}`, `mlbooster://sectors`, `mlbooster://sectors/{sector}`, `mlbooster://guides/research`.

Seri kodlarını keşfetmek için TCMB'nin resmi EVDS-MCP sunucusu (`https://mcp.tcmb.gov.tr/tcmb-mcp/evds/mcp`, HTTP) da eklenebilir. Claude Code örneği:
`claude mcp add --transport http evds https://mcp.tcmb.gov.tr/tcmb-mcp/evds/mcp`

## CLI

```bash
mlbooster catalog list --sector bankacilik
mlbooster map show --sector sigorta                       # --format json
mlbooster catalog search "kredi faiz"                     # EVDS veri grubu arama
mlbooster catalog series --datagroup bie_kt100h
mlbooster catalog set-feature --sector otomotiv --feature tasit_kredisi_faizi --series TP.KTF11
mlbooster fetch --series TP.TUKFIY2025.GENEL --start 2015-01 --formula 3
mlbooster build-panel --sector otomotiv --out otomotiv.csv  # .parquet veya .csv
mlbooster build-panel --sector makro_genel --freq W --out makro_haftalik.csv  # haftalık (Cuma) panel
mlbooster audit --sector otomotiv --json audit.json
mlbooster prep --sector makro_genel --target tufe_yoy --train-end 2022-12 --out hazir.csv --json prep.json
mlbooster features --sector makro_genel --target tufe_yoy --train-end 2022-12 --selected-out secilen.csv --json features.json
mlbooster brand "Anadolu Sigorta" --features --json brand.json  # marka adından sektör, sıra, pay, rakip ve feature'lar
mlbooster brand "Togg" --search-interest  # isteğe bağlı arama ilgisi: BigQuery projenize sorgu gönderir
mlbooster brand "Doğuş Otomotiv"  # grup: markalarının toplamı
mlbooster brand "Migros" --web-search  # yayımlanmış pay bulgularını kendi yapay zekâ aboneliğinizle (--ai claude|codex) arar; API anahtarı gerekmez, birkaç dakika sürer (panelde "Web'de kaynak ara")
mlbooster evidence list "Migros"  # kayıtlı yayımlanmış pay bulguları
mlbooster market-share --input pay.csv --focus "Marka X" --unit adet --sector otomotiv --json share.json
mlbooster market-share --source bddk --series BDDK.AKTIF --start 2019-01 --focus Katılım  # banka grubu payları (BDDK)
mlbooster health
mlbooster web                                             # yerel web paneli: http://127.0.0.1:8765
```

### Yerel web paneli

`mlbooster web` komutu tarayıcıda bir panel açar. Panelde şu ekranlar bulunur:

| Ekran | İçerik |
|---|---|
| Genel bakış | Adım akışı ve sektör kartları (her sektörde kaç feature'ın hazır olduğu) |
| 1. Sektör ve kaynaklar | Okunur feature adları, dönüşüm, birim, kaynak ve yayın gecikmesi; eksik seri kodları için "Yapılması gerekenler" |
| 2. Feature paneli | Frekans seçimi (aylık, haftalık, iş günü), son değer ve önceki döneme göre farkı veren seri kartları, CSV/Parquet indirme |
| 3. Veri kalitesi | Feature bazında durum, outlier ve yapısal kırılma işaretli grafik, her bulgu için "Öneri" |
| Pazar payı ve rakipler | CSV/JSON tablo yükleme ya da yapıştırma (örnek veri hazır) veya "Kaynaktan çek" ile şirket kırılımlı katalog serileri (BDDK, TBB, TSB, BTK, ODMD, EPDK; dönem üst çubuktan), incelenen şirket seçimi; paylar, HHI ve CR3/CR5, pay kazanan ve kaybeden şirketler, ikame korelasyonu ile rakip seti, segment bazında shift-share |
| Kaynak durumu | Provider canary testleri |

Her ekran bir "Özet" bölümüyle başlar ve kaynak, veri çekim zamanı, kapsanan dönem ile eksik veriyi gösteren bir damgayla biter. Teknik terimler için aranabilir bir sözlük vardır.

Panel aynı use case'leri CLI ve MCP ile ortak kullanır. Sunucu yalnızca `127.0.0.1` adresine bağlanır. Port `--port` ile değiştirilir; port doluysa sıradaki boş port kullanılır. Tarayıcının otomatik açılmasını `--no-open` kapatır.

Veriler varsayılan olarak `~/.mlbooster/data` altında tutulur. Bu dizin `MLBOOSTER_DATA_DIR` ile değiştirilebilir:

| Katman | İçerik |
|---|---|
| `bronze/<kaynak>/` | Ham yanıtlar (sha256 adlı) + `manifest.jsonl` (çekim zamanı, URL) |
| `silver/source_id=<kaynak>/` | Uzun format; her çekim ayrı bir vintage. Okumada her anahtar için en son vintage seçilir; store `as_of` ile geçmiş bir andaki vintage'ı da okuyabilir, ancak CLI ve MCP panel üretimi şu an her zaman en son vintage'ı kullanır |
| `gold/<sektör>.parquet` | Aylık dönem sonu takvimindeki point-in-time feature paneli |

## Panel kuralları

- **Point-in-time:** Paneldeki tarih, verinin referans ayını değil **kullanılabilir hale geldiği ayı** gösterir. Böylece look-ahead bias oluşmaz. Örneğin Eylül TÜFE'si (3 Ekim'de yayımlanır) Ekim satırındadır. Hedef değişkeni panelle birleştirirken bu kuralı dikkate alın.
  - Günlük ve haftalık serilerde yayın gecikmesi, aylığa toplamadan önce her gözleme ayrı ayrı uygulanır; yani t satırı, t ayı içinde yayımlanan gözlemlerin ortalamasıdır.
  - Aylık ve çeyreklik serilerde sabit bir ay kayması uygulanır; hiçbir ay kaybolmaz ve çakışmaz.
- **Frekans dönüşümü:** Günlükten aylığa geçerken seviye serilerinde `avg` (veya `last`), akım serilerinde `sum` kullanılır; tamamlanmamış son ay atılır. Çeyreklik ve yıllık seriler yalnızca forward-fill ile doldurulur.
- **Reel dönüşüm:** Deflator, TÜFE'nin aylık yüzde değişimlerinden chain-link ile kurulur. Bu nedenle 2003=100 → 2025=100 baz değişikliği düzeyde yapısal kırılma yaratmaz.

## Yeni sektör veya seri eklemek

- **Kendi makinenizde**: `mlbooster catalog set-feature` komutu (ya da `evds-series-discovery` skill'i) kodu canlı doğrular ve `~/.mlbooster/catalog/overrides.yaml` dosyasına yazar. Paket dosyaları değişmez.
- **Herkes için (PR)**: `src/mlbooster/catalog_data/sectors/*.yaml` ve `sources/*.yaml` dosyalarını düzenleyin. Kod değişikliği gerekmez.

Seri kodu henüz bilinmeyen feature'lar `discover_hint` ile tutulur ve panelde "atlandı" olarak raporlanır.

## Mimari: Onion (Application Core)

Kod, bağımlılıkların yalnızca **dıştan içe** aktığı halkalara ayrılmıştır. Çekirdek (domain + application) hiçbir G/Ç kütüphanesini bilmez. HTTP, dosya, veritabanı ve MCP en dış halkada, port'ların arkasında durur.

```mermaid
flowchart LR
    subgraph Interfaces["interfaces (CLI, MCP, web)"]
        subgraph Infrastructure["infrastructure (HTTP, YAML, Parquet/DuckDB, .env)"]
            subgraph Application["application (use case'ler + port'lar)"]
                Domain["domain (entity'ler, value object'ler, saf servisler)"]
            end
        end
    end
    Bootstrap["bootstrap.py — composition root"] -.inject eder.-> Application
```

| Halka | Paket | Sorumluluk | Bağımlı olabileceği |
|---|---|---|---|
| Domain | `mlbooster.domain` | `Source`, `Sector`, `Frequency`, `DateRange`; frekans dönüşümü, chain-link deflator, feature dönüşümleri, girdi doğrulama | yalnızca stdlib + pandas/numpy |
| Application | `mlbooster.application` | Use case'ler (`BuildPanel`, `FetchSeries`, `GetSectorMap`, ...) ve port'lar (`SeriesProvider`, `ObservationStore`, `CatalogRepository`, ...) | domain |
| Infrastructure | `mlbooster.infrastructure` | Port uygulamaları: `Evds3Provider`, `SecureHttpClient`, `YamlCatalogRepository`, `ParquetObservationStore` | application, domain |
| Interfaces | `mlbooster.interfaces` | typer CLI, MCP sunucusu, yerel web paneli (Starlette), presenter'lar | application, domain, bootstrap |

- **Bağımlılık kuralı test ediliyor:** [`tests/test_architecture.py`](tests/test_architecture.py) her modülün import'larını AST ile tarar. İçteki bir halka dıştakini ya da çekirdek bir G/Ç kütüphanesini import ederse test başarısız olur.
- **Use case'ler fake port'larla test ediliyor:** [`tests/fakes.py`](tests/fakes.py) bellek içi provider ve store'lar sunar; `BuildPanel` HTTP ya da disk olmadan doğrulanır.
- **Yeni kaynak eklemek** = `SeriesProvider` port'unu uygulayan bir sınıf yazmak, onu `infrastructure/providers/registry.py` içine kaydetmek ve katalog YAML'ında `adapter:` alanını vermek. Çekirdekte değişiklik gerekmez.
- **ADR (domain'de pandas):** Zaman serisi hesapları domain kuralıdır ve pandas burada G/Ç için değil hesaplama kütüphanesi olarak kullanılır. Bu nedenle domain'de pandas/numpy'ye bilinçli olarak izin verildi; depolama schema'sı (pyarrow) ise infrastructure'da kalır.

## Güvenlik

Öne çıkan önlemler: API anahtarı yalnızca header'da gönderilir, host her provider için sabitlenir, URL/path injection'a karşı allow-list uygulanır, yönlendirmeler takip edilmez, yanıt boyutu sınırlanır, SQL sorguları parametreli çalışır, YAML katı bir schema ile okunur, MCP hata mesajları güvenlidir, CI'da `pip-audit` çalışır. Tehdit modelinin tamamı ve ilgili testler için [SECURITY.md](SECURITY.md) dosyasına bakın.

## Lisans ve veri kullanımı

Bu araç veri dağıtmaz; her kullanıcı veriyi kendi API anahtarıyla kaynaklardan çeker. Verilerin kullanım koşulları kaynak kurumlara aittir:

- **TCMB EVDS:** Veriler kaynak gösterilerek kullanılabilir ve yayımlanabilir. Ticari bir üründe kullanıldığında veri, kullanıcılara/abonelere **ek ücret olarak yansıtılamaz**.
- **BDDK:** Kaynak gösterilerek kısmen alıntı yapılabilir; **ticari amaçlı kullanım BDDK'nın yazılı iznine tabidir**. Veriler bankaların raporladığı konsolide olmayan bilgilerdir.
- **TBB:** Kaynak gösterilerek yeniden yayımlanabilir; **ticari kullanım TBB'nin yazılı iznine tabidir**.
- **ODMD:** Açık kullanım koşulu yayımlamıyor ("Tüm Hakları Saklıdır"); analizde kaynak gösterilerek kullanın, ham dosyaları yeniden dağıtmayın, ticari kullanım için ODMD'nin yazılı iznini alın. Tesla rakamları ODMD tahminidir.
- **BKM:** Raporlar kaynak gösterilerek kullanılabilir; sitenin yasal uyarısı kopyalama, yeniden dağıtım, kalıcı saklama ve ticari kullanımı BKM'nin yazılı iznine bağlar. Bu nedenle BKM verileri yerel depoya yazılmaz, her istekte kaynaktan yeniden çekilir.
- **TSB:** Açık lisans yayımlamıyor (tüm hakları TSB'ye ait); kaynak gösterilerek kullanın, ticari kullanım için TSB'nin yazılı iznini alın. Dosyalardaki rakamlar geçicidir.
- **BTK:** Kullanım koşulu sayfası yok ("Tüm Hakları Saklıdır"); kaynak gösterilerek kullanın, raporları yeniden dağıtmayın, ticari kullanım için BTK'nın yazılı iznini alın.
- **EPDK:** Kamuya açık yayın; kullanım koşulu sayfası yok. Kaynak gösterilerek kullanın; raporlar düzeltmelerle revize edilebilir.
- **Diğer kurumlar:** Açık veri lisansı yayımlamayanlarda ticari kullanım ve yeniden dağıtım öncesinde ilgili kurumun site koşullarını kontrol edin.
- Proxy pazar payları (KAP gelirleri, Google Trends) gerçek pazar payı değildir ve `is_proxy` bayrağıyla ayrı tutulur.

## Geliştirme

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest            # offline testler (respx ile mock'lanmış HTTP)
.venv/bin/pytest -m live    # canlı contract testleri, EVDS_API_KEY gerekir
```

Geliştirici dokümantasyonu (kaynak bazındaki kurallar, mimari ve katkı rehberi) İngilizce olarak [CLAUDE.md](CLAUDE.md) dosyasındadır.

Kod [MIT](LICENSE) lisanslıdır; verilerin kullanım koşulları yukarıda belirtildiği gibi kaynak kurumlara aittir.
