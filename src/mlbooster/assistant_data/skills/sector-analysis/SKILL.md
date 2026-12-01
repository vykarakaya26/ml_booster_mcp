---
name: sector-analysis
description: "Bir sektörün veri haritasını, feature panelini ve veri kalitesi denetimini yalnızca mlbooster MCP araçlarıyla çıkarır. Kullanıcı bir sektör için analiz, rapor, makro görünüm, veri listesi ya da modele hazır veri istediğinde kullanın."
---

# Sektör analizi

Her rakam bu akışta çağırdığınız araçların sonucundan gelir ve dönem, birim, kaynakla yazılır. Veri yoksa "veri yok" deyin.

## Akış

1. `list_sectors` ile sektör kimliğini bulun. Sektör listede yoksa en yakın sektörü önerin ve farkı söyleyin.
2. `list_sources(sector)` ile kaynakların durumunu alın. `usable=false` olan kaynak için `credentials_missing` alanındaki değişken
   adlarını söyleyin; değerleri `~/.mlbooster/.env` dosyasına kullanıcı yazar. Anahtarı sohbete istemeyin.
3. Amaç, hedef değişken ve dönem belli değilse tek seferde en fazla üç kısa soru sorun. Yanıt yoksa son beş yıl ve aylık
   frekansla ilerleyin ve bunun sizin seçiminiz olduğunu belirtin.
4. `show_map(sector)` ile feature'ları ve kaynaklarını gösterin.
5. `build_panel(sector, start, freq, raw)` ile paneli üretin. Ham serileri isterse `raw="features"` ya da `raw="all"` verin.
   `skipped` alanındaki her feature'ı nedeniyle not edin.
6. `audit_panel(sector, start)` ile güncellenmeyen serileri, eksik veriyi, outlier'ları ve yapısal kırılmaları denetleyin.
7. Hedef değişken panelde yoksa bunu ilk bulgu olarak yazın ve hangi modelin kurulamayacağını açıkça söyleyin.

## Çıktı

- Üç ile beş satırlık özet: en önemli bulgu, veri durumu, panelin kapsamı.
- Veri kalitesi bulguları: kritik, uyarı, bilgi sırasıyla; her biri için yapılacak iş.
- Sınırlar: atlanan feature'lar, eksik erişim bilgileri, kısa dönemler.
- Sonraki adım: `data-prep` ve `feature-engineering` yönergeleri.

## Kurallar

- Point-in-time: bir ayın satırı yalnızca o ayın sonunda bilinen veriyi içerir.
- İlişkiyi neden-sonuç gibi sunmayın. Forecast, model eğitimi ve yatırım tavsiyesi kapsam dışıdır.
- Kaynak atfını yazın; lisans koşulu için `describe_source` sonucuna bakın.

Yorum yapısı için `references/analysis-playbook.md`, hedef değişken önerileri için `references/targets.md`, dil için
`references/yazim-rehberi.md` belgesini `get_skill` ile okuyun.

Başvuru belgelerinde komut satırı örneği görürseniz aynı işi yapan MCP aracını kullanın.
