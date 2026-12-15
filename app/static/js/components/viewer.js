// Visionneuse : photos, PDF, textes, et le lien vers le lecteur vidéo ou Jellyfin.
//
// Sommaire :
//   partagé : THUMBNAIL_EXTENSIONS, extensionOf, kindOf, viewUrl, downloadUrl, entryIcon, viewerElement, openViewer,
//             openDocument
//   interne : EXTENSIONS, watchInJellyfin
import { toast } from "./dialogs.js";
import { startVideo, activePlayer } from "./player.js";
import { api, formBody } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

// ------------------------------------------------------------ fichiers
const EXTENSIONS = {
  image: ["jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "bmp", "svg", "tif", "tiff"],
  // Hors mp4, m4v, mov et webm, la vidéo est convertie par le serveur (lecteur vidéo).
  video: ["mp4", "m4v", "mov", "webm", "mkv", "avi", "wmv", "flv", "mpg", "mpeg", "m2ts", "mts", "3gp", "ogv", "divx"],
  audio: ["mp3", "m4a", "aac", "wav", "flac", "ogg", "opus"],
  pdf: ["pdf"],
  text: ["txt", "md", "csv", "log", "json", "yaml", "yml", "ini", "conf", "srt", "nfo", "py", "sh"],
};
export const THUMBNAIL_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "bmp", "tif", "tiff"];
export const extensionOf = (name) => (name.includes(".") ? name.split(".").pop().toLowerCase() : "");
export const kindOf = (name) =>
  Object.keys(EXTENSIONS).find((item) => EXTENSIONS[item].includes(extensionOf(name))) || null;
export const viewUrl = (item) => "/api/files/view?path=" + encodeURIComponent(item);
export const downloadUrl = (item) => "/api/files/download?path=" + encodeURIComponent(item);

// size : 128 pour la liste, 256 pour la grille.
export function entryIcon(entry, size = 128) {
  if (entry.folder) return `<span class="ic-folder${entry.external ? " ext" : ""}" aria-hidden="true"></span>`;
  if (THUMBNAIL_EXTENSIONS.includes(extensionOf(entry.name))) {
    return `<span class="thumbnail" aria-hidden="true"><img alt="" loading="lazy" src="/api/files/preview?path=${encodeURIComponent(entry.path)}&size=${size}"></span>`;
  }
  return `<span class="ic-file${kindOf(entry.name) ? " " + kindOf(entry.name) : ""}" aria-hidden="true"></span>`;
}

// Aperçu impossible (fichier abîmé, format inconnu) : on remet l'icône de fichier.
// Écouté ici plutôt qu'avec onerror="…", que la politique de sécurité de la page bloque.
document.addEventListener(
  "error",
  (event) => {
    const image = event.target;
    if (image.tagName !== "IMG" || !image.parentNode || !image.parentNode.classList.contains("thumbnail")) return;
    image.parentNode.className = "ic-file";
    image.remove();
  },
  true,
);

// Visionneuse : photos, vidéos, musique, PDF et textes, sans quitter l'appli.
export const viewerElement = $("#viewer");
export async function openViewer(list, index) {
  const entry = list[index];
  const item = kindOf(entry.name);
  const visible = list.filter((item) => !item.folder && kindOf(item.name));
  const position = visible.indexOf(entry);
  let body;
  if (item === "image") body = `<img src="${viewUrl(entry.path)}" alt="${escapeHtml(entry.name)}">`;
  else if (item === "video")
    body = t`<div class="player" id="player"><p class="note">Préparation de la vidéo…</p></div>`;
  else if (item === "audio")
    body = `<div class="audio"><span class="ic-file audio big" aria-hidden="true"></span><audio src="${viewUrl(entry.path)}" controls autoplay></audio></div>`;
  else if (item === "pdf") body = `<iframe src="${viewUrl(entry.path)}" title="${escapeHtml(entry.name)}"></iframe>`;
  else body = t`<pre class="text">Chargement…</pre>`;
  viewerElement.innerHTML = t`
    <div class="viewer-bar">
      <button class="btn btn-small" data-v="fermer">✕ Fermer</button>
      <strong class="viewer-name">${escapeHtml(entry.name)}</strong>
      <span class="actions">
        ${visible.length > 1 ? t`<button class="btn btn-small" data-v="prec" aria-label="Précédent">‹</button><span class="note">${position + 1} / ${visible.length}</span><button class="btn btn-small" data-v="suiv" aria-label="Suivant">›</button>` : ""}
        ${item === "pdf" ? t`<a class="btn btn-small" href="${viewUrl(entry.path)}" target="_blank" rel="noopener">Plein écran ↗</a>` : ""}
        ${item === "video" ? t`<button class="btn btn-small" data-v="jellyfin">Regarder dans Jellyfin</button>` : ""}
        <a class="btn btn-small" href="${downloadUrl(entry.path)}">Télécharger</a>
      </span>
    </div>
    <div class="viewer-body">${body}</div>`;
  if (!viewerElement.open) viewerElement.showModal();
  const goTo = (data) => {
    const session = (position + data + visible.length) % visible.length;
    openViewer(list, list.indexOf(visible[session]));
  };
  viewerElement.querySelector('[data-v="fermer"]').onclick = () => viewerElement.close();
  const previousButton = viewerElement.querySelector('[data-v="prec"]');
  const nextButton = viewerElement.querySelector('[data-v="suiv"]');
  if (previousButton) previousButton.onclick = () => goTo(-1);
  if (nextButton) nextButton.onclick = () => goTo(1);
  viewerElement.onkeydown = (event) => {
    if (item === "video") return;
    /* flèches = ±10 s dans le lecteur */ if (event.key === "ArrowLeft" && previousButton) goTo(-1);
    if (event.key === "ArrowRight" && nextButton) goTo(1);
  };
  const jellyfin = viewerElement.querySelector('[data-v="jellyfin"]');
  if (jellyfin) jellyfin.onclick = () => watchInJellyfin(entry).catch((error) => toast(error.message, true));
  if (item === "video")
    startVideo(entry).catch((error) => {
      const playerArea = $("#player");
      if (playerArea) playerArea.innerHTML = `<div class="viewer-message"><p>${escapeHtml(error.message)}</p></div>`;
    });
  const media = viewerElement.querySelector("audio");
  if (media)
    media.addEventListener("error", () => {
      viewerElement.querySelector(".viewer-body").innerHTML =
        t`<div class="viewer-message"><p>Ce format ne se lit pas dans le navigateur.</p><p class="note">${item === "video" ? t("Regarde-le dans Jellyfin, ou télécharge-le.") : t("Télécharge-le pour l'écouter.")}</p></div>`;
    });
  if (item === "text") {
    try {
      const response = await fetch(viewUrl(entry.path), { headers: { Range: "bytes=0-1048575" } });
      if (!response.ok) throw new Error(t`Erreur ${response.status}`);
      const value = await response.text();
      const preview = viewerElement.querySelector("pre.text");
      if (preview) preview.textContent = value;
    } catch (error) {
      const preview = viewerElement.querySelector("pre.text");
      if (preview) preview.textContent = error.message;
    }
  }
}
viewerElement.addEventListener("close", () => {
  if (activePlayer) activePlayer.end();
  viewerElement.innerHTML = "";
});

// Ouvre ce film dans Jellyfin. La première fois, Jabba demande la clé d'accès Jellyfin.
async function watchInJellyfin(entry) {
  const url = "/api/jellyfin/find?path=" + encodeURIComponent(entry.path);
  let response = await fetch(url, { credentials: "same-origin" });
  let body = await response.json().catch(() => ({}));
  if (response.status === 409 && body.detail && body.detail.jellyfin_key) {
    const answers = await formBody({
      title: t("Relier Jabba à Jellyfin"),
      text: t(
        "Une seule fois : dans Jellyfin, Tableau de bord → Clés API → +, nom « Jabba », puis copie la clé et colle-la ici.",
      ),
      fields: [{ name: "key", label: t("Clé API Jellyfin"), hint: t("32 caractères") }],
      confirmLabel: t("Relier"),
    });
    if (!answers || answers === "secondary") return;
    await api("/api/jellyfin/key", { method: "POST", json: { key: answers.key } });
    toast(t("Jabba est relié à Jellyfin"));
    response = await fetch(url, { credentials: "same-origin" });
    body = await response.json().catch(() => ({}));
  }
  if (!response.ok)
    throw new Error((body.detail && (body.detail.message || body.detail)) || t`Erreur ${response.status}`);
  if (activePlayer) {
    const element = $("#player video");
    if (element) element.pause();
  }
  window.open(body.link, "_blank", "noopener");
}

/** Un document (Papiers…) montré dans Jabba, avec « Fermer » : une appli installée n'a pas de bouton retour,
 * un PDF ouvert seul y laisserait coincé. « Ouvrir à part » reste là pour une fenêtre à lui. */
export function openDocument({ url, name, download }) {
  viewerElement.innerHTML = t`
    <div class="viewer-bar">
      <button class="btn btn-small" data-v="fermer">✕ Fermer</button>
      <strong class="viewer-name">${escapeHtml(name)}</strong>
      <span class="actions">
        <a class="btn btn-small" href="${escapeHtml(url)}" target="_blank" rel="noopener">Ouvrir à part ↗</a>
        <a class="btn btn-small" href="${escapeHtml(url)}" download="${escapeHtml(download || name)}">Télécharger</a>
      </span>
    </div>
    <div class="viewer-body"><iframe src="${escapeHtml(url)}" title="${escapeHtml(name)}"></iframe></div>`;
  viewerElement.querySelector('[data-v="fermer"]').onclick = () => viewerElement.close();
  viewerElement.onkeydown = null;
  if (!viewerElement.open) viewerElement.showModal();
}
