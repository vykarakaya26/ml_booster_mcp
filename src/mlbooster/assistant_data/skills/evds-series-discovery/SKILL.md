---
name: evds-series-discovery
description: "TCMB EVDS'de güncel seri kodunu mlbooster MCP araçlarıyla bulur, doğrular ve istenirse bir sektör feature'ına bağlar. Kullanıcı bir verinin kodunu, kaynağını ya da güncel karşılığını aradığında kullanın."
---

# Seri bulma ve bağlama

## Akış

1. Önce `find_series(text)` ile bütün kaynakların kataloğunda arayın.
2. Katalogda yoksa `search_series(text)` ile EVDS veri grubunu, `discover_series(datagroup)` ile grubun serilerini bulun.
3. Adayları kod, ad, frekans, birim ve son gözlem tarihiyle gösterin. Arşiv gruplarını ve güncellenmeyen serileri belirtin.
4. `fetch_series(series=[kod], start=...)` ile seçilen kodu canlı doğrulayın.
5. Kullanıcı onaylarsa `set_feature_series(sector, feature, series, ...)` ile bağlayın. Yeni feature için `create=true` verin.
   Yayın gecikmesini biliyorsanız `publication_lag_days` ile yazın; bilmiyorsanız tahmin etmeden sorun.

## Kurallar

- Kodu hafızadan yazmayın; yalnızca araç sonucundaki kodu kullanın.
- Bağlantı kullanıcının yerel override dosyasına yazılır; paket kataloğu değişmez.

Arama ipuçları `references/search-tips.md` dosyasındadır.
