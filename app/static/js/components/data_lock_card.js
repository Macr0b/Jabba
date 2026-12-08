// Le disque de données chiffré : sur l'Accueil quand il est fermé (taper la phrase pour le rouvrir), et dans
// Disques la carte « Chiffrement » (le chiffrer une fois). La phrase va droit au serveur, jamais gardée
// (services/data_lock.py). Seul le disque de données se chiffre : les disques externes jamais.
//
// Sommaire :
//   partagé : unlockCardHtml(), loadUnlockCard(after), encryptionCardHtml(), loadEncryptionCard()
//   interne : STEPS, hours, encryptDialog
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { dialogElement, dialogForm, toast } from "./dialogs.js";

const STEPS = () => ({
  stopping: t("Arrêt des outils"),
  checking: t("Vérification du disque"),
  shrinking: t("Préparation de la place"),
  encrypting: t("Chiffrement en cours"),
  finishing: t("Dernières touches"),
});

export function unlockCardHtml() {
  return `<section class="card pad data-lock-card" id="home-unlock" hidden></section>`;
}

/** Fermé après un redémarrage : la phrase, puis tout repart. */
export async function loadUnlockCard(after) {
  const place = $("#home-unlock");
  if (!place) return;
  const lock = await api("/api/data-lock").catch(() => null);
  if (!lock?.locked || !place.isConnected) return;
  place.innerHTML = t`<h2>🔒 Disque de données verrouillé</h2>
    <p class="note">Le serveur a redémarré. Tape ta phrase pour rouvrir tes données : les outils (Nextcloud, Jellyfin, Papiers…) repartent tout seuls.</p>
    <form class="inline-form" id="unlock-form"><input type="password" name="phrase" autocomplete="current-password" required minlength="8" aria-label="${escapeHtml(t("Phrase du disque de données"))}" placeholder="${escapeHtml(t("Ta phrase"))}">
      <button class="btn btn-primary" type="submit">Déverrouiller</button></form>`;
  place.hidden = false;
  $("#unlock-form").onsubmit = async (event) => {
    event.preventDefault();
    const field = event.target.elements.namedItem("phrase");
    const button = event.target.querySelector("button");
    button.disabled = true;
    try {
      await api("/api/data-lock/unlock", { method: "POST", json: { phrase: field.value } });
      field.value = "";
      toast(t("Données rouvertes : les outils redémarrent"));
      after();
    } catch (error) {
      field.value = "";
      toast(error.message, true);
      button.disabled = false;
    }
  };
}

const hours = (bytes) => Math.max(1, Math.round(bytes / (110 * 1024 ** 2) / 3600));

export function encryptionCardHtml() {
  return `<section class="card pad" id="disk-encryption" hidden></section>`;
}

function encryptDialog(lock) {
  dialogForm.innerHTML = t`<h2>Chiffrer le disque de données</h2>
    <p class="note">Choisis une phrase (ou un mot de passe long). Après chaque redémarrage, Jabba te la demandera pour rouvrir tes données. <strong>Perdue, tes données sont perdues</strong> : seule la sauvegarde resterait. Range-la dans ton gestionnaire, et une copie sur papier ailleurs.</p>
    <label>Phrase<input type="password" name="phrase" autocomplete="new-password" minlength="8" required></label>
    <label>La même, encore une fois<input type="password" name="confirm" autocomplete="new-password" minlength="8" required></label>
    <label class="checkbox"><input type="checkbox" name="kept" required> Je l'ai rangée dans mon gestionnaire de mots de passe</label>
    <p class="note">Jabba et les outils s'arrêtent pendant le chiffrement (environ ${hours(lock.size)} h pour ce disque), puis reviennent tout seuls. Une coupure en route se reprend. Les disques externes ne sont pas touchés.</p>
    <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button><button class="btn btn-primary" value="yes" type="submit">Chiffrer</button></div>`;
  return new Promise((resolve) => {
    dialogElement.onclose = () => {
      const data = Object.fromEntries(new FormData(dialogForm));
      dialogForm.reset();
      resolve(dialogElement.returnValue === "yes" ? data : null);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}

export async function loadEncryptionCard() {
  const place = $("#disk-encryption");
  if (!place) return;
  const lock = await api("/api/data-lock").catch(() => null);
  if (!lock || !place.isConnected) return;
  const running = STEPS()[lock.step];
  const state = lock.encrypted
    ? t("🔒 Chiffré. Après un redémarrage, ta phrase le rouvre (sur l'Accueil).")
    : running
      ? t`⏳ ${running}${lock.progress ? ` : ${lock.progress}` : ""}`
      : lock.reason || t("Pas chiffré : volé, ce disque se lirait sur n'importe quel ordinateur.");
  const missing = !lock.backup_fresh && lock.can_encrypt;
  place.innerHTML = t`<h2>Chiffrement du disque de données</h2>
    <p>${escapeHtml(state)}</p>${lock.step === "failed" ? `<p class="note">⚠️ ${escapeHtml(lock.error)}</p>` : ""}
    <p class="note">Seul le disque de données (« Mes dossiers », papiers, photos, Nextcloud) se chiffre. Les disques externes restent lisibles partout, sous ta responsabilité.</p>
    ${missing ? `<p class="note">${escapeHtml(t("Il faut d'abord une sauvegarde réussie de moins de 24 heures : le chiffrement recopie tout le disque."))}</p>` : ""}
    ${lock.can_encrypt ? `<button class="btn" type="button" id="encrypt-start"${missing ? " disabled" : ""}>${escapeHtml(t("Chiffrer…"))}</button>` : ""}`;
  place.hidden = false;
  const button = $("#encrypt-start");
  if (!button) return;
  button.onclick = async () => {
    const answer = await encryptDialog(lock);
    if (!answer) return;
    try {
      await api("/api/data-lock/encrypt", { method: "POST", json: { phrase: answer.phrase, confirm: answer.confirm } });
      toast(t("Chiffrement lancé : Jabba s'arrête et reviendra tout seul à la fin."));
    } catch (error) {
      toast(error.message, true);
    }
    loadEncryptionCard();
  };
}
