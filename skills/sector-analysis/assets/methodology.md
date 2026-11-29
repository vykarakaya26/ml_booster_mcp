## Veri ve point-in-time takvim
- Veriler resmi kaynaklardan (öncelikle TCMB EVDS) kullanıcının kendi API anahtarıyla çekilir; her çekim ayrı bir vintage olarak saklanır.
- Panel aylık dönem sonu takvimini kullanır. Her gözlem, **dönem sonu + yayın gecikmesi** tarihinin düştüğü ayın satırına yazılır. Bu nedenle bir ayın satırında yalnızca o ayın sonunda bilinen veri bulunur (look-ahead yok).
- Günlük seriler aylık ortalamaya, akım seriler toplama indirgenir; tamamlanmamış son ay atılır. Çeyreklik seriler yalnızca ileriye doğru doldurulur (forward fill).
- Enflasyon düzeltmesi gerekiyorsa deflator, TÜFE'nin aylık değişimlerinden chain-link yöntemiyle elde edilir; 2025=100 baz değişikliği seriyi kırmaz.

## Dönüşümler
- `log_diff`: aylık log değişim (≈ % değişim / 100). Kur gibi seviyesi sürekli artan serilerde kullanılır.
- `yoy_pct`: 12 aylık % değişim. Enflasyon gibi mevsimsellik içeren serilerde kullanılır.
- `level`: seviye (faiz oranları, endeksler).

## Sınırlar
- Audit'teki yapısal kırılma eşleştirmesi bilinen şok tarihlerine yakınlığa dayanır; nedensellik iddiası değildir.
- Rapor veri ve feature'larla sınırlıdır; forecast ve model karşılaştırması kapsam dışıdır.
- Katalogda durumu "reported" olan kaynakların henüz provider'ı yoktur; bu kaynaklar haritada görünür ama panele girmez.
- Proxy pazar payları (KAP gelirleri, arama ilgisi) gerçek pazar payı değildir.
