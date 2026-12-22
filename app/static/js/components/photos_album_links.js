// Les liens publics d'albums, dans la carte « Albums partagés » de Photos (components/photos_albums_card.js) :
// pour quelqu'un sans compte. Le lien expire tout seul (7, 30 ou 90 jours) ; le mot de passe, en option, est
// fabriqué par Jabba et montré une seule fois. Données : services/photos_links.py.
//
// Sommaire :
//   partagé : linksHtml, bindLinks
//   interne : expiry, showLink, createLink, stopLink
import { chooseFromMenu, confirmAction, dialogElement, dialogForm, toast } from "./dialogs.js";
import { copyText } from "./tool_login.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const expiry = (link) => new Date((link.expires - 86400) * 1000).toLocaleDateString("fr-FR");

export function linksHtml(data) {
  const rows = data.links
    .map(
      (link) => t`<li class="album-row"><span><strong>${escapeHtml(link.album.replaceAll("/", " › "))}</strong>
        <span class="note">lien public · jusqu'au ${escapeHtml(expiry(link))}${link.password ? t(" · avec mot de passe") : ""}</span></span>
        <button class="btn btn-small" type="button" data-stop-link="${escapeHtml(link.id)}">Arrêter</button></li>`,
    )
    .join("");
  const button = data.public
    ? t`<button class="btn" type="button" data-new-link>Créer un lien public</button>`
    : t`<p class="note">Pour un lien public (quelqu'un sans compte), ouvre d'abord l'accès à Nextcloud par un domaine, dans <a href="#/reglages">Réglages</a>.</p>`;
  return { rows, button };
}

// Le lien tout juste créé : à copier maintenant (le mot de passe ne sera plus jamais montré).
function showLink(link) {
  dialogForm.innerHTML = t`<h2>Lien vers « ${escapeHtml(link.album.split("/").pop())} »</h2>
    <p class="note">Envoie-le à qui tu veux : il voit l'album et peut télécharger les photos, jusqu'au ${escapeHtml(expiry(link))}.</p>
    <p class="link-box"><code>${escapeHtml(link.url)}</code> <button class="btn btn-small" type="button" data-copy="${escapeHtml(link.url)}">Copier le lien</button></p>
    ${link.secret ? t`<p class="link-box">Mot de passe : <code>${escapeHtml(link.secret)}</code> <button class="btn btn-small" type="button" data-copy="${escapeHtml(link.secret)}">Copier</button></p><p class="note">Note-le ou envoie-le à part : Jabba ne le montrera plus.</p>` : ""}
    <div class="actions"><button class="btn btn-primary" value="ok" type="submit">C'est noté</button></div>`;
  dialogForm.querySelectorAll("[data-copy]").forEach((button) => {
    button.onclick = () => copyText(button.dataset.copy);
  });
  dialogElement.onclose = null;
  dialogElement.returnValue = "";
  dialogElement.showModal();
}

async function createLink(chooseAlbum, data, reload) {
  const album = await chooseAlbum();
  if (!album) return;
  const days = await chooseFromMenu(
    t("Combien de temps ?"),
    data.days.map((value) => ({ text: t`${value} jours`, value })),
  );
  if (!days) return;
  const protect = await chooseFromMenu(t("Avec un mot de passe ?"), [
    { text: t("Oui, Jabba en fabrique un"), value: true },
    { text: t("Non, le lien suffit"), value: false },
  ]);
  if (!protect) return;
  const link = await api("/api/photos/links", {
    method: "POST",
    json: { album, days: days.value, password: protect.value },
  });
  reload();
  showLink(link);
}

async function stopLink(id, reload) {
  const ok = await confirmAction({
    title: t("Arrêter ce lien ?"),
    text: t("Le lien ne mènera plus nulle part. Aucune photo n'est effacée."),
    confirmLabel: t("Arrêter le lien"),
  });
  if (!ok) return;
  await api(`/api/photos/links/${encodeURIComponent(id)}/stop`, { method: "POST" });
  reload();
}

export function bindLinks(place, data, chooseAlbum, reload) {
  const guarded = (run) => () => run().catch((error) => toast(error.message, true));
  const button = place.querySelector("[data-new-link]");
  if (button) button.onclick = guarded(() => createLink(chooseAlbum, data, reload));
  place.querySelectorAll("[data-stop-link]").forEach((element) => {
    element.onclick = guarded(() => stopLink(element.dataset.stopLink, reload));
  });
}
