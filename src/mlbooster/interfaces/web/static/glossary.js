// Glossary: one or two plain Turkish sentences per term used in the panel (writing guide: skills/_shared/references/yazim-rehberi.md).
// Keys are referenced by the "?" buttons; the drawer lists them sorted by term.
export const GLOSSARY = {
  collinearity: {
    term: "Yüksek korelasyon (collinearity)",
    text: "İki feature'ın neredeyse aynı bilgiyi taşımasıdır. İkisi birlikte kullanılırsa regresyon katsayıları kararsızlaşır; birini çıkarabilirsiniz.",
  },
  coverage_share: {
    term: "Kapsama oranı",
    text: "Tabloda yer alan şirketlerin toplamının pazar toplamına oranıdır. Bu oran %80'in altındaysa paylar pazarın yalnızca bir bölümünü anlatır.",
  },
  cr_k: {
    term: "CR3 / CR5",
    text: "En büyük 3 ya da 5 şirketin toplam pazar payıdır. HHI bütün şirketlerin dağılımına, CR3 ve CR5 yalnızca en büyüklere bakar.",
  },
  diff: {
    term: "Aylık fark",
    text: "Bir önceki aya göre değişimdir ve serinin kendi birimiyle verilir; faiz serilerinde yüzde puan olarak okunur.",
  },
  equivalent_players: {
    term: "Eşdeğer şirket sayısı",
    text: "10.000 / HHI ile hesaplanır; aynı yoğunlaşmayı kaç eşit paylı şirketin yaratacağını gösterir. HHI 2.500 olan bir pazar, dört eşit şirketli bir pazar kadar yoğundur.",
  },
  feature: {
    term: "Feature",
    text: "Modelin tahmin yaparken kullandığı girdi serisidir. Örneğin kredi hacmi modelinde politika faizi ve enflasyon birer feature'dır.",
  },
  heavy_tail: {
    term: "Kalın kuyruk",
    text: "Dağılımın uçlarında normal dağılıma göre daha çok gözlem bulunmasıdır; şok dönemlerinin sık yaşandığını gösterir.",
  },
  hhi: {
    term: "HHI",
    text: "Herfindahl–Hirschman endeksi, yüzde payların karelerinin toplamıdır (0–10.000). AB Yatay Birleşme Rehberi'ne göre 1.000'in altı düşük, 1.000–2.000 arası orta, 2.000'in üstü yüksek yoğunlaşmadır.",
  },
  lag: {
    term: "Gecikme (lag)",
    text: "Bir serinin geçmiş bir dönemdeki değeridir. Örneğin 3 dönem gecikme, üç dönem önceki değeri verir.",
  },
  level: {
    term: "Düzey",
    text: "Serinin dönüşüm uygulanmamış kendi değeridir; örneğin politika faizi için %37,0.",
  },
  log_diff: {
    term: "Aylık değişim (log)",
    text: "Bir önceki aya göre logaritmik değişimdir. Küçük değerlerde yüzde değişime yakındır: 0,02 yaklaşık %2 artış, −0,03 yaklaşık %3 düşüş demektir.",
  },
  look_ahead: {
    term: "Look-ahead bias",
    text: "Bir dönemin satırında, o tarihte henüz yayımlanmamış bir bilginin yer almasıdır. Böyle bir veriyle eğitilen model olduğundan başarılı görünür.",
  },
  market_share: {
    term: "Pazar payı",
    text: "Bir şirketin satış, prim ya da abone sayısı gibi bir değerinin pazar toplamına oranıdır. Tabloda TOPLAM (ya da TOTAL) satırı yoksa listedeki şirketlerin toplamı kullanılır.",
  },
  missing: {
    term: "Eksik veri",
    text: "Panelde değeri olmayan dönemlerdir. Oran yüksekse model bu dönemleri atmak ya da eksikleri doldurmak zorunda kalır.",
  },
  outlier: {
    term: "Outlier",
    text: "Medyan ve MAD'e göre serinin olağan dağılımından çok uzakta kalan gözlemdir. Gerçek bir şok da veri hatası da olabilir; incelemeniz gerekir.",
  },
  panel: {
    term: "Panel",
    text: "Her satırı bir dönem, her sütunu bir feature olan tablodur. ML modelleri doğrudan bu tabloyla eğitilebilir.",
  },
  point_in_time: {
    term: "Point-in-time",
    text: "Her değerin yayımlandığı aya yazılmasıdır. Mart enflasyonu nisan başında açıklandığı için panelde nisan satırında görünür; böylece look-ahead bias oluşmaz.",
  },
  pp: {
    term: "Yüzde ve yüzde puan",
    text: "Faiz %40'tan %45'e çıktığında artış 5 yüzde puandır; oransal artış ise %12,5'tir. Raporlarda ikisi ayrı gösterilir.",
  },
  publication_lag: {
    term: "Yayın gecikmesi",
    text: "Bir dönemin verisinin, dönem bittikten kaç gün sonra açıklandığıdır. Panel her değeri bu süre kadar ileri kaydırır.",
  },
  real: {
    term: "Reel değer",
    text: "Enflasyondan TÜFE ile arındırılmış değerdir; nominal artışın ne kadarının fiyatlardan geldiğini ayırmanızı sağlar.",
  },
  share_trend: {
    term: "Pay trendi",
    text: "Seçilen dönemdeki paylara uydurulan doğrusal trenddir. Eğim yılda en az 0,2 puan ve |t| ≥ 2 ise şirketin anlamlı biçimde pay kazandığı ya da kaybettiği kabul edilir.",
  },
  shift_share: {
    term: "Shift-share",
    text: "İncelenen şirketin toplam pay değişimini ikiye ayırır: segment içi pay etkisi ve segment dağılımı etkisi. İkisinin toplamı değişime eşittir.",
  },
  stale: {
    term: "Güncellenmeyen seri",
    text: "Son gözlemi beklenenden eski olan seridir. Kaynak yayını durdurmuş ya da seri kodunu değiştirmiş olabilir.",
  },
  shrinkage: {
    term: "Shrinkage (Ledoit-Wolf)",
    text: "Az gözlemle hesaplanan kovaryans matrisini daha kararlı bir hedefe doğru çeker. Katsayı 0 ile 1 arasındadır; büyük değer, örneklem tahmininin gürültülü olduğunu gösterir.",
  },
  vif: {
    term: "Varyans büyütme faktörü (VIF)",
    text: "Bir feature'ın diğer feature'ların tamamıyla ne kadar açıklandığını gösterir. 1 bağımsızlık demektir; 10'un üzeri güçlü çoklu doğrusal bağlantıya işaret eder.",
  },
  pca: {
    term: "Temel bileşen analizi (PCA)",
    text: "Feature'lardaki ortak değişkenliği birbirinden bağımsız bileşenlere ayırır. Az sayıda bileşen değişkenliğin büyük bölümünü açıklıyorsa feature'lar benzer bilgi taşıyordur.",
  },
  lead_lag: {
    term: "Öncü ve gecikmeli ilişki",
    text: "Bir serinin birkaç ay önceki değerinin başka bir serinin bugünkü değeriyle korelasyonudur. Sıralamayı gösterir, neden sonuç ilişkisi kanıtlamaz.",
  },
  stationarity: {
    term: "Durağanlık",
    text: "Serinin ortalamasının ve varyansının zaman içinde sabit kalmasıdır. Durağan olmayan seriler genellikle fark ya da yıllık değişim alınarak modellenir.",
  },
  structural_break: {
    term: "Yapısal kırılma",
    text: "Serinin ortalamasının bir tarihten sonra kalıcı biçimde değiştiği noktadır. Kur şoku ya da politika değişikliği gibi bilinen bir olaya denk geliyorsa olayın adı gösterilir.",
  },
  substitution: {
    term: "İkame korelasyonu",
    text: "İncelenen şirketin pay değişimleri ile bir rakibinkiler arasındaki korelasyondur. Güçlü ve negatifse kazanılan pay o rakipten geliyor olabilir (en az 12 gözlem ve |r| ≥ 2/√n koşuluyla; neden-sonuç ilişkisini kanıtlamaz).",
  },
  ttm: {
    term: "TTM (son 12 ay toplamı)",
    text: "Payın son 12 ayın toplamı üzerinden hesaplanmasıdır. Mevsimselliği giderir; en az iki yıllık aylık ya da çeyreklik akım verisinde otomatik seçilir.",
  },
  yoy_pct: {
    term: "Yıllık değişim (%)",
    text: "Geçen yılın aynı ayına göre yüzde değişimdir; mevsim etkisini büyük ölçüde giderir.",
  },
};
