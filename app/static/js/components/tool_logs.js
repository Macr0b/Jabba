// Journaux et configuration d'un outil, dans sa carte de l'Établi (ce que Dockge montrait, sans Dockge).
// Journaux : les dernières lignes de ses conteneurs, avec une recherche, « Plus de lignes » et le suivi en
// direct (relu toutes les 5 s tant que le panneau est ouvert). Configuration (super admin) : son fichier
// compose et son .env, les secrets cachés ; « Modifier » avec garde-fous (copie, vérification, retour
// automatique si l'outil ne repart pas, rien de dangereux pour le serveur). Serveur : services/tool_logs.py.
//
// Sommaire :
//   partagé : renderToolLogs(panel, item), renderToolConfig(panel, item)
//   interne : FOLLOW_EVERY, showLines, editHtml, bindEdit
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

/** Modifier : le fichier compose et le .env (secrets cachés : « •••••• » garde l'ancienne valeur). */
function editHtml(data) {
  return t`<form class="config-edit">
      <label class="field large"><span>${escapeHtml(data.file)}</span><textarea name="compose" rows="16" spellcheck="false">${escapeHtml(data.compose)}</textarea></label>
      ${data.env === null ? "" : t`<label class="field large"><span>.env (laisse « •••••• » pour garder un secret tel quel)</span><textarea name="env" rows="8" spellcheck="false">${escapeHtml(data.env)}</textarea></label>`}
      <p class="note">Avant d'appliquer, Jabba garde une copie et vérifie le fichier ; si l'outil ne repart pas, l'ancienne configuration est remise toute seule. Refusé d'office : ce qui donnerait la main sur tout le serveur (privileged, la prise de Docker, les dossiers système).</p>
      <div class="actions"><button class="btn btn-primary" type="submit">Vérifier et appliquer</button>
        <button class="btn" type="button" data-restore>Revenir à la version d'avant</button></div>
      <p class="note" data-result role="status"></p></form>`;
}

function bindEdit(panel, item, data) {
  const form = panel.querySelector(".config-edit");
  const result = form.querySelector("[data-result]");
  const send = async (url, options, button) => {
    button.disabled = true;
    result.textContent = t("En cours… (jusqu'à une minute : l'outil redémarre)");
    try {
      const answer = await api(url, options);
      result.textContent = answer.result === "OK" ? t("Appliqué : l'outil est reparti.") : answer.result;
    } catch (error) {
      result.textContent = error.message;
    }
    button.disabled = false;
  };
  form.onsubmit = (event) => {
    event.preventDefault();
    const json = { compose: form.elements.namedItem("compose").value };
    if (data.env !== null) json.env = form.elements.namedItem("env").value;
    send(
      `/api/tools/${encodeURIComponent(item.id)}/config`,
      { method: "PUT", json },
      form.querySelector("[type=submit]"),
    );
  };
  form.querySelector("[data-restore]").onclick = (event) =>
    send(`/api/tools/${encodeURIComponent(item.id)}/config/restore`, { method: "POST" }, event.target);
}

export async function renderToolConfig(panel, item) {
  panel.innerHTML = `<pre class="tool-logs">${escapeHtml(t("Chargement…"))}</pre>`;
  let data;
  try {
    data = await api(`/api/tools/${encodeURIComponent(item.id)}/config`);
  } catch (error) {
    panel.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
    return;
  }
  const editable = !["jabba-app", "adresses", "acces-domaine"].includes(item.id) && !item.system;
  panel.innerHTML = t`<p class="note">Les mots de passe et les clés sont cachés.</p>
    <pre class="tool-logs">${escapeHtml(data.text)}</pre>
    ${editable ? t`<div class="actions"><button class="btn btn-small" type="button" data-edit-config>Modifier</button></div>` : ""}`;
  const edit = panel.querySelector("[data-edit-config]");
  if (edit)
    edit.onclick = () => {
      panel.innerHTML = editHtml(data);
      bindEdit(panel, item, data);
    };
}
