// Écran « Tes fichiers sur tes appareils » (#/connecter), ouvert depuis Fichiers : comment retrouver ses fichiers
// du serveur dans le Finder, l'explorateur ou le téléphone. Les étapes suivent l'appareil, et l'adresse à
// copier est celle de ce serveur (son domaine s'il marche, sinon Tailscale) : connect_device.js.
//
// Sommaire :
//   partagé : pages.connecter (écran)
import { renderConnectDevice } from "../components/connect_device.js";
import { api } from "../core/api.js";
import { $, content } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

pages.connecter = async () => {
  const header = t`<div class="header"><div><h1>Tes fichiers sur tes appareils</h1><p class="subtitle">Les étapes suivent l'appareil sur lequel tu es, et l'adresse à copier est celle de ton serveur.</p></div></div>`;
  content.innerHTML = header + loadingHtml();
  const tools = await api("/api/tools");
  const nextcloud = tools.find((item) => item.id === "nextcloud");
  if (!nextcloud || nextcloud.installed === false || !nextcloud.link) {
    content.innerHTML =
      header +
      t`<section class="card pad"><p>Il faut d'abord Nextcloud : c'est lui qui garde tes fichiers et les envoie à tes appareils.</p><p class="note">Dans l'<a href="#/outils">Établi</a>, active Nextcloud, puis reviens ici.</p></section>`;
    return;
  }
  content.innerHTML = header + `<section class="card pad connect-page" id="connect-device"></section>`;
  await renderConnectDevice($("#connect-device"), nextcloud);
};
