// Écran Corbeille : ce qui a été supprimé (disques et Nextcloud), à remettre en place ou à effacer.
//
// Sommaire :
//   partagé : pages.corbeille (écran)
//   interne : rowHtml, emptyTrash, entryMenu
import { chooseFromMenu, confirmAction, toast } from "../components/dialogs.js";
import { kindOf } from "../components/viewer.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatWhen } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";

pages.corbeille = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Corbeille</h1></div></div>${loadingHtml(4)}`;
  const data = await api("/api/trash");
  const element = data.items;
  const days = (value) => Math.max(0, data.kept - Math.floor((Date.now() / 1000 - value) / 86400));
  content.innerHTML = t`
    <div class="header"><div><h1>Corbeille</h1><p class="subtitle">Ce que tu as supprimé, gardé ${data.kept} jours puis effacé tout seul.</p></div>
      <a hidden data-parent href="#/fichiers">Fichiers</a>${element.length ? t`<div class="actions"><button class="btn btn-danger" id="empty-trash">Vider la corbeille</button></div>` : ""}</div>
    <section class="card table" aria-label="Éléments supprimés">
      <div class="row titles"><span>Nom</span><span class="col-wide">Taille</span><span class="col-wide">Supprimé</span><span></span></div>
      ${element.length ? element.map((item, index) => rowHtml(item, index, days)).join("") : t`<div class="empty">La corbeille est vide.</div>`}
    </section>
    <p class="note">Restaurer remet l'élément à sa place. Effacer pour de bon demande le mot de passe du serveur.</p>`;
  const reload = () => pages.corbeille().catch(showError);
  const emptyButton = $("#empty-trash");
  if (emptyButton) emptyButton.onclick = () => emptyTrash(element.length, reload);
  content
    .querySelectorAll(".btn-menu")
    .forEach((node) => node.addEventListener("click", () => entryMenu(element[+node.dataset.i], reload)));
};

// Une ligne : nom, d'où il venait, combien de jours il reste.
function rowHtml(item, index, days) {
  return t`
        <div class="row">
          <span class="name">${item.folder ? '<span class="ic-folder" aria-hidden="true"></span>' : `<span class="ic-file${kindOf(item.name) ? " " + kindOf(item.name) : ""}" aria-hidden="true"></span>`}
            <span>${escapeHtml(item.name)}<span class="path-detail">${item.origin ? t("Venait de ") + escapeHtml(item.origin) : t("Origine inconnue")} · encore ${days(item.deleted)} j</span></span></span>
          <span class="grey col-wide">${formatBytes(item.size)}</span>
          <span class="grey col-wide">${formatWhen(new Date(item.deleted * 1000).toISOString())}</span>
          <button class="btn-menu" data-i="${index}" aria-label="Actions pour ${escapeHtml(item.name)}">•••</button>
        </div>`;
}

// « Vider la corbeille » : tout effacer pour de bon, après confirmation.
async function emptyTrash(count, reload) {
  if (
    !(await confirmAction({
      title: t("Vider la corbeille ?"),
      text: t`Les ${count} éléments seront effacés pour de bon. Impossible de revenir en arrière.`,
      confirmLabel: t("Tout effacer"),
      danger: true,
    }))
  )
    return;
  try {
    await api("/api/trash/erase", { method: "POST", json: { everything: true } });
    toast(t("Corbeille vidée"));
  } catch (error) {
    toast(error.message, true);
  }
  reload();
}

// Le menu ••• d'un élément : le restaurer, ou l'effacer pour de bon.
async function entryMenu(entry, reload) {
  const choices = [];
  if (entry.origin)
    choices.push({
      text: t("Restaurer"),
      f: async () => {
        try {
          const data = await api("/api/trash/restore", {
            method: "POST",
            json: { id: entry.id, source: entry.source, origin: entry.origin },
          });
          toast(t`Restauré dans ${data.path}`);
        } catch (error) {
          toast(error.message, true);
        }
        reload();
      },
    });
  choices.push({
    text: t("Effacer pour de bon"),
    danger: true,
    f: async () => {
      if (
        !(await confirmAction({
          title: t`Effacer « ${entry.name} » pour de bon ?`,
          text: t("Impossible de revenir en arrière."),
          confirmLabel: t("Effacer"),
          danger: true,
        }))
      )
        return;
      try {
        await api("/api/trash/erase", {
          method: "POST",
          json: { id: entry.id, source: entry.source, name: entry.name },
        });
        toast(t("Effacé"));
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    },
  });
  const secondChoice = await chooseFromMenu(entry.name, choices);
  if (secondChoice) setTimeout(secondChoice.f, 50);
}
