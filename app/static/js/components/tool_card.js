// Établi, « Mes outils » : la carte d'un outil installé. Le curseur le met en marche ou en pause (en pause,
// il ne consomme rien et garde tout) ; un seul bouton, « Ouvrir » ; « Mettre à jour » apparaît seulement
// quand une version plus récente existe. Le reste (Redémarrer, Identifiants, Aide, Désinstaller…) est dans
// le menu « ••• » (tool_menu.js). L'étoile le met dans les Favoris (pages/favorites.js).
//
// Sommaire :
//   partagé : toolCardHtml, statusHtml, starHtml, openLink
//   interne : openButtonsHtml, toolHint, STATUS
import { escapeHtml } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { t } from "../core/i18n.js";
import { toolIcon } from "../pages/home.js";
import { toolMenuHtml } from "./tool_menu.js";

// L'état d'un outil, en clair : [classe de la pastille, texte].
const STATUS = {
  active: ["p-ok", t("En marche")],
  partial: ["p-warn", t("En partie arrêté")],
  down: ["p-red", t("En panne")],
  stopped: ["p-grey", t("En pause · ne consomme rien")],
};

export function statusHtml(item) {
  const [badge, text] = STATUS[item.state] || ["p-grey", item.state];
  return `<span class="badge ${badge}">${escapeHtml(text)}</span>`;
}

/** Comment se servir d'un outil qui n'a pas de page à ouvrir. */
function toolHint(item) {
  if (item.id !== "time-machine") return "";
  return t`<p class="note">Sur le Mac : Réglages Système → Général → Time Machine → Ajouter un disque de sauvegarde → <strong>TimeMachine</strong>, compte <strong>timemachine</strong> et le mot de passe de ••• → Identifiants. Les sauvegardes vont dans le dossier TimeMachine du disque de données.</p>`;
}

/** Où mène « Ouvrir » : [adresse, dans un nouvel onglet ?], ou null si l'outil n'a pas de page. */
export function openLink(item) {
  if (item.page) return [item.page, false];
  if (item.id === "nextcloud") return ["#/fichiers", false];
  if (!item.link) return null;
  if (item.in_app) return [`#/ouvrir?outil=${encodeURIComponent(item.id)}`, false];
  return [item.link, true];
}

/** L'étoile : vide, l'outil n'est pas dans les Favoris ; pleine, il y est. */
export function starHtml(item, favorite) {
  const label = favorite ? t`Retirer ${item.name} des favoris` : t`Ajouter ${item.name} aux favoris`;
  return `<button class="tool-star" type="button" aria-pressed="${favorite}" aria-label="${escapeHtml(label)}" data-favorite-tool="${escapeHtml(item.id)}">${icon("star", 20)}</button>`;
}

/** « Ouvrir » (dans l'appli si l'outil l'accepte) ; Nextcloud a ses fichiers et sa gestion des comptes. */
function openButtonsHtml(item) {
  if (item.page) return t`<a class="btn btn-primary" href="${escapeHtml(item.page)}">Ouvrir</a>`;
  if (!item.link) return "";
  if (item.id === "nextcloud")
    return t`<a class="btn btn-primary" href="#/fichiers">Mes fichiers</a><a class="btn" href="#/nuage">Comptes<span class="counter" id="cloud-pending-list" hidden></span></a><a class="btn" href="${escapeHtml(item.link)}" target="_blank" rel="noopener">Nextcloud ↗</a>`;
  if (item.in_app) return t`<a class="btn btn-primary" href="#/ouvrir?outil=${encodeURIComponent(item.id)}">Ouvrir</a>`;
  return t`<a class="btn btn-primary" href="${escapeHtml(item.link)}" target="_blank" rel="noopener">Ouvrir</a>`;
}

/** `update` : une version plus récente existe. `favorite` : true / false pour montrer l'étoile. */
export function toolCardHtml(item, update = false, favorite = null) {
  const running = item.state !== "stopped";
  const toggle =
    item.editable && !item.system
      ? `<button class="switch" role="switch" aria-checked="${running}" aria-label="${escapeHtml(running ? t`Mettre ${item.name} en pause` : t`Remettre ${item.name} en marche`)}" data-toggle="${escapeHtml(item.id)}"><span></span></button>`
      : "";
  const trouble =
    item.state === "down" || item.state === "partial"
      ? `<p class="note memory-alert">${escapeHtml(t("Essaie Redémarrer, dans le menu •••."))}</p>`
      : "";
  return `<article class="card pad tool${running ? "" : " off"}" data-card="${escapeHtml(item.id)}">
      <div class="top">
        <div class="tool-title">${toolIcon(item)}<div><h2>${escapeHtml(item.name)}</h2><div class="role">${escapeHtml(item.role)}</div></div></div>
        <div class="top-right">${favorite === null || item.system ? "" : starHtml(item, favorite)}${toggle}${toolMenuHtml(item)}</div>
      </div>
      <div class="tool-state">${statusHtml(item)}${update ? `<span class="badge p-warn">${escapeHtml(t("Mise à jour disponible"))}</span>` : ""}${running ? `<span class="note" data-usage="${escapeHtml(item.id)}"></span>` : ""}</div>
      ${trouble}
      ${
        running
          ? `<div class="actions">${openButtonsHtml(item)}${
              update
                ? t`<button class="btn" data-action="upgrade" data-id="${escapeHtml(item.id)}">Mettre à jour</button>`
                : ""
            }</div>${toolHint(item)}`
          : ""
      }
      ${item.id === "antivirus" && running ? '<div id="antivirus-detail"></div>' : ""}
      <div class="tool-panel" data-panel="${escapeHtml(item.id)}" hidden></div>
    </article>`;
}
