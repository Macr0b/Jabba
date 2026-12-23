// Écran Guide (#/aide, #/aide?f=<fiche>) : les catégories et leurs fiches à gauche, la fiche à droite (à quoi
// ça sert, étapes, bon à savoir), une recherche, « Me montrer » qui ouvre l'écran et fait clignoter l'endroit.
// Sur téléphone : la liste, puis la fiche seule (avec « Toutes les fiches » pour revenir).
//
// Sommaire :
//   partagé : pages.aide (écran)
//   interne : fold, topicText, matches, navHtml, missingTool, missingHtml, tipHtml, pagerHtml, topicHtml,
//             filterNav, bindSearch, visible, openItsTab, flashWhenReady, showInApp, lastQuery
import { markTopicRead } from "../components/guide_button.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { pages } from "../core/pages.js";
import { state } from "../core/state.js";
import { t } from "../core/i18n.js";
import { GUIDE_CATEGORIES, findTopic, topicOrder } from "../guide/topics.js";

// La recherche tapée reste quand on ouvre une fiche (l'écran est redessiné à chaque fiche).
let lastQuery = "";

const fold = (text) => String(text).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

const topicText = (topic) =>
  fold([topic.title, topic.intro, ...topic.steps, topic.tip, topic.category.title].join(" "));

function matches(topic, query) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  const text = topicText(topic);
  return words.every((word) => text.includes(word));
}

function navHtml(current) {
  return GUIDE_CATEGORIES.map(
    (category) => `
    <div class="guide-cat" data-cat="${category.id}">
      <p class="guide-cat-title">${icon(category.icon, 16)}${escapeHtml(category.title)}</p>
      ${category.topics
        .map(
          (topic) =>
            `<a class="guide-link" href="#/aide?f=${topic.id}" data-topic="${topic.id}"${topic.id === current ? ' aria-current="page"' : ""}>${escapeHtml(topic.title)}</a>`,
        )
        .join("")}
    </div>`,
  ).join("");
}

// L'outil dont parle la fiche, s'il n'est pas encore ajouté (sans réponse du serveur, on ne dit rien).
function missingTool(topic) {
  if (!topic.tool || !state.me || !state.me.tools) return null;
  if (state.me.tools.some((tool) => tool.id === topic.tool)) return null;
  return (state.me.offers || []).find((offer) => offer.id === topic.tool) || { id: topic.tool, name: topic.tool };
}

function missingHtml(tool) {
  return t`<p class="guide-missing">${icon("plus", 18)}<span>${escapeHtml(tool.name)} n'est pas encore ajouté.</span>
    <a class="btn" href="#/${escapeHtml(tool.id)}">Découvrir et ajouter</a></p>`;
}

const tipHtml = (tip) =>
  tip
    ? t`<aside class="guide-tip">${icon("bulb", 20)}<div><strong>Bon à savoir</strong><p>${escapeHtml(tip)}</p></div></aside>`
    : "";

function pagerHtml(topic) {
  const order = topicOrder();
  const index = order.findIndex((item) => item.id === topic.id);
  const link = (item, side) =>
    item
      ? `<a class="guide-page ${side}" href="#/aide?f=${item.id}"><span>${side === "prev" ? t("Précédent") : t("Suivant")}</span>${escapeHtml(item.title)}</a>`
      : "<span></span>";
  return `<nav class="guide-pager" aria-label="${escapeHtml(t("Fiche précédente ou suivante"))}">${link(order[index - 1], "prev")}${link(order[index + 1], "next")}</nav>`;
}

function topicHtml(topic) {
  const missing = missingTool(topic);
  return t`
    <a class="guide-back" href="#/aide">‹ Toutes les fiches</a>
    <p class="guide-crumb">${icon(topic.category.icon, 16)}${escapeHtml(topic.category.title)}</p>
    <h2 class="guide-title"><span class="guide-badge">${icon(topic.icon, 22)}</span>${escapeHtml(topic.title)}</h2>
    ${topic.intro ? `<p class="guide-intro">${escapeHtml(topic.intro)}</p>` : ""}
    ${missing ? missingHtml(missing) : ""}
    <h3 class="guide-h3">${topic.category.id === "trouble" ? t("Dans l'ordre") : t("Comment faire")}</h3>
    <ol class="guide-steps">${topic.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
    ${tipHtml(topic.tip)}
    ${topic.show && !missing ? `<div class="guide-actions"><button class="btn btn-primary" type="button" id="guide-show">${icon("eye", 18)}${t("Me montrer")}</button></div>` : ""}
    ${pagerHtml(topic)}`;
}

// Garde les fiches qui contiennent tous les mots tapés ; une catégorie sans fiche disparaît.
function filterNav(query) {
  const order = topicOrder();
  let shown = 0;
  document.querySelectorAll(".guide-cat").forEach((category) => {
    let inCategory = 0;
    category.querySelectorAll(".guide-link").forEach((link) => {
      const keep =
        !query ||
        matches(
          order.find((topic) => topic.id === link.dataset.topic),
          query,
        );
      link.hidden = !keep;
      if (keep) inCategory++;
    });
    category.hidden = !inCategory;
    shown += inCategory;
  });
  $("#guide-none").hidden = shown > 0;
}

function bindSearch() {
  const input = $("#guide-search");
  input.value = lastQuery;
  filterNav(lastQuery);
  input.addEventListener("input", () => {
    lastQuery = input.value;
    filterNav(lastQuery);
  });
  // Entrée : ouvre la première fiche trouvée.
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const first = document.querySelector(".guide-link:not([hidden])");
    if (first) location.hash = first.getAttribute("href");
  });
}

const visible = (element) => element && element.getClientRects().length > 0;

// L'endroit est dans un onglet caché de l'écran : on ouvre cet onglet.
function openItsTab(targets) {
  for (const selector of targets) {
    const panel = document.querySelector(selector)?.closest("[data-tab]");
    if (panel?.hidden) return document.querySelector(`[data-tab-btn="${panel.dataset.tab}"]`)?.click();
  }
}

// Attend que l'écran soit dessiné (jusqu'à 4 s), puis amène l'endroit à l'écran (en ouvrant son onglet) et le
// fait clignoter.
function flashWhenReady(targets, leftGuide, tries = 0) {
  const ready = !leftGuide || !document.querySelector("#guide-topic");
  if (ready) openItsTab(targets);
  const found = ready && targets.map((selector) => document.querySelector(selector)).find(visible);
  if (!found && tries < 40) return setTimeout(() => flashWhenReady(targets, leftGuide, tries + 1), 100);
  const element = found || document.querySelector("#content .header");
  if (!element) return;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  element.scrollIntoView({ block: "center", behavior: still ? "auto" : "smooth" });
  element.classList.remove("guide-flash");
  void element.offsetWidth; // relance l'animation si l'endroit clignotait déjà
  element.classList.add("guide-flash");
  setTimeout(() => element.classList.remove("guide-flash"), 3200);
}

function showInApp(topic) {
  if (topic.show.to) location.hash = "#/" + topic.show.to;
  flashWhenReady(topic.show.targets, Boolean(topic.show.to));
}

pages.aide = async (params = new URLSearchParams()) => {
  const asked = findTopic(params.get("f"));
  const topic = asked || findTopic("jabba");
  if (asked) markTopicRead(asked.id); // le « ? » de son écran redevient discret
  content.innerHTML = t`
    <div class="header"><div><h1>Guide</h1><p class="subtitle">Ce que Jabba sait faire, et comment s'y prendre.</p></div></div>
    <div class="guide${asked ? " has-topic" : ""}">
      <aside class="guide-side card">
        <label class="guide-search">${icon("search", 18)}<input type="search" id="guide-search" placeholder="${escapeHtml(t("Chercher : disque, facture…"))}" aria-label="${escapeHtml(t("Chercher dans le guide"))}" autocomplete="off"></label>
        <nav class="guide-nav" aria-label="${escapeHtml(t("Fiches du guide"))}">${navHtml(topic.id)}</nav>
        <p class="guide-none note" id="guide-none" hidden>Aucune fiche ne parle de ça. Essaie un autre mot.</p>
      </aside>
      <article class="guide-topic card" id="guide-topic" aria-live="polite">${topicHtml(topic)}</article>
    </div>`;
  bindSearch();
  $("#guide-show")?.addEventListener("click", () => showInApp(topic));
};
