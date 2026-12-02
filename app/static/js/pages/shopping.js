// Écran Courses : la liste de la maison, partagée entre les comptes, rangée par magasin.
// Inspirée d'AnyList : taper vite (plusieurs articles d'un coup, « lait, œufs, pain »), suggestions de ce
// qu'on a déjà acheté, habituels et récents à un toucher, toucher une ligne pour la barrer, « Vider le
// caddie ». Et de Grocy : ce qui passe sous son seuil dans le stock (Mémoire d'atelier) arrive tout seul,
// avec le lien et le prix du fournisseur ; « Acheté » remet la quantité dans le stock.
// La liste se relit toute seule pendant qu'on fait les courses à plusieurs.
// Outil de l'appli, à activer dans l'Établi. Données sur le serveur (services/shopping.py).
//
// Sommaire :
//   partagé : pages.courses (écran)
//   interne : REFRESH_EVERY, lineHtml, stockLineHtml, groupsHtml, quickHtml, cartHtml, pageHtml, bind, bindLines,
//             typing, keepFresh
import { toast } from "../components/dialogs.js";
import { money } from "../components/price_watch.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";

const REFRESH_EVERY = 15000;

function lineHtml(line, favorites) {
  const favorite = favorites.some((name) => name.toLowerCase() === line.name.toLowerCase());
  return `<li class="shop-line${line.checked ? " checked" : ""}">
      <button class="shop-tick" type="button" data-tick="${escapeHtml(line.id)}" aria-pressed="${line.checked}" aria-label="${escapeHtml(line.checked ? t`Remettre ${line.name} sur la liste` : t`Barrer ${line.name}`)}">
        <span class="shop-box" aria-hidden="true">${line.checked ? "✓" : ""}</span>
        <span class="shop-name">${escapeHtml(line.name)}${line.quantity ? ` <span class="note">${escapeHtml(line.quantity)}</span>` : ""}</span></button>
      <span class="actions">
        <button class="btn btn-small shop-star" type="button" data-favorite="${escapeHtml(line.name)}" aria-pressed="${favorite}" aria-label="${escapeHtml(favorite ? t`${line.name} : plus dans les habituels` : t`${line.name} dans les habituels`)}">${favorite ? "★" : "☆"}</button>
        <button class="btn btn-small" type="button" data-remove="${escapeHtml(line.id)}" aria-label="${escapeHtml(t`Retirer ${line.name}`)}">×</button></span></li>`;
}

/** Une ligne venue du stock : il en reste combien, le fournisseur, et « Acheté » qui remplit le stock. */
function stockLineHtml(line) {
  const supplier = [
    line.url
      ? `<a class="link" href="${escapeHtml(line.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t("Commander ↗"))}</a>`
      : "",
    line.seen_price
      ? `<strong>${escapeHtml(money(line.seen_price, line.currency))}</strong>`
      : line.price
        ? escapeHtml(line.price)
        : "",
    line.in_stock === false ? `<span class="badge p-red">${escapeHtml(t("Rupture"))}</span>` : "",
    line.reference ? escapeHtml(t`réf. ${line.reference}`) : "",
  ].filter(Boolean);
  return `<li class="shop-line from-stock">
      <span class="shop-name"><a class="link" href="#/atelier?article=${encodeURIComponent(line.id)}"><strong>${escapeHtml(line.name)}</strong></a>
        <span class="badge p-warn">${escapeHtml(t`Stock : il en reste ${line.left}`)}</span>
        ${supplier.length ? `<br><span class="note">${supplier.join(" · ")}</span>` : ""}</span>
      <form class="actions shop-bought" data-bought="${escapeHtml(line.id)}">
        <input name="quantity" inputmode="decimal" value="${line.suggested}" aria-label="${escapeHtml(t`Combien de ${line.name}`)}" size="4">
        <span class="note">${escapeHtml(line.unit)}</span>
        <button class="btn btn-small btn-primary" type="submit">${t("Acheté")}</button>
        <button class="btn btn-small" type="button" data-skip="${escapeHtml(line.id)}">${t("Pas cette fois")}</button></form></li>`;
}

/** Un bloc par magasin (le fournisseur pour le stock), « Sans magasin » à la fin. */
function groupsHtml(data) {
  const open = data.items.filter((line) => !line.checked);
  const stores = [...new Set([...data.stock, ...open].map((line) => line.store))].sort((a, b) =>
    !a ? 1 : !b ? -1 : a.localeCompare(b, "fr"),
  );
  return stores
    .map((store) => {
      const lines = [
        ...data.stock.filter((line) => line.store === store).map(stockLineHtml),
        ...open.filter((line) => line.store === store).map((line) => lineHtml(line, data.all_favorites)),
      ];
      return `<section class="card pad shop-group"><h2>${escapeHtml(store || t("Sans magasin"))}</h2><ul class="workshop-list">${lines.join("")}</ul></section>`;
    })
    .join("");
}

/** Ajouter : un champ (plusieurs articles d'un coup), le magasin, et les habituels / récents à un toucher. */
function quickHtml(data) {
  const chips = (names, label) =>
    names.length
      ? `<div class="shop-chips"><span class="note">${escapeHtml(label)}</span>${names
          .map(
            (name) =>
              `<button class="stock-chip cat-grey" type="button" data-quick="${escapeHtml(name)}">+ ${escapeHtml(name)}</button>`,
          )
          .join("")}</div>`
      : "";
  return t`<form class="card pad shop-add" id="shop-add">
      <input name="name" list="shop-known" required maxlength="2000" autocomplete="off" placeholder="Ajouter… (lait, œufs, pain)" aria-label="Ce qu'il faut acheter">
      <input name="store" list="shop-stores" maxlength="80" placeholder="Magasin (facultatif)" aria-label="Magasin">
      <button class="btn btn-primary" type="submit">Ajouter</button>
      <datalist id="shop-known">${[...data.all_favorites, ...data.recent].map((name) => `<option value="${escapeHtml(name)}">`).join("")}</datalist>
      <datalist id="shop-stores">${data.stores.map((store) => `<option value="${escapeHtml(store)}">`).join("")}</datalist>
      ${chips(data.favorites, t("Habituels"))}${chips(data.recent.filter((name) => !data.favorites.includes(name)).slice(0, 10), t("Récents"))}
    </form>`;
}

function cartHtml(data) {
  const done = data.items.filter((line) => line.checked);
  if (!done.length) return "";
  return t`<section class="card pad shop-cart"><div class="top"><h2>Dans le caddie (${done.length})</h2>
      <button class="btn btn-small" type="button" id="clear-cart">Vider le caddie</button></div>
      <ul class="workshop-list">${done.map((line) => lineHtml(line, data.all_favorites)).join("")}</ul></section>`;
}

function pageHtml(data) {
  const empty = !data.items.some((line) => !line.checked) && !data.stock.length;
  const linked = data.stock_linked
    ? t`Ce qui manque au stock de l'atelier s'ajoute tout seul.`
    : t`Active la Mémoire d'atelier pour que ce qui manque au stock s'ajoute tout seul.`;
  return t`<div class="header" id="shopping-page"><div><h1>Courses</h1><p class="subtitle">La liste de la maison, partagée. ${linked}</p></div></div>
    ${quickHtml(data)}
    ${empty ? t`<p class="note shop-empty">Rien à acheter pour l'instant.</p>` : groupsHtml(data)}
    ${cartHtml(data)}`;
}

/** Les gestes sur les lignes : barrer, habituel, retirer, acheté, pas cette fois. */
function bindLines(send) {
  content.querySelectorAll("[data-tick]").forEach((button) => {
    button.onclick = () =>
      send(`/api/shopping/items/${encodeURIComponent(button.dataset.tick)}`, {
        method: "PATCH",
        json: { checked: button.getAttribute("aria-pressed") !== "true" },
      });
  });
  content.querySelectorAll("[data-favorite]").forEach((button) => {
    button.onclick = () =>
      send("/api/shopping/favorites", {
        method: "POST",
        json: { name: button.dataset.favorite, on: button.getAttribute("aria-pressed") !== "true" },
      });
  });
  content.querySelectorAll("[data-remove]").forEach((button) => {
    button.onclick = () =>
      send(`/api/shopping/items/${encodeURIComponent(button.dataset.remove)}`, { method: "DELETE" });
  });
  content.querySelectorAll("[data-bought]").forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      const quantity = form.elements.namedItem("quantity").value;
      send(
        `/api/shopping/stock/${encodeURIComponent(form.dataset.bought)}/bought`,
        { method: "POST", json: { quantity } },
        t`Rangé dans le stock : +${quantity}`,
      );
    };
  });
  content.querySelectorAll("[data-skip]").forEach((button) => {
    button.onclick = () =>
      send(`/api/shopping/stock/${encodeURIComponent(button.dataset.skip)}/skip`, { method: "POST" });
  });
}

function bind() {
  const refresh = () => pages.courses().catch(showError);
  const send = async (url, options, message) => {
    try {
      await api(url, options);
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  const form = $("#shop-add");
  form.onsubmit = (event) => {
    event.preventDefault();
    send("/api/shopping/items", { method: "POST", json: Object.fromEntries(new FormData(form)) });
  };
  content.querySelectorAll("[data-quick]").forEach((button) => {
    button.onclick = () => send("/api/shopping/items", { method: "POST", json: { name: button.dataset.quick } });
  });
  const clear = $("#clear-cart");
  if (clear) clear.onclick = () => send("/api/shopping/clear", { method: "POST" }, t("Caddie vidé"));
  bindLines(send);
}

/** Quelqu'un est en train de taper (un champ rempli et actif) : on ne redessine pas sous ses doigts. */
const typing = () => content.contains(document.activeElement) && Boolean(document.activeElement.value);

/** À plusieurs en magasin : la liste se relit toute seule, sauf pendant qu'on tape. */
function keepFresh() {
  const timer = setInterval(async () => {
    if (!$("#shopping-page")) return clearInterval(timer); // on a quitté l'écran
    if (document.hidden || typing()) return;
    try {
      const data = await api("/api/shopping");
      if (!$("#shopping-page") || typing()) return;
      content.innerHTML = pageHtml(data);
      bind();
    } catch {
      // pas de réseau en magasin : on réessaiera
    }
  }, REFRESH_EVERY);
}

pages.courses = async () => {
  const first = !$("#shopping-page");
  if (first) content.innerHTML = t`<div class="header"><div><h1>Courses</h1></div></div>${loadingHtml()}`;
  const data = await api("/api/shopping");
  content.innerHTML = pageHtml(data);
  bind();
  if (first) keepFresh();
};
