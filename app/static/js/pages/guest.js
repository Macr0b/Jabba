// Mode invité : ce que voient les personnes sans compte (dossiers partagés, outils ouverts).
//
// Sommaire :
//   partagé : pages.invite (écran)
//   interne : guestFileUrl, showGuestFolder
import { toast } from "../components/dialogs.js";
import { THUMBNAIL_EXTENSIONS, extensionOf, kindOf } from "../components/viewer.js";
import { adminLogin } from "../core/admin_session.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatWhen } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError, router } from "../core/router.js";
import { state } from "../core/state.js";
import { t } from "../core/i18n.js";

// ------------------------------------------------------------ mode invité (sans connexion admin)
const guestFileUrl = (data, path, view = 0) =>
  `/api/guest/file?d=${encodeURIComponent(data)}&path=${encodeURIComponent(path)}${view ? "&view=1" : ""}`;

pages.invite = async (params) => {
  const data = await api("/api/guest/status");
  const title = state.me && state.me.server ? state.me.server[0].toUpperCase() + state.me.server.slice(1) : t("Jabba");
  const adminFooter = data.lan
    ? t`<p class="note center">Administration : depuis l'appli Jabba, par Tailscale.</p>`
    : t`<div class="center"><button class="btn btn-primary" id="login">Connexion admin</button></div>`;
  if (!data.active) {
    content.innerHTML = t`<div class="guest-home"><span class="logo big">J</span><h1>${escapeHtml(title)}</h1><p class="subtitle">L'accès invités est fermé pour le moment.</p></div>${adminFooter}`;
  } else if (!data.between) {
    content.innerHTML = t`<div class="guest-home"><span class="logo big">J</span><h1>Bienvenue chez ${escapeHtml(title)}</h1>
        <p class="subtitle">Tape le code d'accès à 4 chiffres (ou scanne le QR code).</p>
        <form id="code-form" class="code-form"><input name="code" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="one-time-code" aria-label="Code d'accès" placeholder="••••"><button class="btn btn-primary" type="submit">Entrer</button></form></div>${adminFooter}`;
    $("#code-form").onsubmit = async (event) => {
      event.preventDefault();
      try {
        await api("/api/guest/enter", { method: "POST", json: { code: event.target.code.value } });
        router();
      } catch (error) {
        toast(error.message, true);
      }
    };
    $("#code-form").code.focus();
  } else if (params.get("d")) {
    return showGuestFolder(params.get("d"), params.get("chemin") || "/");
  } else {
    content.innerHTML = t`<div class="header"><div><h1>${escapeHtml(title)}</h1><p class="subtitle">${data.lan ? t("Bienvenue ! Voici ce qui est partagé avec toi.") : t("Mode invité : ce que voient les invités. Connecte-toi pour tout le reste.")}</p></div></div>
      <section aria-label="Dossiers partagés"><h2 class="section-title">Dossiers</h2>
        <div class="tiles">${data.folders.map((item) => `<a class="card tile" href="#/invite?d=${encodeURIComponent(item.id)}"><span class="ic-tile folder" aria-hidden="true"></span><span class="tile-name">${escapeHtml(item.name)}</span><span class="note">${item.mode === "drop" ? t("Lire et déposer") : t("Lecture seule")}</span></a>`).join("") || t('<p class="note">Aucun dossier partagé.</p>')}</div></section>
      ${data.tools.length ? t`<section aria-label="Outils"><h2 class="section-title">Outils</h2><section class="card shortcut-list">${data.tools.map((item) => `<a href="${escapeHtml(item.link)}" target="_blank" rel="noopener"><span>${escapeHtml(item.name)} <span class="note">· ${escapeHtml(item.role)}</span></span><span>↗</span></a>`).join("")}</section></section>` : ""}
      ${adminFooter}`;
  }
  const button = $("#login");
  if (button) button.onclick = () => adminLogin();
};

async function showGuestFolder(folderId, path) {
  const data = await api(`/api/guest/files?d=${encodeURIComponent(folderId)}&path=${encodeURIComponent(path)}`);
  const link = (item) => `#/invite?d=${encodeURIComponent(folderId)}&chemin=${encodeURIComponent(item)}`;
  const parts = path.split("/").filter(Boolean);
  const thread = [
    t`<a href="#/invite">Accueil</a>`,
    parts.length
      ? `<a href="${link("/")}">${escapeHtml(data.folder.name)}</a>`
      : `<strong>${escapeHtml(data.folder.name)}</strong>`,
  ]
    .concat(
      parts.map((value, index) =>
        index === parts.length - 1
          ? `<strong>${escapeHtml(value)}</strong>`
          : `<a href="${link("/" + parts.slice(0, index + 1).join("/"))}">${escapeHtml(value)}</a>`,
      ),
    )
    .join('<span class="sep">/</span>');
  const dropZone = data.folder.mode === "drop";
  content.innerHTML = t`
    <div class="header"><div><h1>${escapeHtml(parts.length ? parts[parts.length - 1] : data.folder.name)}${dropZone ? "" : t('<span class="read-only">Lecture seule</span>')}</h1></div>
      ${dropZone ? t`<div class="actions"><button class="btn btn-primary" id="upload">Déposer des fichiers</button></div>` : ""}</div>
    <nav class="breadcrumb" aria-label="Emplacement">${thread}</nav>
    <section class="card table">
      ${
        data.items.length
          ? data.items
              .map(
                (item) => `<div class="row">
        <span class="name">${item.folder ? '<span class="ic-folder" aria-hidden="true"></span>' : THUMBNAIL_EXTENSIONS.includes(extensionOf(item.name)) ? `<span class="thumbnail" aria-hidden="true"><img alt="" loading="lazy" src="${guestFileUrl(folderId, item.path, 1)}"></span>` : `<span class="ic-file${kindOf(item.name) ? " " + kindOf(item.name) : ""}" aria-hidden="true"></span>`}
          <span>${item.folder ? `<a href="${link(item.path)}">${escapeHtml(item.name)}</a>` : `<a href="${guestFileUrl(folderId, item.path)}">${escapeHtml(item.name)}</a>`}<span class="mobile-detail">${item.folder ? "" : formatBytes(item.size)}</span></span></span>
        <span class="grey col-wide">${item.folder ? "" : formatBytes(item.size)}</span><span class="grey col-wide">${formatWhen(item.modified)}</span>
        ${item.folder ? "<span></span>" : t`<a class="btn btn-small" href="${guestFileUrl(folderId, item.path)}" aria-label="Télécharger ${escapeHtml(item.name)}">↓</a>`}</div>`,
              )
              .join("")
          : t('<div class="empty">Ce dossier est vide.</div>')
      }
      ${dropZone ? t`<div class="drop-zone" id="drop-zone">Glisse des fichiers ici pour les déposer</div>` : ""}
    </section><input type="file" id="choices" multiple hidden>`;
  if (!dropZone) return;
  const send = async (files) => {
    files = files.filter((item) => item.size || item.type);
    if (!files.length) return;
    const formData = new FormData();
    files.forEach((item) => formData.append("files", item, item.name));
    toast(t`Envoi de ${files.length} fichier${files.length > 1 ? "s" : ""}…`);
    try {
      const data = await api(`/api/guest/send?d=${encodeURIComponent(folderId)}&path=${encodeURIComponent(path)}`, {
        method: "POST",
        body: formData,
      });
      toast(`${data.sent.length} fichier${data.sent.length > 1 ? t("s déposés") : t(" déposé")}, merci !`);
    } catch (error) {
      toast(error.message, true);
    }
    showGuestFolder(folderId, path).catch(showError);
  };
  const choices = $("#choices");
  $("#upload").onclick = () => choices.click();
  choices.onchange = () => send([...choices.files]);
  const area = $(".table");
  const dropButton = $("#drop-zone");
  ["dragenter", "dragover"].forEach((value) =>
    area.addEventListener(value, (event) => {
      event.preventDefault();
      dropButton.classList.add("hover");
    }),
  );
  ["dragleave", "drop"].forEach((value) =>
    area.addEventListener(value, (event) => {
      event.preventDefault();
      if (value === "drop" || !area.contains(event.relatedTarget)) dropButton.classList.remove("hover");
    }),
  );
  area.addEventListener("drop", (event) => send([...event.dataTransfer.files]));
}
