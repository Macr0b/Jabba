// « Installer sur cet appareil » : faire d'un outil une vraie appli (Dock de l'ordinateur, écran d'accueil du téléphone).
// Un site ne peut pas installer un autre site : Jabba ouvre l'outil et dit les deux clics à faire,
// selon le navigateur utilisé.
//
// Sommaire :
//   partagé : renderInstallAsApp
//   interne : browserSteps, insideTheApp, fromTheApp
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function browserSteps() {
  const agent = navigator.userAgent;
  const iPhone = /iPhone|iPad|iPod/.test(agent) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(agent));
  if (iPhone)
    return t(
      "Dans Safari : bouton Partager (le carré avec une flèche), puis « Sur l'écran d'accueil », puis « Ajouter ».",
    );
  if (/Android/.test(agent))
    return t("Dans Chrome : menu ⋮, puis « Ajouter à l'écran d'accueil » ou « Installer l'appli ».");
  if (/Edg\//.test(agent))
    return t("Dans Edge : menu …, puis « Applications » → « Installer ce site en tant qu'application ».");
  if (/Firefox\//.test(agent))
    return t("Firefox ne sait pas installer un site comme appli : ouvre Jabba dans Safari ou Chrome pour le faire.");
  if (/Chrome\//.test(agent))
    return t(
      "Dans Chrome : l'icône d'installation au bout de la barre d'adresse, ou menu ⋮ → « Caster, enregistrer et partager » → « Installer la page en tant qu'appli ».",
    );
  return t("Dans Safari : menu Fichier, puis « Ajouter au Dock », puis « Ajouter ».");
}

// Dans l'appli Jabba installée, le téléphone rouvre ici tout lien de Jabba (un éclair, et rien) : il faut
// passer par le navigateur. On donne l'adresse à copier et les gestes à faire.
const insideTheApp = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

function fromTheApp(panel, item) {
  const address = new URL(item.link, location.href).href;
  panel.innerHTML = `<p class="note">${escapeHtml(t`Tu es dans l'appli Jabba : le téléphone ouvrirait ${item.name} ici. Copie l'adresse, ouvre le navigateur, colle-la, puis :`)}</p>
    <p><strong>${escapeHtml(browserSteps())}</strong></p>
    <p class="note"><code>${escapeHtml(address)}</code></p>
    <div class="actions"><button class="btn btn-primary" type="button" data-copy-app>${escapeHtml(t("Copier l'adresse"))}</button></div>`;
  panel.querySelector("[data-copy-app]").onclick = async (event) => {
    try {
      await navigator.clipboard.writeText(address);
      event.target.textContent = t("Adresse copiée ✓");
    } catch {
      event.target.textContent = address;
    }
  };
}

export function renderInstallAsApp(panel, item) {
  // Papiers, Courses… (interface_files.APPS) : leur propre page d'installation (nom et icône à eux, ouverture direct sur l'outil).
  if (item.app) item = { ...item, link: item.app };
  if (insideTheApp()) return fromTheApp(panel, item);
  panel.innerHTML = `<p class="note">${escapeHtml(t`${item.name} devient une appli à part, avec sa propre fenêtre et son icône. Ouvre-le dans le navigateur, puis :`)}</p>
    <p><strong>${escapeHtml(browserSteps())}</strong></p>
    <div class="actions"><a class="btn btn-primary" href="${escapeHtml(item.link)}" target="_blank" rel="noopener">${escapeHtml(t`Ouvrir ${item.name} dans le navigateur`)}</a></div>`;
}
