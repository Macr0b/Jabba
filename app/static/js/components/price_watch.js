// Veille des prix : ce que Jabba a lu sur la page d'un fournisseur (prix, variation, stock), et une
// petite courbe du prix, comme l'historique de Keepa. Utilisé par la fiche d'un article, l'onglet
// Inventaire et les Courses. Serveur : services/price_watch.py.
//
// Sommaire :
//   partagé : money(value, currency), priceHtml(view), sparklineHtml(history), sinceText(seconds)
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

export function money(value, currency = "EUR") {
  try {
    return new Intl.NumberFormat("fr-FR", { style: "currency", currency: currency || "EUR" }).format(value);
  } catch {
    return `${String(value).replace(".", ",")} ${currency}`;
  }
}

/** « il y a 3 h », « il y a 2 j » : quand la page a été relue. */
export function sinceText(seconds) {
  if (!seconds) return t("pas encore relue");
  const hours = Math.round((Date.now() / 1000 - seconds) / 3600);
  if (hours < 1) return t("relue à l'instant");
  return hours < 48 ? t`relue il y a ${hours} h` : t`relue il y a ${Math.round(hours / 24)} j`;
}

/** Le prix lu, sa variation depuis la fois d'avant, le plus bas vu, et la disponibilité. */
export function priceHtml(view) {
  if (view.error && !view.price) return `<span class="note">${escapeHtml(t`Veille : ${view.error}`)}</span>`;
  if (!view.price && view.in_stock === null) return `<span class="note">${escapeHtml(sinceText(view.checked))}</span>`;
  const parts = [];
  if (view.price) parts.push(`<strong>${escapeHtml(money(view.price, view.currency))}</strong>`);
  if (view.change)
    parts.push(
      `<span class="badge ${view.change < 0 ? "p-ok" : "p-warn"}">${view.change > 0 ? "+" : ""}${view.change} %</span>`,
    );
  if (view.in_stock === false) parts.push(`<span class="badge p-red">${escapeHtml(t("Rupture"))}</span>`);
  if (view.in_stock === true) parts.push(`<span class="badge p-ok">${escapeHtml(t("En stock"))}</span>`);
  if (view.lowest && view.lowest < view.price)
    parts.push(`<span class="note">${escapeHtml(t`plus bas vu : ${money(view.lowest, view.currency)}`)}</span>`);
  return parts.join(" ");
}

/** Une petite courbe du prix (rien s'il n'y a qu'un point). */
export function sparklineHtml(history) {
  if (!history || history.length < 2) return "";
  const prices = history.map((point) => point[1]);
  const low = Math.min(...prices);
  const high = Math.max(...prices);
  const width = 120;
  const height = 28;
  const points = prices
    .map((price, index) => {
      const x = (index / (prices.length - 1)) * width;
      const y = high === low ? height / 2 : height - ((price - low) / (high - low)) * (height - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return `<svg class="price-spark" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${escapeHtml(t("Évolution du prix"))}"><polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
