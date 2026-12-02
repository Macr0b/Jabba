// Mémoire d'atelier : la page d'un emplacement (Atelier › Étagère du fond › Bac 3). Ce qu'il contient,
// sous-emplacements compris, ses sous-emplacements, et son étiquette QR à coller sur le bac.
// Données sur le serveur (services/workshop_stock.py).
//
// Sommaire :
//   partagé : showPlace(id)
//   interne : placeHtml
import { printLabel, printLabels } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { quantityText } from "./workshop_stock.js";

function placeHtml(data) {
  const children = data.children
    .map(
      (child) =>
        `<a class="stock-chip cat-grey" href="#/atelier?lieu=${encodeURIComponent(child.id)}">${escapeHtml(child.name)}</a>`,
    )
    .join("");
  const rows = data.items
    .map((item) => {
      const where = [item.place !== data.place.id && item.place_path, item.location].filter(Boolean).join(" · ");
      return `<li class="setting-row"><span><a class="link" href="#/atelier?article=${encodeURIComponent(item.id)}"><strong>${escapeHtml(item.name)}</strong></a>
          ${item.low ? t`<span class="badge p-warn">À racheter</span>` : ""}
          <br><span class="note">#${escapeHtml(item.asset)}${where ? " · " + escapeHtml(where) : ""}</span></span>
        <span>${quantityText(item)}</span></li>`;
    })
    .join("");
  return t`<p><a class="link" href="#/atelier?vue=stock">← Tout le stock</a></p>
    <div class="header"><div><h1>${escapeHtml(data.place.name)}</h1>${data.place.depth > 1 ? `<p class="subtitle">${escapeHtml(data.place.path)}</p>` : ""}</div>
      <div class="actions"><button class="btn" type="button" id="print-label">Étiquette QR</button>
        <button class="btn" type="button" id="print-all"${data.items.length ? "" : " disabled"}>Étiquettes de ce qu'il contient</button></div></div>
    ${children ? `<div class="stock-chips">${children}</div>` : ""}
    <section class="card pad"><h2>Ce qu'il y a dedans (${data.items.length})</h2>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : t`<p class="note">Rien pour l'instant : choisis cet emplacement sur la fiche d'un article.</p>`}
    </section>`;
}

export async function showPlace(placeId) {
  const data = await api("/api/workshop/stock/places/" + encodeURIComponent(placeId));
  content.innerHTML = placeHtml(data);
  $("#print-label").onclick = () => printLabel("place", data.place.id, data.place.name, data.place.path);
  $("#print-all").onclick = () =>
    printLabels(
      data.items.map((item) => ({
        kind: "item",
        id: item.id,
        title: item.name,
        subtitle: ["#" + item.asset, item.place_path, item.location].filter(Boolean).join(" · "),
      })),
    );
}
