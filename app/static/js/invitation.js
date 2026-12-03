// Page d'arrivée d'un invité (/invitation?code=…) : il choisit son nom, son identifiant et son mot de
// passe, et entre dans Jabba connecté. Le lien ne sert qu'une fois (security/invitations.py).
//
// Sommaire :
//   interne : code, box, send, formHtml, show
import { escapeHtml } from "./core/dom.js";
import { t } from "./core/i18n.js";

const code = new URLSearchParams(location.search).get("code") || "";
const box = document.getElementById("invitation");

async function send(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "X-Jabba": "1", "Content-Type": "application/json" },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || body.error || t("Le serveur ne répond pas."));
  return body;
}

function formHtml(info) {
  const until = new Date(info.exp * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
  return t`<h1>Bienvenue sur Jabba</h1>
    <p><strong>${escapeHtml(info.by)}</strong> t'invite comme ${info.rank === "super" ? t("super admin") : "admin"}. Crée ton compte (lien valable jusqu'au ${escapeHtml(until)}, une seule fois).</p>
    <form id="join">
      <label>Ton nom<input name="name" autocomplete="name" required maxlength="60"></label>
      <label>Identifiant de connexion<input name="username" autocomplete="username" required autocapitalize="none" spellcheck="false"></label>
      <label>Mot de passe<input name="password" type="password" autocomplete="new-password" required minlength="15"></label>
      <p class="note">15 caractères au moins : une phrase que toi seul connais marche bien. Ton gestionnaire de mots de passe peut le retenir.</p>
      <label>Encore une fois<input name="again" type="password" autocomplete="new-password" required></label>
      <p class="note" id="join-error" role="alert"></p>
      <button class="btn btn-primary" type="submit">Créer mon compte</button>
    </form>`;
}

async function show() {
  try {
    box.innerHTML = formHtml(await send(`/api/invitation?code=${encodeURIComponent(code)}`));
  } catch (error) {
    box.innerHTML = t`<h1>Jabba</h1><p>${escapeHtml(error.message)}</p>`;
    return;
  }
  const form = document.getElementById("join");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(form));
    const error = document.getElementById("join-error");
    if (fields.password !== fields.again) {
      error.textContent = t("Les deux mots de passe ne sont pas les mêmes.");
      return;
    }
    form.querySelector("button").disabled = true;
    try {
      const { name, username, password } = fields;
      await send("/api/invitation", { method: "POST", body: JSON.stringify({ code, name, username, password }) });
      location.replace("/#/accueil"); // connecté : son compte Tailscale ouvre maintenant l'appli
    } catch (failure) {
      error.textContent = failure.message;
      form.querySelector("button").disabled = false;
    }
  };
}

show();
