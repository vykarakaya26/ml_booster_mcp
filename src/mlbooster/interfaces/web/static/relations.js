// Relations between features (CRISP-DM: data understanding). All numbers come from the server; this file only shows them.
import { barChart, scatterChart } from "./charts.js";
import { heatmap, heatLegend } from "./heatmap.js";

const MEASURES = {
  pearson: ["Pearson", "Doğrusal ilişkinin yönü ve gücü (−1 ile +1 arası)."],
  spearman: ["Spearman", "Sıraya dayalı korelasyon. Tek yönlü ama doğrusal olmayan ilişkiyi de yakalar ve outlier'lardan daha az etkilenir."],
  distance: ["Mesafe", "Mesafe korelasyonu (0 ile 1 arası). Doğrusal olmayan bağımlılığı da görür, yön göstermez."],
  partial: ["Kısmi", "Diğer feature'lar sabit tutulduğunda iki feature arasında kalan ilişki."],
  recent: ["Son 36 ay", "Yalnızca son 36 ayın Pearson korelasyonu. Bütün döneme göre belirgin fark, ilişkinin değiştiğini gösterir."],
  covariance: ["Kovaryans", "İki feature'ın birlikte değişimi, kendi birimleriyle. Renk korelasyona göredir; böylece farklı ölçekler karşılaştırılabilir."],
};
const NONLINEAR_GAP = 0.2;
const FLIP_GAP = 0.4;
const VIF_HIGH = 10;
const VIF_WATCH = 5;

export function relationsView(ui) {
  const { h, fill, num, nf, monthName, postJSON, busy, scope, scopeKey, sectorMap, labelOf, table, tile, status, viewHead,
    summary, stampBar, stampTime, sourcesOf, emptyState, todo, skippedAdvice, term, valueText, savePrefs, loadPrefs, reading, cache } = ui;

  return async (root) => {
    const sector = document.querySelector("#sector").value;
    const m = await sectorMap(sector);
    const info = m.feature_info;
    const form = h("select", { "aria-label": "Seri biçimi" },
      [["stationary", "Durağanlaştırılmış (önerilen)"], ["panel", "Paneldeki değerler"]].map(([v, l]) => h("option", { value: v, selected: (loadPrefs().relationForm || "stationary") === v }, l)));
    const run = h("button", { type: "button" }, "Korelasyon ve kovaryansı hesapla");
    const out = h("div", { class: "stack" });
    const key = () => scopeKey({ form: form.value });

    const render = (d) => {
      const n = d.features.length;
      const name = (f) => labelOf(m, f);
      const numbered = d.features.map((f, i) => ({ label: `${i + 1}. ${name(f)}`, hint: `${name(f)} (${f})` }));
      const heads = d.features.map((f, i) => ({ label: String(i + 1), hint: name(f) }));
      const matrix = d.matrices;
      const two = (v) => (Math.abs(v) < 0.005 ? "0" : nf(2).format(v)); // no "-0"
      const pairs = [];
      for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) pairs.push({ i, j, r: matrix.pearson[i][j], dist: matrix.distance[i][j], recent: matrix.recent[i][j] });
      const strongest = pairs.reduce((best, p) => (Math.abs(p.r) > Math.abs(best.r) ? p : best), pairs[0]);
      const high = d.vif.filter((v) => v === null || v > VIF_HIGH).length;
      const nonlinear = pairs.filter((p) => p.dist - Math.abs(p.r) >= NONLINEAR_GAP).sort((a, b) => b.dist - Math.abs(b.r) - (a.dist - Math.abs(a.r)));
      const changed = pairs.filter((p) => p.recent !== null && Math.abs(p.recent - p.r) >= FLIP_GAP).sort((a, b) => Math.abs(b.recent - b.r) - Math.abs(a.recent - a.r));
      const pairName = (p) => `${name(d.features[p.i])} ve ${name(d.features[p.j])}`;

      // --- matrix + pair detail
      let measure = MEASURES[loadPrefs().measure] ? loadPrefs().measure : "pearson";
      let shrunk = false;
      const matrixBox = h("div", { class: "stack" });
      const detail = h("div", { class: "stack" });
      const showPair = (i, j) => {
        const [a, b] = [d.features[i], d.features[j]];
        const points = d.dates.map((date, k) => ({ date, x: d.columns[a][k], y: d.columns[b][k] })).filter((p) => p.x !== null && p.y !== null);
        const cell = (label, v, sub) => tile(label, v === null ? "—" : two(v), sub);
        const form_ = (f) => (d.differenced.includes(f) ? (v) => num(v, 2) : (v) => valueText(info[f], v));
        fill(detail,
          h("h3", {}, i === j ? name(a) : pairName({ i, j })),
          h("div", { class: "pair" },
            h("div", { class: "tiles compact" },
              cell("Pearson", matrix.pearson[i][j]), cell("Spearman", matrix.spearman[i][j]), cell("Mesafe", matrix.distance[i][j]),
              cell("Kısmi", matrix.partial[i][j]), cell("Son 36 ay", matrix.recent[i][j]),
              tile("Kovaryans", num(matrix.covariance[i][j], 4), `shrinkage ile ${num(matrix.covariance_shrunk[i][j], 4)}`)),
            scatterChart({ points, xName: name(a), yName: name(b), xFormat: form_(a), yFormat: form_(b) })),
          d.differenced.includes(a) || d.differenced.includes(b) ? h("p", { class: "caption" }, "Fark alınan serilerde noktalar bir önceki aya göre değişimi gösterir.") : null,
          reading(d.comments.pairs[`${Math.min(i, j)}-${Math.max(i, j)}`]));
      };
      const drawMatrix = () => {
        const cov = measure === "covariance";
        const values = matrix[cov && shrunk ? "covariance_shrunk" : measure];
        const scale = (r, c) => Math.sqrt(values[r][r] * values[c][c]);
        const tabs = h("div", { class: "segmented", role: "group", "aria-label": "Ölçü" }, Object.entries(MEASURES).map(([k, [label]]) =>
          h("button", { type: "button", "aria-pressed": String(k === measure), onclick: () => { measure = k; savePrefs({ measure: k }); drawMatrix(); } }, label)));
        fill(matrixBox, tabs, h("p", { class: "caption" }, MEASURES[measure][1]),
          cov ? h("label", { class: "check" }, h("input", { type: "checkbox", checked: shrunk, onchange: (e) => { shrunk = e.target.checked; drawMatrix(); } }),
            h("span", {}, term("shrinkage", "Shrinkage (Ledoit-Wolf) uygula"), h("small", {}, `katsayı ${two(d.shrinkage)}`))) : null,
          measure === "partial" && d.partial_from_shrunk ? h("p", { class: "caption" }, "Korelasyon matrisi tekile yakın olduğu için kısmi korelasyon shrinkage uygulanmış matristen hesaplandı.") : null,
          heatmap({
            caption: `${MEASURES[measure][0]} matrisi`, rows: numbered, cols: heads, compact: n > 14,
            value: (r, c) => values[r][c], colour: cov ? (r, c) => values[r][c] / scale(r, c) : undefined,
            text: (v) => (cov ? num(v, 3) : two(v)), diverging: measure !== "distance", high: 1,
            tip: (r, c) => `${name(d.features[r])} × ${name(d.features[c])}: ${values[r][c] === null ? "veri yok" : cov ? num(values[r][c], 4) : two(values[r][c])}`,
            onCell: showPair,
          }),
          measure === "distance" ? heatLegend({ low: "0", high: "1", diverging: false }) : heatLegend({ low: "−1", high: "+1", mid: "orta: sıfır" }),
          reading(d.comments.measures[measure]));
      };
      drawMatrix();
      if (strongest) showPair(strongest.i, strongest.j);

      // --- redundancy: VIF and principal components
      const vifRows = d.features.map((f, i) => ({ f, v: d.vif[i] })).sort((a, b) => (b.v ?? Infinity) - (a.v ?? Infinity));
      const vifState = (v) => (v === null || v > VIF_HIGH ? status("crit", "Yüksek") : v > VIF_WATCH ? status("warn", "İncele") : status("ok", "Düşük"));
      const components = d.loadings[0]?.length || 0;

      // --- lead and lag
      const target = h("select", { "aria-label": "Hedef feature" }, d.features.map((f) => h("option", { value: f }, name(f))));
      target.value = strongest ? d.features[strongest.i] : d.features[0];
      const lagBox = h("div", { class: "stack" });
      const drawLags = () => {
        const drivers = Object.entries(d.lags[target.value])
          .map(([f, values]) => ({ f, values, peak: values.reduce((best, v, k) => (v !== null && Math.abs(v) > Math.abs(values[best] ?? 0) ? k : best), 0) }))
          .sort((a, b) => Math.abs(b.values[b.peak] ?? 0) - Math.abs(a.values[a.peak] ?? 0));
        fill(lagBox,
          heatmap({
            caption: `Gecikmeli korelasyon, hedef: ${name(target.value)}`,
            rows: drivers.map((x) => ({ label: name(x.f), hint: x.f })), cols: Array.from({ length: drivers[0]?.values.length || 0 }, (_, k) => ({ label: String(k), hint: `${k} ay gecikme` })),
            value: (r, c) => drivers[r].values[c], text: two, high: 1,
            tip: (r, c) => `${name(drivers[r].f)}, ${c} ay önce: ${drivers[r].values[c] === null ? "veri yok" : two(drivers[r].values[c])}`,
          }),
          heatLegend({ low: "−1", high: "+1", mid: "sütunlar: kaç ay önceki değer" }),
          reading(d.comments.lags[target.value]));
      };
      target.addEventListener("change", drawLags);
      drawLags();

      const nextSteps = [
        high ? `VIF değeri yüksek ${high} feature var. Aynı bilgiyi taşıyanlardan birini çıkarın ya da birleştirin.` : null,
        nonlinear.length ? "Doğrusal olmayan bağımlılık adaylarında dönüşüm deneyin; Pearson korelasyonuna bakarak bu feature'ları elemeyin." : null,
        changed.length ? "Son 36 ayda değişen korelasyonlar var. Eğitim dönemini seçerken yapısal kırılmaları dikkate alın." : null,
        "Eksik değer ve outlier işlemleri için \"mlbooster prep\", feature üretimi için \"mlbooster features\" komutunu kullanın.",
      ].filter(Boolean);
      const dropped = Object.entries(d.dropped);

      fill(out,
        summary(
          [h("strong", {}, `${n} feature, ${d.rows} aylık ortak dönemde karşılaştırıldı (${monthName(d.first)} – ${monthName(d.last)}).`),
            d.differenced.length ? ` Durağan görünmeyen ${d.differenced.length} seride bir önceki aya göre fark kullanıldı.` : d.stationary ? " Fark alınması gereken seri bulunmadı." : " Trendli seriler yanıltıcı yüksek korelasyon gösterebilir."],
          strongest ? `En güçlü korelasyon: ${pairName(strongest)} (r = ${two(strongest.r)}).` : null,
          high ? `VIF değeri ${VIF_HIGH} üzerinde olan ya da diğerlerinden tam türetilen feature sayısı: ${high}.` : "Güçlü çoklu doğrusal bağlantı görünmüyor.",
          dropped.length ? `Analize alınmayan: ${dropped.map(([f, why]) => `${name(f)} (${why === "short" ? "geçmişi kısa" : "sabit"})`).join(", ")}.` : null),
        h("div", { class: "tiles" },
          tile("Ortak dönem", d.rows, "ay", "Ölçüm"),
          tile("Yüksek VIF", high, `${n} feature içinde`, "Hesap"),
          tile("Bileşen sayısı", d.components_90, "değişkenliğin %90'ı için", "Hesap"),
          tile("Shrinkage katsayısı", two(d.shrinkage), "kovaryans tahmininde", "Hesap")),
        h("section", { class: "card" },
          h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Korelasyon ve kovaryans matrisi"), h("p", {}, "Benzer feature'lar yan yana dizilir. Ayrıntı için bir hücreye tıklayın."))),
          matrixBox),
        h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Seçili çift"), h("p", {}, "Bütün ölçüler ve saçılım grafiği."))), detail),
        nonlinear.length || changed.length ? h("div", { class: "grid-2" },
          nonlinear.length ? h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Doğrusal olmayan bağımlılık adayları"), h("p", {}, "Mesafe korelasyonu Pearson değerinden belirgin yüksek."))),
            table([{ label: "Çift", render: pairName }, { label: "Pearson", num: true, render: (p) => two(p.r) }, { label: "Mesafe", num: true, render: (p) => two(p.dist) }], nonlinear.slice(0, 8), { onRow: (p) => showPair(p.i, p.j) }),
            reading(d.comments.measures.distance)) : null,
          changed.length ? h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Değişen korelasyonlar"), h("p", {}, "Son 36 ay bütün dönemden belirgin farklı."))),
            table([{ label: "Çift", render: pairName }, { label: "Bütün dönem", num: true, render: (p) => two(p.r) }, { label: "Son 36 ay", num: true, render: (p) => two(p.recent) }], changed.slice(0, 8), { onRow: (p) => showPair(p.i, p.j) }),
            reading(d.comments.measures.recent)) : null) : null,
        h("div", { class: "grid-2" },
          h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, term("vif", "Çoklu doğrusal bağlantı (VIF)")), h("p", {}, `${VIF_WATCH} üzeri incelenir, ${VIF_HIGH} üzeri yüksektir.`))),
            table([{ label: "Feature", render: (r) => name(r.f) }, { label: "VIF", num: true, render: (r) => (r.v === null ? "tam bağımlı" : two(r.v)) }, { label: "Durum", render: (r) => vifState(r.v) }], vifRows, { scroll: true }),
            reading(d.comments.vif)),
          h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, term("pca", "Temel bileşenler (PCA)")), h("p", {}, "Her bileşenin açıkladığı değişkenlik payı."))),
            barChart(d.explained.slice(0, 8).map((v, k) => ({ label: `Bileşen ${k + 1}`, value: v * 100, highlight: k < d.components_90 })), { format: (v) => `%${nf(1).format(v)}` }),
            reading(d.comments.pca),
            h("h3", {}, "Yükler: feature ile bileşenin korelasyonu"),
            heatmap({ caption: "Temel bileşen yükleri", rows: d.features.map((f) => ({ label: name(f), hint: f })), cols: Array.from({ length: components }, (_, k) => ({ label: `B${k + 1}`, hint: `Bileşen ${k + 1}` })),
              value: (r, c) => d.loadings[r][c], text: two, high: 1, tip: (r, c) => `${name(d.features[r])}, bileşen ${c + 1}: ${two(d.loadings[r][c])}` }),
            reading(d.comments.loadings))),
        h("section", { class: "card" },
          h("div", { class: "card-head" }, h("div", {}, h("h2", {}, term("lead_lag", "Gecikmeli korelasyon")), h("p", {}, "Satırdaki feature'ın geçmiş değeri ile hedefin bugünkü değeri. Korelasyon neden sonuç ilişkisi göstermez.")),
            h("label", { class: "field" }, h("span", {}, "Hedef feature"), target)),
          lagBox),
        h("section", { class: "card" }, h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Sıradaki adım: veri hazırlama"), h("p", {}, "Bu sonuçlara göre yapılacaklar."))),
          h("ul", {}, nextSteps.map((s) => h("li", {}, s)))),
        todo("Panele eklenemeyen feature'lar", Object.entries(d.skipped_features).map(([f, r]) => skippedAdvice(m, f, r))),
        stampBar({ sources: sourcesOf(m), generated: stampTime(d.generated_at), period: `${monthName(d.first)} – ${monthName(d.last)}`, missing: dropped.length ? `${dropped.length} feature analize alınmadı` : "yok" }),
      );
    };

    run.addEventListener("click", () => busy(run, "Hesaplanıyor", async () => {
      savePrefs({ relationForm: form.value });
      const d = await postJSON("/api/relations", { ...scope(), stationary: form.value === "stationary" });
      cache.set(key(), d);
      render(d);
    }, out));
    const showCached = () => {
      const d = cache.get(key());
      if (d) render(d);
      else fill(out, emptyState("Korelasyon ve kovaryans henüz hesaplanmadı", "\"Korelasyon ve kovaryansı hesapla\" düğmesine basın. Panel henüz yoksa otomatik oluşturulur."));
    };
    form.addEventListener("change", showCached);

    fill(root,
      viewHead("CRISP-DM · 2. Veriyi anlama", `${m.sector.name}: korelasyon ve kovaryans analizi`, "Hangi feature'lar birlikte hareket ediyor, hangileri aynı bilgiyi taşıyor, hangisi diğerinden önce değişiyor? Bu ekran betimsel istatistik üretir; model kurmaz."),
      h("section", { class: "card" }, h("div", { class: "controls" }, h("label", { class: "field" }, h("span", {}, "Seri biçimi"), form), h("div", { class: "button-row" }, run)),
        h("p", { class: "caption" }, term("stationarity", "Durağanlaştırılmış"), " biçimde birim kök taşıyan ya da çok kalıcı serilerin bir önceki aya göre farkı alınır. Böylece ortak trendden doğan yanıltıcı korelasyon azalır.")),
      out);
    showCached();
  };
}
