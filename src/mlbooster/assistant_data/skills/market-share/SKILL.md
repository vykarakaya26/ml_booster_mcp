---
name: market-share
description: "Bir marka, şirket ya da sektör için pazar payı ve rakip analizini mlbooster MCP araçlarıyla yapar. Kullanıcı pay, sıra, rakip, yoğunlaşma ya da kendi satış tablosunun analizini istediğinde kullanın."
---

# Pazar payı ve rakip analizi

## Akış

1. Marka ya da şirket adı verildiyse `analyze_brand(query)` ile başlayın. İlk çağrı birkaç dakika sürebilir.
   - `ambiguous`: adayları gösterin, seçilen kimliği `choice` ile yeniden gönderin.
   - `not_found`: pay yazmayın; sektör adaylarını ve kullanılabilecek veriyi aktarın.
2. Sektör ya da banka grubu payı için `describe_source` ile pay serisini bulup `analyze_source_market_share(source, series)`
   çağırın.
3. Kullanıcı kendi tablosunu verirse `analyze_market_share(records, ...)` kullanın; pazar toplamı `TOPLAM` satırlarıyla gelir.
4. Modele veri istenirse `build_brand_features(query)` ile aylık point-in-time panel üretin.
5. Yayımlanmış pay bulgusu yalnızca kullanıcı isterse aranır: `share-research` yönergesini izleyin.

## Çıktı

Pay ve sıra (dönemiyle), trend, yoğunlaşma (HHI, CR-k), gerekçeli rakip seti, pay kazanan ve kaybedenler, kaynak ve lisans notu.

## Kurallar

- Hesaplanan pay ile web'de yayımlanmış bulguyu ayrı bölümlerde verin; ortalamalarını almayın.
- Proxy olan seriyi pazar payı gibi sunmayın; kapsama oranını yazın.
- Arama ilgisi (Google Trends) pazar payı değildir ve kullanıcı istemeden sorgulanmaz.

Yöntem `references/methodology.md`, rakip seti ölçütleri `references/competitor-framework.md`, kaynaklar
`references/data-sources.md` dosyasındadır.
