// L'écran « serveur injoignable » (avec les premiers gestes) ; le Guide est dans guide.js.
//
// Sommaire :
//   partagé : rememberedServer, retryTimer, lastFailure, showUnreachable
import { toast } from "../components/dialogs.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatWhen } from "../core/format.js";
import { t } from "../core/i18n.js";

// ------------------------------------------------------------ serveur injoignable et aide
export const rememberedServer = {
  lire: (key) => {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  },
  write: (key, value) => {
    try {
      localStorage.setItem(key, value);
    } catch (_) {
      /* rien */
    }
  },
};
export let retryTimer = null;
export let lastFailure = "network";

export function showUnreachable(type) {
  lastFailure = type;
  const name = rememberedServer.lire("jabba-serveur") || t("le serveur");
  const latest = +rememberedServer.lire("jabba-dernier-contact") || 0;
  const offline = navigator.onLine === false;
  const tracks = offline
    ? [
        [
          t("Cet appareil n'a pas de connexion"),
          t("Vérifie le Wi-Fi ou les données mobiles de cet appareil, puis réessaie."),
        ],
      ]
    : type === "app"
      ? [
          [
            t("Une mise à jour est peut-être en cours"),
            t("Après « Installer », l'appli redémarre : attends 2 minutes, la page se rouvrira toute seule."),
          ],
          [
            t("L'appli Jabba s'est arrêtée"),
            t`${escapeHtml(name)} est allumé et joignable, mais l'appli ne répond pas. Redémarre le serveur (appui court sur le bouton d'alimentation, puis rallume-le) : l'appli repart toute seule.`,
          ],
        ]
      : [
          [
            t("Tailscale est-il connecté sur cet appareil ?"),
            t("Ouvre l'appli Tailscale : elle doit indiquer « Connected ». Sinon, active-la."),
          ],
          [
            t("Un VPN est-il actif ?"),
            t("Un autre VPN peut bloquer Tailscale et le réseau local. Coupe-le, puis réessaie."),
          ],
          [
            t`${escapeHtml(name[0].toUpperCase() + name.slice(1))} est-il allumé ?`,
            t(
              "Après une coupure de courant, il peut rester éteint : appuie sur son bouton d'alimentation et attends 2 minutes.",
            ),
          ],
          [
            t("Son câble réseau est-il branché ?"),
            t(
              "Vérifie le câble entre le serveur et la box, et que la box fonctionne (Internet marche sur tes autres appareils ?).",
            ),
          ],
        ];
  document.body.classList.add("unreachable");
  content.innerHTML = t`
    <div class="header"><div><h1>${type === "app" ? t("Jabba ne répond pas") : t`${escapeHtml(name[0].toUpperCase() + name.slice(1))} est injoignable`}</h1>
      <p class="subtitle">${latest ? t("Dernier contact réussi ") + formatWhen(new Date(latest).toISOString()).toLowerCase() + ". " : ""}Nouvel essai automatique toutes les 10 secondes.</p></div>
      <div class="actions"><a class="btn" href="#/aide?f=unreachable">Guide</a><button class="btn btn-primary" id="retry">Réessayer</button></div></div>
    <section class="card pad tracks">
      <h2>Pistes, dans l'ordre</h2>
      <ol>${tracks.map(([value, data]) => `<li><strong>${value}</strong><span>${data}</span></li>`).join("")}</ol>
    </section>
    <p class="note">Rien n'est perdu : les fichiers restent sur le serveur. Dès qu'il répond, cette page se recharge toute seule.</p>`;
  const attempt = async () => {
    try {
      const response = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      if (response.ok) location.reload();
    } catch (_) {
      /* toujours injoignable */
    }
  };
  $("#retry").onclick = () => {
    toast(t("Nouvel essai…"));
    attempt();
  };
  clearInterval(retryTimer);
  retryTimer = setInterval(attempt, 10000);
}
