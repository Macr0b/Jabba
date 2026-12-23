// Le bouton « ? » en haut d'un écran : il ouvre la fiche du Guide qui en parle (PAGE_TOPIC).
// Un écran qui se redessine (content.innerHTML) perd son en-tête : un observateur remet le bouton.
// Les premières visites d'un écran (VISITS), le bouton se montre davantage : « ? Guide » en couleur sur ordinateur,
// un point de couleur sur téléphone. Il redevient discret dès que la fiche est ouverte (ici ou depuis le Guide).
// Rien au milieu de l'écran : un écran vide ne montre que sa première action. Mémoire : ce navigateur seulement.
//
// Sommaire :
//   partagé : setGuidePage, markTopicRead
//   interne : KEY, VISITS, currentPage, readState, saveState, addGuideButton, observer
import { content, escapeHtml } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { t } from "../core/i18n.js";
import { PAGE_TOPIC, findTopic } from "../guide/topics.js";

const KEY = "jabba-guide-vu";
const VISITS = 3;
let currentPage = null;

/** {fiche: nombre de visites, ou "lu"} ; un navigateur qui refuse la mémoire locale : tout semble neuf. */
function readState() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "{}") || {};
  } catch {
    return {};
  }
}

function saveState(state) {
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // mémoire locale refusée (navigation privée…) : le bouton reste simplement discret la fois suivante
  }
}

/** La fiche a été ouverte : le bouton « ? » de son écran redevient discret. */
export function markTopicRead(topicId) {
  const state = readState();
  if (state[topicId] === "lu") return;
  state[topicId] = "lu";
  saveState(state);
}

function addGuideButton() {
  const topic = findTopic(PAGE_TOPIC[currentPage]);
  const header = content.querySelector(":scope > .header");
  if (!topic || !header || header.querySelector(".guide-q")) return;
  let actions = header.querySelector(":scope > .actions");
  if (!actions) {
    actions = document.createElement("div");
    actions.className = "actions";
    header.append(actions);
  }
  const visits = readState()[topic.id];
  const fresh = typeof visits === "number" && visits <= VISITS;
  const label = t`Guide : ${topic.title}`;
  const word = fresh ? `<span class="guide-q-word">${escapeHtml(t("Guide"))}</span>` : "";
  actions.insertAdjacentHTML(
    "beforeend",
    `<a class="btn guide-q${fresh ? " guide-q-new" : ""}" href="#/aide?f=${topic.id}" aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}">${icon("help-circle", 20)}${word}</a>`,
  );
  actions.querySelector(".guide-q").addEventListener("click", () => markTopicRead(topic.id));
}

const observer = new MutationObserver(addGuideButton);
observer.observe(content, { childList: true });

/** L'écran affiché maintenant (appelé par le routeur avant de le dessiner) : une visite de plus. */
export function setGuidePage(page) {
  currentPage = page;
  const topic = findTopic(PAGE_TOPIC[page]);
  const state = readState();
  if (topic && state[topic.id] !== "lu") {
    state[topic.id] = (state[topic.id] || 0) + 1;
    saveState(state);
  }
  addGuideButton();
}
