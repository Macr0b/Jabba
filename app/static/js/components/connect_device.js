// « Connecter un appareil » (écran #/connecter, et menu de Nextcloud) : comme un cloud de fichiers, tes fichiers du serveur qui se
// synchronise avec le serveur, dans les deux sens (ajouts, changements et suppressions). Jabba reconnaît
// l'appareil, donne le bon téléchargement et l'adresse à coller ; la connexion se valide dans le navigateur.
//
// Sommaire :
//   partagé : renderConnectDevice
//   interne : deviceKind, serverAddress, SIGN_IN, STEPS, DOWNLOADS, stepsHtml, repairHtml
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const DOWNLOADS = {
  mac: ["https://nextcloud.com/install/#install-clients", t("Télécharger Nextcloud pour Mac")],
  windows: ["https://nextcloud.com/install/#install-clients", t("Télécharger Nextcloud pour Windows")],
  linux: ["https://nextcloud.com/install/#install-clients", t("Télécharger Nextcloud pour Linux")],
  iphone: ["https://apps.apple.com/app/id1125420102", t("Nextcloud sur l'App Store")],
  android: ["https://play.google.com/store/apps/details?id=com.nextcloud.client", t("Nextcloud sur Google Play")],
};

const SIGN_IN = () => [
  t("Ouvre Nextcloud, puis « Se connecter » et colle l'adresse ci-dessous."),
  t("Le navigateur s'ouvre : connecte-toi à Nextcloud (ou « Autoriser l'accès » si tu l'es déjà)."),
];

// Deux façons d'avoir ses fichiers sur un ordinateur : à la demande (nuages ☁️, presque rien sur le disque)
// ou tout en local, dans le dossier de son choix. Sur certains ordinateurs, le système impose l'un ou l'autre.
const STEPS = () => ({
  mac: {
    cloud: [
      t("Télécharge Nextcloud pour Mac et installe-le."),
      ...SIGN_IN(),
      t(
        "C'est fait : « Nextcloud » apparaît dans la barre latérale du Finder (Emplacements). Un nuage ☁️ = le fichier est sur le serveur, il arrive quand tu l'ouvres.",
      ),
      t(
        "Clic droit sur un dossier : « Toujours garder téléchargé » pour l'avoir sans réseau, « Retirer le téléchargement » pour libérer de la place.",
      ),
    ],
    local: [
      t("Télécharge Nextcloud pour Mac et installe-le."),
      ...SIGN_IN(),
      t("Dans Paramètres Nextcloud, sur ton compte : coupe l'intégration au Finder (fichiers virtuels)."),
      t(
        "« Ajouter une synchronisation de dossier » : choisis le dossier de ton ordinateur, garde « Tout synchroniser ».",
      ),
      t(
        "C'est fait : tout est copié dans ce dossier, utilisable sans réseau, et chaque changement part sur le serveur.",
      ),
    ],
  },
  windows: {
    cloud: [
      t("Télécharge Nextcloud pour Windows et installe-le."),
      ...SIGN_IN(),
      t("Choisis le dossier, et coche « Utiliser les fichiers virtuels au lieu de télécharger le contenu »."),
      t(
        "C'est fait : un nuage ☁️ = le fichier est sur le serveur. Clic droit : « Toujours conserver sur cet appareil » ou « Libérer de l'espace ».",
      ),
    ],
    local: [
      t("Télécharge Nextcloud pour Windows et installe-le."),
      ...SIGN_IN(),
      t("Choisis le dossier de ton ordinateur et garde « Tout synchroniser »."),
      t("C'est fait : tout est copié dans ce dossier, et chaque changement part sur le serveur."),
    ],
  },
  linux: {
    local: [
      t("Installe Nextcloud (paquet « nextcloud-desktop », ou le fichier AppImage du site)."),
      ...SIGN_IN(),
      t("Choisis le dossier de ton ordinateur et garde « Tout synchroniser »."),
      t("C'est fait : tout est copié dans ce dossier, et chaque changement part sur le serveur."),
    ],
  },
  iphone: {
    local: [
      t("Installe l'appli Nextcloud depuis l'App Store."),
      t("Ouvre-la, « Se connecter », colle l'adresse ci-dessous, puis connecte-toi."),
      t(
        "Dans l'app Fichiers : Parcourir → ⋯ → Modifier → active Nextcloud. Tes dossiers y apparaissent, téléchargés à la demande.",
      ),
    ],
  },
  android: {
    local: [
      t("Installe l'appli Nextcloud depuis Google Play."),
      t("Ouvre-la, « Se connecter », colle l'adresse ci-dessous, puis connecte-toi."),
    ],
  },
});

function deviceKind() {
  const agent = navigator.userAgent;
  if (/iPhone|iPad|iPod/.test(agent) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(agent))) return "iphone";
  if (/Android/.test(agent)) return "android";
  if (/Windows/.test(agent)) return "windows";
  if (/Macintosh/.test(agent)) return "mac";
  return "linux";
}

/** L'adresse publique (domaine) si elle marche, sinon celle de Tailscale. */
async function serverAddress(item) {
  const domain = await api("/api/domain").catch(() => null);
  if (domain && domain.active && domain.dns_ok && domain.certificate_ok)
    return { url: `https://${domain.address}`, everywhere: true };
  return { url: item.link, everywhere: false };
}

function stepsHtml(kind) {
  const [link, label] = DOWNLOADS[kind];
  const modes = STEPS()[kind];
  const list = (mode, hidden) =>
    `<ol class="note" data-mode="${mode}"${hidden ? " hidden" : ""}>${modes[mode].map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>`;
  const choice = modes.cloud
    ? `<fieldset class="mode-choice"><legend>${escapeHtml(t("Comment avoir tes fichiers ?"))}</legend>
      <label><input type="radio" name="mode-${kind}" value="cloud" checked> ${escapeHtml(t("À la demande ☁️ : presque rien sur le disque (conseillé)"))}</label>
      <label><input type="radio" name="mode-${kind}" value="local"> ${escapeHtml(kind === "mac" ? t("Tout sur cet ordinateur, dans le dossier de ton choix (sans les nuages : Apple impose l'un ou l'autre)") : t("Tout sur cet ordinateur, utilisable sans réseau"))}</label></fieldset>`
    : "";
  return `${choice}${modes.cloud ? list("cloud", false) + list("local", true) : list("local", false)}
    <p><a class="btn" href="${escapeHtml(link)}" target="_blank" rel="noopener">${escapeHtml(label)}</a></p>`;
}

/** Déjà relié, mais « déconnecté » ou « identifiants invalides » : souvent une ancienne adresse du serveur. */
function repairHtml(url) {
  return t`<details class="connect-repair"><summary>Déjà connecté, mais « déconnecté » ou « identifiants invalides » ?</summary>
    <p class="note">L'appli Nextcloud garde l'adresse du jour où tu l'as reliée. Regarde celle écrite sous ton nom, en haut de sa fenêtre : si ce n'est pas <strong>${escapeHtml(url)}</strong>, elle vise un ancien serveur.</p>
    <ol class="note"><li>Paramètres Nextcloud → ton compte → « Retirer le compte ». Rien n'est effacé sur le serveur.</li>
      <li>« Ajouter un compte » → « Se connecter », colle l'adresse ci-dessus, puis « Autoriser l'accès » dans le navigateur.</li></ol></details>`;
}

export async function renderConnectDevice(panel, item) {
  panel.innerHTML = `<p class="note">${escapeHtml(t("Un instant…"))}</p>`;
  const kind = deviceKind();
  const { url, everywhere } = await serverAddress(item);
  const names = {
    mac: t("Mac"),
    windows: t("Windows"),
    linux: t("Linux"),
    iphone: "iPhone / iPad",
    android: t("Android"),
  };
  const others = Object.keys(STEPS()).filter((other) => other !== kind);
  panel.innerHTML = t`<p class="note">Comme un cloud de fichiers : tes fichiers du serveur dans le Finder ou l'explorateur, synchronisés dans les deux sens. Sur le téléphone, à la demande.</p>
    <h3>Sur cet appareil (${escapeHtml(names[kind])})</h3>
    ${stepsHtml(kind)}
    <label class="field"><span>Adresse du serveur</span><input type="text" readonly value="${escapeHtml(url)}" data-address></label>
    <div class="actions"><button class="btn btn-primary" type="button" data-copy-text>Copier l'adresse</button></div>
    <p class="note">${
      everywhere
        ? t("Cette adresse marche partout, sans Tailscale : la même pour tes proches.")
        : t(
            "Cette adresse ne marche qu'avec Tailscale allumé. Pour une adresse qui marche partout : Réglages → Internet → Accès par le domaine.",
          )
    }</p>
    ${repairHtml(url)}
    <h3>Sur un autre appareil</h3>
    ${others
      .map((other) => `<details><summary>${escapeHtml(names[other])}</summary>${stepsHtml(other)}</details>`)
      .join("")}`;
  panel.onchange = (event) => {
    const radio = event.target.closest('.mode-choice input[type="radio"]');
    if (!radio) return;
    const place = radio.closest("fieldset").parentElement;
    place.querySelectorAll(":scope > ol[data-mode]").forEach((list) => {
      list.hidden = list.dataset.mode !== radio.value;
    });
  };
  panel.querySelector("[data-copy-text]").onclick = async () => {
    try {
      await navigator.clipboard.writeText(url);
      toast(t("Adresse copiée"));
    } catch {
      panel.querySelector("[data-address]").select();
    }
  };
}
