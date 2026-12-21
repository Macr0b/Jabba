// Point d'entrée de l'interface : charge chaque écran, puis lance la navigation.
//
// Rangement des fichiers :
//   core/        les outils communs (appels au serveur, navigation, session admin, mise en forme)
//   components/  les morceaux d'écran réutilisés (fenêtres de dialogue, visionneuse, lecteur vidéo, alertes)
//   pages/       un fichier par écran (Accueil, Établi, Fichiers, Disques, Invités, Comptes, Système, Réglages…)
//
// Sommaire : la session (qui est connecté, mode invité, code d'entrée d'un QR code invité), puis le premier écran.
import "./pages/activity.js";
import "./pages/admins.js";
import "./pages/backups.js";
import "./pages/cloud.js";
import "./pages/connect.js";
import "./pages/disks.js";
import "./pages/files.js";
import "./pages/guest.js";
import "./pages/guests_admin.js";
import "./pages/help.js";
import "./pages/guide.js";
import "./pages/home.js";
import "./pages/settings.js";
import "./pages/favorites.js";
import "./pages/system.js";
import "./pages/tools.js";
import "./pages/chores.js";
import "./pages/page_watch.js";
import "./pages/papers.js";
import "./pages/photos.js";
import "./pages/photos_cleanup.js";
import "./pages/photos_print.js";
import "./pages/photos_sort.js";
import "./pages/shopping.js";
import "./pages/trash.js";
import "./pages/video_library.js";
import "./pages/workshop.js";
import { toast } from "./components/dialogs.js";
import { showPasswordReset, chooseMyPassword, logOut } from "./core/admin_session.js";
import { api } from "./core/api.js";
import { $, escapeHtml } from "./core/dom.js";
import { pages } from "./core/pages.js";
import { decorateNavigation, icon } from "./core/icons.js";
import { renderNav } from "./core/nav.js";
import { startTypography } from "./core/typography.js";
import { bindCommandPalette } from "./components/command_palette.js";
import { showError, router } from "./core/router.js";
import { state } from "./core/state.js";
import { rememberedServer } from "./pages/help.js";
import { t } from "./core/i18n.js";
import { renderServerSwitcher } from "./components/server_switcher.js";

window.addEventListener("hashchange", router);
decorateNavigation();
startTypography();
bindCommandPalette();
// Le bouton « Rechercher » du menu : la loupe, et le raccourci de cet ordinateur (⌘K avec une touche Commande, Ctrl K ailleurs).
document.querySelector(".nav-search")?.insertAdjacentHTML("afterbegin", icon("search", 18));
if (!/Mac|iPhone|iPad/.test(navigator.platform)) {
  const keys = document.querySelector(".nav-search-keys");
  if (keys) keys.textContent = t("Ctrl K");
}

(async () => {
  try {
    state.me = await api("/api/me");
    if (state.me.server) state.serverAccount = state.me.server.toLowerCase();
    if (state.me.admin && !state.me.admin.temporary)
      state.admin = {
        username: state.me.admin.username,
        rank: state.me.admin.rank,
        compte_serveur: state.me.admin.username === state.serverAccount,
      };
    document.body.classList.toggle("guest-mode", state.me.mode === "guest");
    $("#who").innerHTML =
      state.me.mode === "guest"
        ? t`<span class="who-text"><strong>Mode invité</strong><span>v${escapeHtml(state.me.version)}</span></span>`
        : t`<span class="avatar" aria-hidden="true">${escapeHtml(state.me.admin.username.slice(0, 1).toUpperCase())}</span>
          <span class="who-text"><strong>${escapeHtml(state.me.admin.username)}</strong><span>${state.me.admin.rank === "super" ? t("super admin") : "admin"} · v${escapeHtml(state.me.version)}</span></span>
          <a href="#" id="sign-out" class="icon-button" title="Se déconnecter" aria-label="Se déconnecter">${icon("logout", 18)}</a>`;
    renderNav();
    if (state.admin) renderServerSwitcher();
    const logoutLink = $("#sign-out");
    if (logoutLink)
      logoutLink.onclick = (event) => {
        event.preventDefault();
        logOut();
      };
    // QR code invité : http://<serveur>/?c=1234 → on entre tout seul, puis on retire le code de l'adresse.
    const code = new URLSearchParams(location.search).get("c");
    if (code && state.me.mode === "guest") {
      history.replaceState(null, "", location.pathname + "#/invite");
      try {
        await api("/api/guest/enter", { method: "POST", json: { code } });
      } catch (error) {
        toast(error.message, true);
      }
    }
    rememberedServer.write("jabba-serveur", state.me.server || "");
    rememberedServer.write("jabba-dernier-contact", String(Date.now()));
  } catch (error) {
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    if (location.hash === "#/aide") await pages.aide();
    else showError(error);
    return;
  }
  await router();
  if (state.me.password_reset) showPasswordReset();
  else if (state.me.admin && state.me.admin.temporary) chooseMyPassword(true).then((ok) => ok && location.reload());
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
