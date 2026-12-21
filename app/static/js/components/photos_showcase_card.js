// Carte « Immich en vitrine » de l'écran Photos (services/photos_showcase.py). Immich montre le dossier Photos
// en lecture seule ; ce qu'on y fait (corbeille, albums), Jabba le fait sur les fichiers. Selon l'état :
// Immich à installer (Établi), à brancher (un bouton), à relier une fois (e-mail et mot de passe Immich),
// ou branché (les règles, le dernier passage, « Mettre à jour », « Ouvrir Immich », « Débrancher »).
//
// Sommaire :
//   partagé : renderShowcase(place)
//   interne : rulesHtml, linkedHtml, loginHtml, plugHtml, bind, plug, login, sync, unplug
import { confirmAction, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { timeAgo } from "../core/format.js";
import { t } from "../core/i18n.js";
import { followTask } from "../core/tasks.js";

function rulesHtml() {
  return t`<ul class="showcase-rules">
    <li>Chaque dossier est un album d'Immich (« 2024 › Vacances »), tenu à jour ; un dossier renommé garde son album.</li>
    <li>Une photo mise à la corbeille dans Immich part dans la corbeille de Jabba (30 jours) ; restaurée dans Immich, elle revient.</li>
    <li>Une photo de « À ranger » ajoutée à l'album d'un dossier est rangée dans ce dossier ; un nouvel album fait seulement de photos de « À ranger » devient un dossier.</li>
    <li>Une photo retirée de l'album de son dossier et ajoutée à celui d'un autre change de dossier. Renommer l'album d'un dossier renomme le dossier.</li>
    <li>Un album « À imprimer · Mamie » remplit la sélection « Mamie » de À imprimer.</li>
    <li>Immich ne peut rien effacer ni changer dans tes dossiers : c'est Jabba qui fait tout, avec sa corbeille.</li></ul>`;
}

function linkedHtml(data) {
  const last = data.last_run ? t`dernier passage : ${timeAgo(data.last_run)}` : t("premier passage dans 2 minutes");
  const error = data.error ? `<p class="showcase-error">⚠️ ${escapeHtml(data.error)}</p>` : "";
  const open = data.address
    ? t`<a class="btn" href="${escapeHtml(data.address)}" target="_blank" rel="noopener">Ouvrir Immich</a>`
    : "";
  return (
    t`<p class="note">Immich montre ton dossier Photos. ${data.albums} album(s) tenu(s) à jour · ${escapeHtml(last)}.</p>` +
    error +
    rulesHtml() +
    `<div class="actions">${open}` +
    t`<button class="btn" type="button" data-showcase="sync">Mettre à jour maintenant</button><button class="btn btn-danger" type="button" data-showcase="unplug">Débrancher</button></div>`
  );
}

function loginHtml() {
  return t`<p class="note">Immich a déjà un compte : donne une fois son e-mail et son mot de passe. Jabba les range dans Identifiants et s'en sert seulement pour fabriquer sa clé d'accès.</p>
    <form class="showcase-login" data-showcase-form>
      <label class="field"><span>E-mail Immich</span><input type="email" name="email" autocomplete="username" autocapitalize="off" spellcheck="false" required></label>
      <label class="field"><span>Mot de passe Immich</span><input type="password" name="password" autocomplete="current-password" required></label>
      <div class="actions"><button class="btn btn-primary" type="submit">Relier Immich</button></div>
    </form>`;
}

function plugHtml(data) {
  if (!data.installed)
    return t`<p class="note">Immich (dans l'Établi) peut servir de vitrine à ton dossier Photos : la chronologie, la carte, les visages, la recherche, et ses applis de téléphone. Une fois installé, il se branche tout seul ici.</p><div class="actions"><a class="btn" href="#/outils">Voir l'Établi</a></div>`;
  return (
    t`<p class="note">Brancher Immich sur ton dossier Photos : Immich redémarre une minute avec l'accès à tes dossiers (en lecture seule), puis Jabba le relie, sans rien te demander si possible.</p>` +
    rulesHtml() +
    t`<div class="actions"><button class="btn" type="button" data-showcase="plug">Brancher Immich</button></div>`
  );
}

function bind(place) {
  place.querySelectorAll("[data-showcase]").forEach((button) => {
    const run = { plug, sync, unplug }[button.dataset.showcase];
    button.onclick = () => run(place, button);
  });
  const form = place.querySelector("[data-showcase-form]");
  if (form) form.onsubmit = (event) => (event.preventDefault(), login(place, form));
}

async function plug(place, button) {
  button.disabled = true;
  try {
    const task = await api("/api/photos/showcase/plug", { method: "POST" });
    if (task?.id) await followTask(task);
  } catch (error) {
    toast(error.message, true);
  }
  renderShowcase(place);
}

async function login(place, form) {
  try {
    await api("/api/photos/showcase/login", {
      method: "POST",
      json: { email: form.email.value, password: form.password.value },
    });
    toast(t("Immich est relié : ses albums suivent tes dossiers d'ici quelques minutes."));
  } catch (error) {
    toast(error.message, true);
  }
  renderShowcase(place);
}

async function sync(place, button) {
  button.disabled = true;
  try {
    await api("/api/photos/showcase/sync", { method: "POST" });
  } catch (error) {
    toast(error.message, true);
  }
  renderShowcase(place);
}

async function unplug(place) {
  const sure = await confirmAction({
    title: t("Débrancher Immich ?"),
    text: t(
      "Immich ne montrera plus le dossier Photos et ses albums de dossiers disparaissent. Tes fichiers ne bougent pas.",
    ),
    confirmLabel: t("Débrancher"),
    danger: true,
  });
  if (!sure) return;
  try {
    await api("/api/photos/showcase/unplug", { method: "POST" });
  } catch (error) {
    toast(error.message, true);
  }
  renderShowcase(place);
}

export async function renderShowcase(place) {
  try {
    const data = await api("/api/photos/showcase");
    if (data.linked) place.innerHTML = linkedHtml(data);
    else if (data.need_login && data.installed) place.innerHTML = loginHtml();
    else place.innerHTML = plugHtml(data);
    bind(place);
  } catch (error) {
    place.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
  }
}
