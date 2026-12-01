# Yazım rehberi

Panel, CLI, MCP açıklamaları, hata mesajları, skill'ler, raporlar ve README bu rehbere göre yazılır. Ölçüt tek cümledir:
konuyu bilen bir Türk veri analisti metni ilk okuyuşta anlamalı, çeviri olduğunu düşünmemelidir.

## 1. Cümle

- Her cümle tek bir şey söyler. İki "ve", bir "ancak" ve bir parantez aynı cümlede buluştuysa cümleyi bölün.
- Yüklem sonda durur. Özneyi ve yüklemi birbirine yakın tutun.
- Önce sonucu, sonra dayanağı, en son yapılacak işi yazın: "Panel oluşturulamadı. EVDS API anahtarı tanımlı değil. Anahtarı
  `.env` dosyasına ekleyin."
- Edilgen yerine etken ya da doğrudan yönlendirme kullanın: "nasıl tamamlanacağı açıklanır" değil, "nasıl
  tamamlayacağınız aşağıda yazıyor".
- "-mektedir / -maktadır" ve "gerçekleştirilmektedir" gibi resmî yazışma kalıplarından kaçının. "Analiz gerçekleştirilir"
  değil, "analiz edilir".
- Ad yığınını fiile çevirin: "feature'ların seçiminin yapılabilmesi için" değil, "feature seçmek için".
- Üç tamlamadan uzun zincir kurmayın: "pazar payı değişiminin ayrıştırılmasının sonucu" yerine iki cümle yazın.

## 2. Ekler (sondan eklemeli yazım)

**Değişken değere ek bağlamayın.** Ekin ünlüsü ve ünsüzü sözcüğe göre değişir ("Migros'un", "Garanti'nin", "Opet'in").
Kodda adı, sayıyı ya da tarihi eksiz bırakacak cümle kurun:

| Yanlış | Doğru |
|---|---|
| `{marka}'nın payı` | `{marka} markasının payı` ya da `{marka} payı` |
| `{sektör}'de veri yok` | `{sektör} sektöründe veri yok` |
| `{n}'i hazır` | `Hazır olan: {n}` ya da `{n} tanesi hazır` |
| `{tarih}'den beri` | `{tarih} tarihinden beri` |

- Yabancı sözcük ve kısaltmalarda ek, kesme işaretiyle ve Türkçe okunuşa göre yazılır: feature'lar, outlier'ı, API'yi,
  CSV'ye, TÜFE'ye, BTK'da, 2018'den, %40'tan.
- Sayıdan sonra çoğul eki gelmez: "5 şirket", "12 dönem".
- Ay ve gün adları belirli bir tarih bildirmiyorsa küçük yazılır: "mart enflasyonu nisan başında açıklanır"; "3 Nisan 2026".
- "de/da" ve "ki" bağlaçları ayrı yazılır. Soru eki ayrı yazılır: "güncel mi".
- Büyük/küçük harf dönüşümünde Türkçe kuralı kullanılır (i → İ, ı → I). Kodda `toLocaleUpperCase("tr")`.

## 3. Hitap ve arayüz

- Okura "siz" diye hitap edilir; MCP açıklamaları da böyledir. Skill belgelerinde yapay zekâya verilen yönergeler "sen"
  kipinde yazılır. Samimi dil, ünlem ve mecaz kullanılmaz.
- Düğme, yapılacak işi söyler: "Paneli oluştur", "Denetimi başlat".
- Başlık ne bulunacağını söyler. Açıklama başlığı tekrar etmez.
- Hata mesajı üç şeyi verir: ne oldu, neden, ne yapılmalı. Suçlayıcı ya da belirsiz ifade kullanılmaz.
- Boş ekran bir sonraki adımı gösterir: "Bir tablo seçip \"Analiz et\" düğmesine basın."

## 4. Terimler

Tek kavrama tek sözcük kullanılır. Yerleşik Türkçesi olan terim Türkçe yazılır; iş dilinde yerleşmiş terim İngilizce kalır
ve terim sözlüğünde açıklanır.

| Kullanın | Kullanmayın |
|---|---|
| şirket (marka düzeyindeki kaynakta: marka; banka gruplarında: grup) | oyuncu |
| incelenen şirket | odak oyuncu |
| güncellenmeyen seri | stale seri, bayat seri |
| eksik veri, eksik değer | missing value |
| eksik veri doldurma | imputation |
| yapısal kırılma | structural break |
| durağanlık, durağan olmayan | stationarity, non-stationary |
| birim kök | unit root |
| çarpıklık, basıklık, kalın kuyruk | skewness, kurtosis, heavy tail |
| ikame korelasyonu | substitution correlation |
| yayın gecikmesi | publication lag |
| kapsama oranı | coverage |
| gecikme, hareketli ortalama | rolling mean |
| kukla değişken | dummy |
| bağlantı testi | healthcheck |
| sütun | kolon |
| segment dağılımı | segment karması |
| yapay zekâ aracı | AI aracı |
| korelasyon analizi, kovaryans analizi (yöntemin adı) | ilişki analizi |
| API anahtarı | API key |
| repo (GitHub; yerel veri deposu için: yerel depo) | GitHub anlamında depo |
| önbellek | cache |

İngilizce kalanlar: feature, outlier, panel, point-in-time, look-ahead bias, leakage, winsorize, shift-share, proxy,
momentum, z-score, trend, segment, ML, HHI, CR3/CR5, TTM. Kodlar, alan adları, komutlar ve dosya adları çevrilmez.

## 5. İçerik kalitesi

- Her rakam dönem, birim ve kaynakla verilir. Yüzde (%) ile yüzde puan (puan) ayrılır; sayılar Türkçe biçimdedir (%31,5).
- Ölçülen, hesaplanan ve tahmin edilen değer birbirinden ayrı yazılır. Veri yoksa "veri yok" denir; boşluk doldurulmaz.
- Kanıtı olmayan iddia yazılmaz. "En kapsamlı", "en güvenilir" gibi sıfatlar ölçüm ister.
- Kalıp dil kullanılmaz:
  - karşıtlık kalıbı ("Sadece bir araç değil, bir çözüm"),
  - olumsuzluk sıralaması ("Kurulum yok, bekleme yok"),
  - kendi sorduğunu yanıtlama ("Sonuç mu? Daha iyi model."),
  - art arda üç sıfat ("hızlı, kolay ve güvenilir"),
  - klişe çağrı ("fark yaratın", "bir üst seviyeye taşıyın"),
  - gereksiz vurgu ("gerçekten", "son derece").
- Rakip testi: cümle başka bir ürünün adıyla da doğru kalıyorsa somut bir ayrıntı ekleyin.

## 6. Arama motorları için yazım (README, repo açıklaması, yayımlanan sayfalar)

Panel yalnızca kullanıcının bilgisayarında çalışır; bu bölüm herkese açık metinler içindir.

- Sayfada tek bir ana başlık (H1) bulunur; ürünün adını ve işini söyler. Kapsam "Türkiye'deki çeşitli sektörlerin
  verileri" ve kaynak adlarıyla anlatılır; "Türkiye için" kalıbı ve "ücretsiz" vurgusu kullanılmaz. Veriye "açık
  kaynaklı" denmez (açık kaynaklı olan koddur); "kamuya açık yayımlanan veri" denir.
- İlk paragraf ürünün ne olduğunu tek cümlede anlatır; aranacak ifadeler (veri kaynakları, makine öğrenmesi, pazar payı,
  TCMB EVDS, TÜİK, ML'e hazır panel, MCP) cümlenin doğal parçasıdır. Aynı ifade yığılmaz.
- Alt başlıklar okurun işini söyler: "Yapay zekâ aracınıza bağlayın", "Pazar payı hesaplama".
- Bağlantı metni gideceği yeri anlatır; "buraya tıklayın" yazılmaz.
- Tablo ve listeler karşılaştırılan şeyler için kullanılır; düz anlatım paragraf olur.
- Repo açıklaması ve paket anahtar kelimeleri README ile aynı terimleri kullanır.

Rapor düzeni ve örnek cümleler: market-share skill'indeki `references/report-guide.md`.
