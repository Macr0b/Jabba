// « Corriger la fiche » d'un film ou d'une série (comme « Identifier » dans Plex ou Jellyfin) : on
// cherche avec ses mots, les pages Wikipédia arrivent avec leur image, on touche la bonne.
// « Aucune de ces fiches » retire la fiche (une image du film sert d'affiche). Serveur : services/video_fix.py.
//
// Sommaire :
//   partagé : fixMatch
//   interne : resultsHtml, search
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { dialogElement, dialogForm, toast } from "./dialogs.js";

function resultsHtml(pages) {
  if (!pages.length)
    return `<p class="note">${t("Aucune page trouvée : essaie d'autres mots (le titre original, l'année).")}</p>`;
  return pages
    .map(
      (page, index) => `<button type="button" class="fix-result" data-index="${index}">
        ${page.image ? `<img src="/api/videos/fix/image?url=${encodeURIComponent(page.image)}" alt="" loading="lazy">` : `<span class="fix-empty" aria-hidden="true">?</span>`}
        <span><strong>${escapeHtml(page.title)}</strong><br><span class="note">${escapeHtml(page.description || "")} · ${page.language.toUpperCase()}</span></span>
      </button>`,
    )
    .join("");
}

async function search(target, words, list) {
  list.innerHTML = `<p class="note">${t("Recherche sur Wikipédia…")}</p>`;
  const { pages } = await api("/api/videos/fix/search", { method: "POST", json: { ...target, words } });
  list.innerHTML = resultsHtml(pages);
  return pages;
}

/** Ouvre la fenêtre ; `target` = {movie: id} ou {show: nom}. Résout true si la fiche a changé. */
export function fixMatch(target, title) {
  return new Promise((resolve) => {
    let pages = [];
    let changed = false;
    dialogForm.innerHTML = t`<h2>Corriger la fiche</h2>
      <p class="note">Touche la bonne page. Elle ne sera plus remplacée toute seule.</p>
      <div class="fix-search"><input type="search" id="fix-words" value="${escapeHtml(title)}" aria-label="Mots à chercher sur Wikipédia">
        <button class="btn" type="button" id="fix-go">Chercher</button></div>
      <div class="fix-results" id="fix-results"></div>
      <div class="actions"><button class="btn" type="button" id="fix-none">Aucune de ces fiches</button>
        <button class="btn" value="" type="submit">Fermer</button></div>`;
    const list = dialogForm.querySelector("#fix-results");
    const words = dialogForm.querySelector("#fix-words");
    const run = () =>
      search(target, words.value, list).then(
        (found) => (pages = found),
        (error) => (list.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`),
      );
    const choose = async (json, message) => {
      list.innerHTML = `<p class="note">${t("La fiche arrive…")}</p>`;
      try {
        await api("/api/videos/fix/choose", { method: "POST", json: { ...target, ...json } });
        changed = true;
        toast(message);
        dialogElement.close();
      } catch (error) {
        list.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
      }
    };
    dialogForm.querySelector("#fix-go").onclick = run;
    words.onkeydown = (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        run();
      }
    };
    list.onclick = (event) => {
      const button = event.target.closest("[data-index]");
      if (!button) return;
      const page = pages[+button.dataset.index];
      choose({ language: page.language, page: page.key }, t`Fiche : ${page.title}`);
    };
    dialogForm.querySelector("#fix-none").onclick = () => choose({ none: true }, t("Fiche retirée"));
    dialogElement.onclose = () => resolve(changed);
    dialogElement.returnValue = "";
    dialogElement.showModal();
    run();
  });
}
