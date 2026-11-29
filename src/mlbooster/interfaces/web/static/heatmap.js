// Heatmap as a real table (readable by a screen reader, copyable). Colour carries the value, the cell text repeats it.
// Diverging: two poles around a neutral midpoint at zero. Sequential: one hue from the midpoint upward.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined) node.append(c);
  return node;
}

function paint(cell, value, low, high, diverging) {
  const share = diverging ? Math.min(1, Math.abs(value) / (high || 1)) : Math.min(1, Math.max(0, (value - low) / (high - low || 1)));
  const pole = !diverging ? "var(--heat-seq)" : value >= 0 ? "var(--heat-pos)" : "var(--heat-neg)";
  // CSSOM assignment: the CSP blocks style attributes only.
  cell.style.backgroundColor = `color-mix(in oklab, ${pole} ${Math.round(share * 100)}%, var(--heat-mid))`;
  if (share > 0.55) cell.classList.add("strong");
}

/**
 * rows: [{ label, hint }]; cols: [{ label, hint }]; value(r, c) -> number | null; colour(r, c) -> number used for the
 * colour when it differs from the shown value; text(v, r, c) -> cell text; tip(r, c) -> hover text.
 */
export function heatmap({ caption, rows, cols, value, colour = value, text, tip, low = 0, high = 1, diverging = true, onCell, compact = false }) {
  const head = el("tr", {}, el("td", { class: "corner" }), cols.map((c) => el("th", { scope: "col", title: c.hint || null }, c.label)));
  let active = null;
  const body = rows.map((row, r) => el("tr", {},
    el("th", { scope: "row", title: row.hint || row.label }, el("span", {}, row.label)),
    cols.map((_, c) => {
      const v = value(r, c);
      const empty = v === null || v === undefined || !Number.isFinite(v);
      const cell = el("td", { class: empty ? "empty" : null, title: tip ? tip(r, c) : null }, empty ? "–" : text(v, r, c));
      if (!empty) {
        const shade = colour(r, c);
        if (Number.isFinite(shade)) paint(cell, shade, low, high, diverging);
      }
      if (onCell && !empty) {
        cell.tabIndex = 0;
        cell.classList.add("clickable");
        const pick = () => {
          active?.classList.remove("selected");
          cell.classList.add("selected");
          active = cell;
          onCell(r, c);
        };
        cell.addEventListener("click", pick);
        cell.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      }
      return cell;
    })));
  return el("div", { class: "heat-wrap" },
    el("table", { class: compact ? "heat compact" : "heat" }, el("caption", { class: "sr-only" }, caption), el("thead", {}, head), el("tbody", {}, body)));
}

export function heatLegend({ low, mid, high, diverging = true }) {
  return el("div", { class: "heat-legend" }, el("span", {}, low),
    el("i", { class: diverging ? "ramp diverging" : "ramp", "aria-hidden": "true" }), el("span", {}, high),
    mid ? el("span", { class: "muted" }, mid) : null);
}
