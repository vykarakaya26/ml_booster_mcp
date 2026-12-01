---
name: data-prep
description: "Sektör paneli için dağılıma dayalı ve leakage olmadan uygulanan ön işleme planını mlbooster MCP araçlarıyla çıkarır. Kullanıcı veriyi modele hazırlamak, ölçeklemek, eksik veri doldurmak ya da outlier işlemek istediğinde kullanın."
---

# Ön işleme planı

## Akış

1. Hedef sütunu ve eğitim penceresinin sonunu (`train_end`, YYYY-AA-GG) öğrenin. Verilmediyse sorun; tahmin etmeyin.
2. Model ailesini sorun ya da `model_family="linear"` ile ilerleyip bunu belirtin.
3. `prepare_panel(sector, target, train_end, model_family, start)` çağırın.
4. Her feature için seçilen adımları sayısal gerekçesiyle özetleyin: eksik veri doldurma, fark alma, winsorize etme ya da
   işaretleme, log ya da Yeo–Johnson dönüşümü, scaling.

## Kurallar

- Parametreler yalnızca eğitim penceresinden tahmin edilir; bunu çıktıda söyleyin.
- Hedef sütunun dağılımı değiştirilmez.
- Test dönemine bakarak karar önermeyin. Model eğitimi ve forecast kapsam dışıdır.

Yöntemin ayrıntısı `references/preprocessing-guide.md`, dil `references/yazim-rehberi.md` dosyasındadır.

Başvuru belgelerinde komut satırı örneği görürseniz aynı işi yapan MCP aracını kullanın.
