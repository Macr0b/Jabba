// Le bouton « ? » en haut d'un écran : il ouvre la fiche du Guide qui en parle (PAGE_TOPIC).
// Un écran qui se redessine (content.innerHTML) perd son en-tête : un observateur remet le bouton.
//
// Sommaire :
//   partagé : setGuidePage
//   interne : currentPage, addGuideButton, observer
import { content, escapeHtml } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { t } from "../core/i18n.js";
import { PAGE_TOPIC, findTopic } from "../guide/topics.js";

let currentPage = null;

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
  const label = t`Guide : ${topic.title}`;
  actions.insertAdjacentHTML(
    "beforeend",
    `<a class="btn guide-q" href="#/aide?f=${topic.id}" aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}">${icon("help-circle", 20)}</a>`,
  );
}

const observer = new MutationObserver(addGuideButton);
observer.observe(content, { childList: true });

/** L'écran affiché maintenant (appelé par le routeur avant de le dessiner). */
export function setGuidePage(page) {
  currentPage = page;
  addGuideButton();
}
