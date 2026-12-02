// Journaux et configuration d'un outil, dans sa carte de l'Établi (ce que Dockge montrait, sans Dockge).
// Journaux : les dernières lignes de ses conteneurs, avec une recherche, « Plus de lignes » et le suivi en
// direct (relu toutes les 5 s tant que le panneau est ouvert). Configuration (super admin) : son fichier
// compose et son .env, à lire seulement, les secrets cachés. Serveur : services/tool_logs.py.
//
// Sommaire :
//   partagé : renderToolLogs(panel, item), renderToolConfig(panel, item)
//   interne : FOLLOW_EVERY, showLines
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const FOLLOW_EVERY = 5000;

/** Les lignes qui contiennent le mot cherché (toutes s'il est vide), les plus récentes en bas. */
function showLines(box, text, words) {
  const wanted = words.trim().toLowerCase();
  const lines = text.split("\n").filter((line) => line && (!wanted || line.toLowerCase().includes(wanted)));
  box.textContent = lines.length ? lines.join("\n") : t("Aucune ligne.");
  box.scrollTop = box.scrollHeight;
}

export async function renderToolLogs(panel, item) {
  let lines = 200;
  let text = "";
  panel.innerHTML = t`<div class="logs-tools"><input type="search" placeholder="Chercher (erreur, warn…)" aria-label="Chercher dans les journaux">
      <label class="checkbox"><input type="checkbox" data-follow> Suivre en direct</label>
      <button class="btn btn-small" type="button" data-more>Plus de lignes</button></div>
    <pre class="tool-logs" tabindex="0" aria-label="Journaux de ${escapeHtml(item.name)}">Chargement…</pre>`;
  const box = panel.querySelector(".tool-logs");
  const search = panel.querySelector("input[type=search]");
  const load = async () => {
    try {
      text = (await api(`/api/tools/${encodeURIComponent(item.id)}/logs?lines=${lines}`)).text;
      showLines(box, text, search.value);
    } catch (error) {
      box.textContent = error.message;
    }
  };
  search.oninput = () => showLines(box, text, search.value);
  panel.querySelector("[data-more]").onclick = () => {
    lines = Math.min(2000, lines * 4);
    load();
  };
  const follow = panel.querySelector("[data-follow]");
  const timer = setInterval(() => {
    if (!panel.isConnected || panel.hidden || panel.dataset.contenu !== "logs") return clearInterval(timer);
    if (follow.checked && !document.hidden) load();
  }, FOLLOW_EVERY);
  await load();
}

export async function renderToolConfig(panel, item) {
  panel.innerHTML = `<pre class="tool-logs">${escapeHtml(t("Chargement…"))}</pre>`;
  try {
    const { text } = await api(`/api/tools/${encodeURIComponent(item.id)}/config`);
    panel.innerHTML = t`<p class="note">À lire seulement : un outil se règle dans sa propre page. Les mots de passe et les clés sont cachés.</p>
      <pre class="tool-logs">${escapeHtml(text)}</pre>`;
  } catch (error) {
    panel.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
  }
}
