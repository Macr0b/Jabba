// Écran Photos. Tes photos sont de vrais dossiers (« Mes dossiers › Photos » de base) ; l'appli Nextcloud du
// téléphone envoie la pellicule dans « À ranger ». Les photos abîmées s'affichent au-dessus de tout, puis quatre
// onglets :
//   Ranger   : Trier (le bouton principal), le Ménage, les photos sans date, les doublons écartés à l'arrivée ;
//   Partager : les albums partagés (components/photos_albums_card.js) et À imprimer ;
//   Bilan    : le dossier, le bilan par année, comment faire arriver les photos, « Copier sur une clé » ;
//   Immich   : la vitrine (components/photos_showcase_card.js).
// Ouvert avec ?trier (l'icône sur le téléphone) : va droit à Trier.
// Outil de l'appli, à activer dans l'Établi. Données : services/photos.py.
//
// Sommaire :
//   partagé : pages.photos (écran)
//   interne : PHOTO_TABS, photoTab, nextcloudPath, arrivalHtml, yearsHtml, undatedHtml, discardedHtml, damagedHtml,
//             sortTabHtml, shareTabHtml, chooseRoot
import { renderKeyCopy } from "../components/key_copy.js";
import { renderAlbums } from "../components/photos_albums_card.js";
import { renderShowcase } from "../components/photos_showcase_card.js";
import { pickFolder } from "../components/folder_picker.js";
import { toast } from "../components/dialogs.js";
import { tabToolbarHtml } from "../components/tab_toolbar.js";
import { bindTabs, tabsHtml } from "../components/tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, timeAgo } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

const PHOTO_TABS = [
  ["ranger", t("Ranger")],
  ["partager", t("Partager")],
  ["bilan", t("Bilan")],
  ["immich", t("Immich")],
];
let photoTab = null; // rien de choisi : « Ranger », ou « Bilan » tant qu'il n'y a aucune photo

const nextcloudPath = (root) => root.replaceAll("/", " › ") + t(" › À ranger");

function arrivalHtml(data) {
  return t`<details class="card pad photos-arrival"${data.files ? "" : " open"}><summary><h2>Faire arriver tes photos</h2></summary>
    <p class="note">Depuis ton téléphone, l'appli Nextcloud envoie toute seule les nouvelles photos sur le serveur. Rien n'est supprimé du téléphone ni de son stockage en ligne.</p>
    <ol class="note">
      <li>Dans l'appli Nextcloud : réglages → « Téléversement automatique » (« Auto upload »).</li>
      <li>Comme dossier de destination, choisis <strong>${escapeHtml(nextcloudPath(data.root))}</strong>.</li>
      <li>Active les photos <em>et</em> les vidéos (une photo animée part avec sa petite vidéo), et les sous-dossiers par année et par mois.</li>
      <li>Ouvre l'appli Nextcloud de temps en temps : le téléphone limite les envois quand elle est fermée.</li></ol>
    <p class="note">Pour le gros rapatriement du début, un ordinateur ira plus vite : dépose les photos exportées dans « À ranger » (dossier Nextcloud, ou Fichiers). Jabba écarte tout seul les doublons exacts.</p></details>`;
}

function yearsHtml(data) {
  const rows = data.years
    .map(
      (item) =>
        `<tr><td>${escapeHtml(item.year)}</td><td>${item.count}</td><td>${escapeHtml(formatBytes(item.size))}</td></tr>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Bilan</h2>
    <p><strong>${data.files}</strong> fichier(s), ${escapeHtml(formatBytes(data.size))} · <strong>${data.inbox}</strong> dans « À ranger » · ${escapeHtml(formatBytes(data.free))} libres sur ce disque</p>
    ${rows ? t`<table class="photos-years"><thead><tr><th>Année</th><th>Fichiers</th><th>Taille</th></tr></thead><tbody>${rows}</tbody></table>` : ""}
    <p class="note">Compare avec ton téléphone, année par année, pour être sûr que rien ne manque. Avant de tout rapatrier, il faut à peu près la taille de ta photothèque (dans les réglages du cloud de ton téléphone), doublons compris.</p>
    <p class="note">Tout le dossier est relu aux heures de travail. Index : ${escapeHtml(timeAgo(data.scanned))} · relecture des empreintes : ${escapeHtml(timeAgo(data.verified))}.</p></section>`;
}

function undatedHtml(data) {
  if (!data.undated_count) return "";
  return t`<details class="card pad"><summary><h2>Sans date de prise de vue (${data.undated_count})</h2></summary>
    <p class="note">Souvent des photos reçues par messagerie ou des captures d'écran : elles n'ont pas de date à l'intérieur. La correction des dates par lot viendra plus tard.</p>
    <ul class="photos-list">${data.undated.map((path) => `<li>${escapeHtml(path)}</li>`).join("")}</ul></details>`;
}

function discardedHtml(data) {
  if (!data.discarded.length) return "";
  return t`<details class="card pad"><summary><h2>Doublons écartés à l'arrivée (${data.discarded.length})</h2></summary>
    <p class="note">Ces fichiers étaient identiques, octet pour octet, à une photo déjà là. Ils sont dans la <a href="#/corbeille">corbeille</a> pendant 30 jours ; remis de la corbeille, ils restent.</p>
    <ul class="photos-list">${data.discarded.map((item) => t`<li>${escapeHtml(item.path)} <span class="note">= ${escapeHtml(item.twin)} · ${escapeHtml(timeAgo(item.t))}</span></li>`).join("")}</ul></details>`;
}

function damagedHtml(data) {
  if (!data.damaged.length) return "";
  return t`<section class="card pad photos-damaged"><h2>⚠️ Photos abîmées (${data.damaged.length})</h2>
    <p>Ces fichiers ont changé sans que personne n'y touche (disque fatigué ?). Reprends-les dans la <a href="#/sauvegardes">sauvegarde</a> ou sur ta clé, et regarde la santé des <a href="#/disques">disques</a>.</p>
    <ul class="photos-list">${data.damaged.map((path) => `<li>${escapeHtml(path)}</li>`).join("")}</ul></section>`;
}

// L'onglet « Ranger » : Trier (le bouton principal de l'écran), le Ménage, les photos sans date et les doublons
// écartés à l'arrivée.
function sortTabHtml(data) {
  const sort = data.inbox ? t`<a class="btn btn-primary" href="#/trier">Trier ${data.inbox} photo(s)</a>` : "";
  const note = data.inbox
    ? t("Vide « À ranger » photo par photo : un geste range la photo dans son dossier, la suivante arrive.")
    : t("Rien à trier pour l'instant : « À ranger » est vide.");
  return t`<div class="grid" data-tab="ranger">${tabToolbarHtml(escapeHtml(note), sort)}
    <section class="card pad"><h2>Ménage</h2><p class="note">Les doublons exacts et la même photo en plusieurs versions : la meilleure est gardée, le choix t'est montré avant, et ce qui part reste 30 jours dans la corbeille.</p><div class="actions"><a class="btn" href="#/menage">Ouvrir le Ménage</a></div></section>
    ${undatedHtml(data)}${discardedHtml(data)}</div>`;
}

// L'onglet « Partager » : les albums montrés aux proches, et les sélections à imprimer.
function shareTabHtml() {
  return t`<div class="grid" data-tab="partager">
    <section class="card pad photos-albums"><h2>Albums partagés</h2><div id="photos-albums"></div></section>
    <section class="card pad"><h2>À imprimer</h2><p class="note">Des sélections de photos à faire tirer, sans dossier de copies, avec le nombre de tirages de chacune ; puis une clé USB pour la borne.</p><div class="actions"><a class="btn" href="#/imprimer">Ouvrir À imprimer</a></div></section></div>`;
}

async function chooseRoot() {
  const parent = await pickFolder({ title: t("Où mettre le dossier Photos ?"), confirmLabel: t("Mettre Photos ici") });
  if (!parent) return;
  try {
    await api("/api/photos/root", { method: "PUT", json: { path: parent + "/Photos" } });
    pages.photos();
  } catch (error) {
    toast(error.message, true);
  }
}

pages.photos = async (params) => {
  if (params?.has("trier")) return location.replace("#/trier"); // l'icône « Photos » du téléphone ouvre Trier
  const header = t`<div class="header"><div><h1>Photos</h1><p class="subtitle">Tes photos dans de vrais dossiers, lisibles partout : ordinateur, Nextcloud, ou un disque branché ailleurs.</p></div></div>`;
  content.innerHTML = header + loadingHtml(3);
  const data = await api("/api/photos");
  if (!data.root) {
    content.innerHTML =
      header +
      t`<section class="card pad"><h2>Où ranger tes photos ?</h2><p class="note">Un seul dossier Photos, dans « Mes dossiers » ou sur un disque du serveur. Il pourra déménager plus tard, avec tout ce qu'il contient.</p><div class="actions"><button class="btn btn-primary" type="button" id="photos-root">Choisir le dossier…</button></div></section>`;
    $("#photos-root").onclick = chooseRoot;
    return;
  }
  const current = photoTab || (data.files ? "ranger" : "bilan");
  content.innerHTML =
    header +
    damagedHtml(data) +
    tabsHtml(
      PHOTO_TABS.map(([key, name]) => [key, name, key === "ranger" ? data.inbox : 0]),
      current,
    ) +
    sortTabHtml(data) +
    shareTabHtml() +
    t`<div class="grid" data-tab="bilan">${tabToolbarHtml(t`Dossier : <a href="#/fichiers?chemin=${encodeURIComponent("/" + data.root)}">${escapeHtml(data.root.replaceAll("/", " › "))}</a>`)}` +
    (data.files ? yearsHtml(data) + arrivalHtml(data) : arrivalHtml(data) + yearsHtml(data)) +
    t`<section class="card pad"><h2>Copie sur une clé</h2><p class="note">Une copie de sécurité de tes photos sur une clé USB branchée au serveur. C'est un filet en plus : la vraie sauvegarde reste le second disque.</p><div id="photos-key"></div></section></div>` +
    t`<div class="grid" data-tab="immich"><section class="card pad photos-showcase"><h2>Immich en vitrine</h2><div id="photos-showcase"></div></section></div>`;
  bindTabs(content, current, (key) => (photoTab = key));
  renderKeyCopy($("#photos-key"), ["/" + data.root]);
  renderShowcase($("#photos-showcase"));
  renderAlbums($("#photos-albums")).catch((error) => toast(error.message, true));
};
