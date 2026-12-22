// La carte « Albums partagés » de l'écran Photos : un dossier de Photos (« Famille ») montré pour de bon à un
// groupe de Nextcloud. Tes proches l'ouvrent dans leur Nextcloud, sans autre outil. « Voir » : l'album en
// lecture seule. « Voir et ajouter » : en plus, un dossier de dépôt rangé dans « À ranger », que tu passes
// en revue avec Trier. Et des liens publics qui expirent, pour qui n'a pas de compte
// (components/photos_album_links.js). Données : services/photos_shares.py, services/photos_links.py.
//
// Sommaire :
//   partagé : renderAlbums
//   interne : albumRowHtml, chooseAlbum, chooseGroup, shareAlbum, stopAlbum
import { chooseFromMenu, confirmAction, dialogElement, dialogForm, toast } from "./dialogs.js";
import { bindLinks, linksHtml } from "./photos_album_links.js";
import { folderTargets, groupLabel } from "./share.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function albumRowHtml(album, cloud, modes) {
  const warning = album.missing ? t` · <strong>dossier introuvable : arrête ce partage</strong>` : "";
  return t`<li class="album-row"><span><strong>${escapeHtml(album.album.replaceAll("/", " › "))}</strong>
    <span class="note">avec ${escapeHtml(groupLabel(album.group, cloud))} · ${escapeHtml(modes[album.mode])}${warning}</span></span>
    <button class="btn btn-small" type="button" data-stop="${escapeHtml(album.pair)}">Arrêter</button></li>`;
}

/** Choisir un dossier de Photos, en descendant dans les dossiers (l'index de Photos, sans réveiller le disque). */
function chooseAlbum() {
  return new Promise((resolve) => {
    let chosen = null;
    async function show(folder) {
      const listing = await api("/api/photos/print/browse?folder=" + encodeURIComponent(folder));
      const folders = listing.folders.filter((name) => folder || name !== "À ranger");
      const rows = folders
        .map(
          (name) =>
            `<button class="folder-row" type="button" role="listitem" data-go="${escapeHtml(folder ? folder + "/" + name : name)}"><span class="ic-folder" aria-hidden="true"></span>${escapeHtml(name)}<span aria-hidden="true">›</span></button>`,
        )
        .join("");
      const up = folder.includes("/") ? folder.replace(/\/[^/]*$/, "") : "";
      dialogForm.innerHTML = t`<h2>Quel album partager ?</h2>
        <p class="chosen-path"><span class="note">Dans :</span> <strong>${escapeHtml([t("Photos"), ...(folder ? folder.split("/") : [])].join(" › "))}</strong></p>
        <div class="folder-list" role="list">${folder ? t`<button class="folder-row" type="button" role="listitem" data-go="${escapeHtml(up)}" data-up>↑ Dossier parent</button>` : ""}${rows || t('<p class="note">Pas de sous-dossier ici.</p>')}</div>
        <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
        <button class="btn btn-primary" value="yes" type="submit"${folder ? "" : " disabled"}>Partager ce dossier</button></div>`;
      dialogForm.querySelectorAll("[data-go]").forEach((button) => {
        button.onclick = () => show(button.dataset.go);
      });
      chosen = folder;
    }
    let confirmed = false;
    dialogForm.onsubmit = (event) => {
      confirmed = event.submitter?.value === "yes";
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(confirmed && chosen ? chosen : null);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
    show("").catch((error) => toast(error.message, true));
  });
}

// Avec qui : un rang, un groupe, ou un nouveau groupe (« Famille ») créé d'un geste.
async function chooseGroup(album, cloud) {
  const name = album.split("/").pop();
  const choices = folderTargets(cloud).map((group) => ({ text: groupLabel(group.id, cloud), id: group.id }));
  choices.push({ text: t`Nouveau groupe « ${name} »…`, create: true });
  const target = await chooseFromMenu(t`Partager « ${name} » avec…`, choices);
  if (!target || !target.create) return target;
  const group = await confirmAction({ title: t("Nom du groupe"), field: name, confirmLabel: t("Créer") });
  if (!group) return null;
  await api("/api/cloud/groups", { method: "POST", json: { name: group } });
  toast(t`Groupe « ${group} » créé : ajoute ses membres dans Comptes.`);
  return { text: group, id: group };
}

async function shareAlbum(reload) {
  let cloud;
  try {
    cloud = await api("/api/cloud");
    const album = await chooseAlbum();
    if (!album) return;
    const target = await chooseGroup(album, cloud);
    if (!target) return;
    const mode = await chooseFromMenu(t`${target.text} pourra…`, [
      { text: t("Voir l'album"), id: "view" },
      { text: t("Voir l'album et y proposer des photos (tu les tries avant)"), id: "contribute" },
    ]);
    if (!mode) return;
    await api("/api/photos/albums", { method: "POST", json: { album, group: target.id, mode: mode.id } });
    toast(t`« ${album.split("/").pop()} » partagé : il apparaît dans leur Nextcloud.`);
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

async function stopAlbum(pair, reload) {
  const ok = await confirmAction({
    title: t("Arrêter ce partage ?"),
    text: t(
      "L'album disparaît de leur Nextcloud. Aucune photo n'est effacée ; ce qu'ils avaient déposé reste dans « À ranger ».",
    ),
    confirmLabel: t("Arrêter le partage"),
  });
  if (!ok) return;
  try {
    await api(`/api/photos/albums/${encodeURIComponent(pair)}/stop`, { method: "POST" });
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

export async function renderAlbums(place) {
  const reload = () => renderAlbums(place);
  const [data, cloud] = await Promise.all([api("/api/photos/albums"), api("/api/cloud").catch(() => ({}))]);
  if (!cloud.groups) {
    place.innerHTML = t`<p class="note">Pour montrer un album à tes proches (ils l'ouvrent dans leur Nextcloud), ajoute d'abord Nextcloud dans l'Établi.</p><div class="actions"><a class="btn" href="#/outils">Ouvrir l'Établi</a></div>`;
    return;
  }
  const rows = data.albums.map((album) => albumRowHtml(album, cloud, data.modes)).join("");
  const links = linksHtml(data);
  place.innerHTML = t`<p class="note">Un dossier de Photos (« Famille »…) montré pour de bon à un groupe : ils le voient dans leur Nextcloud, et les nouvelles photos avec. S'ils peuvent en proposer, elles arrivent dans « À ranger » et tu les tries avant qu'elles entrent dans l'album.</p>
    ${rows || links.rows ? `<ul class="album-list">${rows}${links.rows}</ul>` : ""}
    <div class="actions"><button class="btn" type="button" data-share-album>Partager un album</button>${data.public ? links.button : ""}</div>
    ${data.public ? "" : links.button}`;
  bindLinks(place, data, chooseAlbum, reload);
  place.querySelector("[data-share-album]").onclick = () => shareAlbum(reload);
  place.querySelectorAll("[data-stop]").forEach((button) => {
    button.onclick = () => stopAlbum(button.dataset.stop, reload);
  });
}
