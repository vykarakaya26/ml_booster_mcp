---
name: feature-engineering
description: "Sektöre özgü feature'ları mlbooster MCP araçlarıyla üretir ve leakage olmadan ön seçim yapar. Kullanıcı gecikme, hareketli istatistik, sektör hesabı, takvim ya da olay feature'ı veya feature seçimi istediğinde kullanın."
---

# Feature üretimi ve seçimi

## Akış

1. Hedef sütunu, tahmin ufkunu (`horizon`, ay) ve eğitim penceresinin sonunu (`train_end`) öğrenin. Verilmediyse sorun.
2. Hedefin panelde olup olmadığını `build_panel(sector)` sonucundaki `features` listesinden kontrol edin.
3. `engineer_features(sector, target, horizon, train_end)` çağırın.
4. Sonucu üç grupta anlatın: seçilen feature'lar, elenenler ve elenme nedeni, girdisi eksik olduğu için hesaplanamayanlar.
5. Seçilen her feature için sıra korelasyonu, q değeri ve alt dönem istikrarını verin. Hedefin kendi geçmişinden türeyenleri
   ayrıca belirtin.

## Kurallar

- Ön eleme bir ilişki taramasıdır; neden-sonuç ya da model başarısı kanıtı değildir.
- Kısa dönemde az feature seçilmesi olağandır; daha uzun bir başlangıç tarihi önerin.
- Etkiyi kullanıcı kendi ML aracında ölçer. Forecast ve model karşılaştırması kapsam dışıdır.

Üretilen türler `references/feature-catalog.md`, sektör hesapları `references/sector-features.md` dosyasındadır.

Başvuru belgelerinde komut satırı örneği görürseniz aynı işi yapan MCP aracını kullanın.
