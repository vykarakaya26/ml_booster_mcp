// Derived features of the panel: sector recipes, transforms and the screening against a target. All numbers come from
// the server; this file only shows them.

const FAMILIES = {
  base: "Panel değişkeni", indicator: "Gösterge", sector_recipe: "Sektöre özel", lag: "Gecikme",
  rolling_mean: "Hareketli ortalama", rolling_std: "Hareketli standart sapma", momentum: "Momentum",
  acceleration: "İvme", zscore: "z-score", ewm: "Üstel ağırlıklı ortalama", calendar: "Takvim", event: "Olay",
};

export function derivedView(ui) {
  const { h, fill, num, nf, monthName, postJSON, api, busy, scope, scopeKey, table, tile, status, emptyState, reading,
    downloadBlob, savePrefs, loadPrefs, cache } = ui;

  // `names`: readable names of the panel columns; `targets`: the columns a screening can be run against.
  return ({ sector, names, targets }) => {
    const saved = loadPrefs()[`target:${sector}`];
    const target = h("select", { "aria-label": "Hedef" },
      h("option", { value: "" }, "Hedef yok (yalnızca üret)"),
      targets.map((f) => h("option", { value: f, selected: saved === f }, names[f] || f)));
    const horizon = h("select", { "aria-label": "Tahmin ufku" },
      [1, 2, 3, 6, 12].map((n) => h("option", { value: n }, `${n} ay sonrası`)));
    const run = h("button", { type: "button" }, "Feature üret");
    const out = h("div", { class: "stack" });
    const args = () => ({ ...scope(), target: target.value || undefined, horizon: Number(horizon.value) });
    const key = () => scopeKey({ derived: target.value, horizon: horizon.value });

    const download = (which, button) => busy(button, "Hazırlanıyor", async () => {
      const res = await api("/api/features/export", { ...args(), which });
      downloadBlob(await res.blob(), `${sector}_features_${which}.csv`);
    });

    const render = (d) => {
      const made = d.n_features - (d.families.base || 0);
      const all = h("button", { type: "button", class: "ghost" }, "Tümünü CSV indir");
      all.addEventListener("click", () => download("all", all));
      const chosen = d.selected.length ? h("button", { type: "button", class: "ghost" }, "Seçilenleri CSV indir") : null;
      chosen?.addEventListener("click", () => download("selected", chosen));
      const skipped = Object.entries(d.skipped_recipes);
      fill(out,
        h("div", { class: "tiles" },
          tile("Üretilen feature", nf(0).format(made), `${d.period.rows} ay`, "Hesap"),
          tile("Sektöre özel", d.families.sector_recipe || 0, skipped.length ? `${skipped.length} tanesi için girdi eksik` : "hepsi hesaplandı"),
          d.target ? tile("Seçilen", d.selected.length, `${d.screening.length ? "ön eleme sonucu" : "aday yok"}`, "Hesap") : null),
        reading(d.comments),
        h("div", { class: "button-row" }, all, chosen),
        d.target ? h("section", { class: "card" },
          h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Hedefle ilişkisi en güçlü adaylar"),
            h("p", {}, `${names[d.target] || d.target}, ${d.horizon} ay sonrası. Yalnızca eğitim dönemi kullanılır. En çok 60 aday gösterilir.`))),
          table([
            { label: "Feature", render: (r) => h("span", {}, r.description || r.name, h("span", { class: "code" }, r.name)) },
            { label: "Tür", render: (r) => h("span", {}, FAMILIES[r.family] || r.family, r.from_target ? " " : null, r.from_target ? h("span", { class: "chip" }, "hedeften türeyen") : null) },
            { label: "Sıra korelasyonu", num: true, render: (r) => (r.r === null || r.r === undefined ? "—" : num(r.r, 2)) },
            { label: "q", num: true, render: (r) => (r.q === null || r.q === undefined ? "—" : num(r.q, 3)) },
            { label: "İstikrar", num: true, render: (r) => (r.stability === null || r.stability === undefined ? "—" : num(r.stability, 2)) },
            { label: "Sonuç", render: (r) => (r.selected ? status("ok", "Seçildi") : h("span", { class: "caption" }, r.reason || "—")) },
          ], d.screening, { scroll: true })) : null,
        h("section", { class: "card" },
          h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Sektöre özel feature'lar"), h("p", {}, "Sektörün iş mantığıyla panel değişkenlerinden hesaplanır."))),
          table([
            { label: "Feature", render: (r) => h("span", {}, r.description, h("span", { class: "code" }, r.name)) },
            { label: "Girdiler", render: (r) => r.input_labels.join(" · ") },
            { label: "Son değer", num: true, render: (r) => (r.latest === null ? "—" : num(r.latest, 3)) },
            { label: "Dönem", render: (r) => (r.date ? monthName(r.date) : "—") },
          ], d.recipes, { scroll: true }),
          skipped.length ? h("ul", { class: "caption" }, skipped.map(([name, why]) => h("li", {}, h("span", { class: "code" }, name), ` ${why}`))) : null),
        h("details", { class: "about" }, h("summary", {}, "Yöntem notları ve üretilen türler"),
          h("div", {}, h("p", {}, Object.entries(d.families).map(([k, n]) => `${FAMILIES[k] || k}: ${n}`).join(" · ")),
            d.notes.map((note) => h("p", {}, note)))));
    };

    run.addEventListener("click", () => busy(run, "Üretiliyor", async () => {
      savePrefs({ [`target:${sector}`]: target.value });
      const d = await postJSON("/api/features", args());
      cache.set(key(), d);
      render(d);
    }, out));

    const showCached = () => {
      const d = cache.get(key());
      if (d) render(d);
      else fill(out, emptyState("Feature'lar henüz üretilmedi", "Modelinizde tahmin edeceğiniz sütunu hedef olarak seçip \"Feature üret\" düğmesine basın."));
    };
    target.addEventListener("change", showCached);
    horizon.addEventListener("change", showCached);
    showCached();

    return [
      h("section", { class: "card" },
        h("div", { class: "card-head" }, h("div", {}, h("h2", {}, "Türetilmiş feature'lar"),
          h("p", {}, "Gecikme, hareketli pencere, momentum, takvim, olay göstergeleri ve sektöre özel hesaplar aylık takvimde üretilir. Her değer yalnızca o tarihe kadar bilinen veriden hesaplanır."))),
        h("div", { class: "controls" },
          h("label", { class: "field" }, h("span", {}, "Hedef"), target),
          h("label", { class: "field" }, h("span", {}, "Tahmin ufku"), horizon),
          h("div", { class: "button-row" }, run)),
        h("p", { class: "caption" }, "İlk 12–24 ayda gecikmeli feature'lar boş kalır; hedefe göre seçim için daha uzun bir dönem daha güvenilirdir. Değerler kendi birimindedir: dağılıma dayalı ön işleme burada uygulanmaz.")),
      out,
    ];
  };
}
