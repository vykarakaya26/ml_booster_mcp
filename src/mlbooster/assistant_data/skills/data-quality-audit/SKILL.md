---
name: data-quality-audit
description: "Bir sektör panelinin veri kalitesini mlbooster MCP araçlarıyla denetler: güncellenmeyen seri, eksik veri, outlier, yapısal kırılma ve yüksek korelasyon. Kullanıcı verinin güvenilir olup olmadığını sorduğunda kullanın."
---

# Veri kalitesi denetimi

## Akış

1. Sektör belli değilse `list_sectors` sonucunu gösterip sorun.
2. `audit_panel(sector, start, end)` çağırın. Denetim aylık panel üzerinde çalışır.
3. Bulguları kritik, uyarı ve bilgi sırasıyla verin. Her bulguda feature adı, ay, değer ve ölçüt bulunur.
4. Güncellenmeyen seri için `find_series`, katalogda yoksa `search_series` ve `discover_series` ile güncel kod arayın. Kodu
   `set_feature_series` ile yalnızca kullanıcı onaylarsa bağlayın.
5. Eksik erişim bilgisi yüzünden atlanan feature'ları ayrı listeleyin.

## Çıktı

Tablo: bulgu, etkilenen sütun ve dönem, önem derecesi, önerilen işlem. Ardından modeli etkileyecek ilk üç sorun.

## Kurallar

- Veri silmeyi önermeyin; outlier'ı işaretleyin ve olası nedenini kanıtıyla yazın.
- Yapısal kırılma bir olayla eşleşiyorsa bunu eşleşme olarak anlatın, neden olarak değil.

Denetim ölçütleri `references/checks.md`, dil `references/yazim-rehberi.md` dosyasındadır.
