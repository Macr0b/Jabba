// Double vérification : la 2e étape de la connexion, et la carte de réglage (Réglages → Moi).
//
// Sommaire :
//   partagé : secondLoginStep, secondFactorCard
//   interne : toBuffer, toBase64url, creationOptions, requestOptions, credentialJson,
//             deviceName, showRecoveryCodes, addPasskey, addAuthenticatorApp, clearForOtherAccount, passkeysAvailable,
//             methodsHtml, newCodes, removeApp
import { api, formBody } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { state } from "../core/state.js";
import { confirmAction, dialogElement, dialogForm, toast } from "./dialogs.js";
import { t } from "../core/i18n.js";

const METHOD_LABELS = {
  app: t("Code de l'appli d'authentification"),
  recovery: t("Code de secours (8 lettres)"),
};
const passkeysAvailable = () => Boolean(window.PublicKeyCredential && navigator.credentials);

// ------------------------------------------------------------ clés d'accès : conversions pour le navigateur
function toBuffer(base64url) {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  return Uint8Array.from(atob(padded), (character) => character.charCodeAt(0)).buffer;
}

function toBase64url(buffer) {
  if (!buffer) return null;
  let text = "";
  new Uint8Array(buffer).forEach((byte) => (text += String.fromCharCode(byte)));
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function creationOptions(options) {
  return {
    ...options,
    challenge: toBuffer(options.challenge),
    user: { ...options.user, id: toBuffer(options.user.id) },
    excludeCredentials: (options.excludeCredentials || []).map((item) => ({ ...item, id: toBuffer(item.id) })),
  };
}

function requestOptions(options) {
  return {
    ...options,
    challenge: toBuffer(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((item) => ({ ...item, id: toBuffer(item.id) })),
  };
}

function credentialJson(credential) {
  const response = {};
  for (const name of ["clientDataJSON", "attestationObject", "authenticatorData", "signature", "userHandle"])
    if (credential.response[name]) response[name] = toBase64url(credential.response[name]);
  return { id: credential.id, rawId: toBase64url(credential.rawId), type: credential.type, response };
}

function deviceName() {
  const agent = navigator.userAgent;
  if (/iPhone/.test(agent)) return "iPhone";
  if (/iPad/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1)) return "iPad";
  if (/Macintosh/.test(agent)) return t("Mac");
  if (/Android/.test(agent)) return t("Android");
  if (/Windows/.test(agent)) return t("PC Windows");
  return t("Clé d'accès");
}

// ------------------------------------------------------------ connexion : 2e étape
// data = {etape, methodes} renvoyé par /api/admin/connexion. Renvoie la session ouverte, ou null.
export function secondLoginStep(data) {
  const methods = data.methods;
  let codeMethod = methods.includes("app") ? "app" : "recovery";
  return new Promise((resolve) => {
    let result = null;
    const withKey = methods.includes("passkey") && passkeysAvailable();
    dialogForm.innerHTML = t`<h2>Deuxième vérification</h2>
      <p>Ton mot de passe est bon. Prouve maintenant que c'est bien toi${withKey ? t(" avec ton visage, ton empreinte ou ta clé") : t(" avec un code")}.</p>
      ${withKey ? t('<button class="btn btn-primary wide-button" type="button" id="with-key">Utiliser le visage ou l\'empreinte</button>') : ""}
      <label class="field"><span id="code-label">${METHOD_LABELS[codeMethod]}</span>
        <input type="text" name="code" id="two-factor-code" autocomplete="one-time-code" inputmode="${codeMethod === "app" ? "numeric" : "text"}" autocapitalize="off" spellcheck="false"></label>
      ${methods.includes("app") && methods.includes("recovery") ? t('<button class="link" type="button" id="other-code">Utiliser un code de secours</button>') : ""}
      <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
      <button class="btn${withKey ? "" : " btn-primary"}" value="yes" type="submit">Valider le code</button></div>`;
    const send = async (json) => {
      try {
        result = await api("/api/admin/verification", { method: "POST", json: { step: data.step, ...json } }, true);
        dialogElement.close("done");
      } catch (error) {
        toast(error.message, true);
        if (/expirée/.test(error.message)) dialogElement.close("no");
      }
    };
    const otherCode = $("#other-code");
    if (otherCode)
      otherCode.onclick = () => {
        codeMethod = codeMethod === "app" ? "recovery" : "app";
        $("#code-label").textContent = METHOD_LABELS[codeMethod];
        $("#two-factor-code").inputMode = codeMethod === "app" ? "numeric" : "text";
        otherCode.textContent =
          codeMethod === "app" ? t("Utiliser un code de secours") : t("Utiliser l'appli d'authentification");
        $("#two-factor-code").focus();
      };
    const keyButton = $("#with-key");
    if (keyButton)
      keyButton.onclick = async () => {
        try {
          const options = await api("/api/admin/key/options", { method: "POST", json: { step: data.step } }, true);
          const credential = await navigator.credentials.get({ publicKey: requestOptions(options) });
          await send({ method: "passkey", credential: credentialJson(credential) });
        } catch (error) {
          toast(error.name === "NotAllowedError" ? t("Vérification annulée.") : error.message, true);
        }
      };
    dialogForm.onsubmit = (event) => {
      if (event.submitter && event.submitter.value === "yes") {
        event.preventDefault();
        send({ method: codeMethod, code: $("#two-factor-code").value });
      }
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(result);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
    if (!withKey) $("#two-factor-code").focus();
  });
}

// ------------------------------------------------------------ réglage
async function showRecoveryCodes(codes) {
  if (!codes) return;
  await new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>Tes codes de secours</h2>
      <p>Chaque code sert <strong>une seule fois</strong>, si tu n'as plus ton téléphone. Ils ne seront <strong>plus jamais affichés</strong> : enregistre-les dans l'app Mots de passe (notes de l'entrée Jabba) ou imprime-les.</p>
      <ol class="recovery-codes">${codes.map((code) => `<li>${escapeHtml(code)}</li>`).join("")}</ol>
      <div class="actions"><button class="btn" type="button" id="copy-codes">Copier</button><button class="btn btn-primary" value="ok" type="submit">C'est noté</button></div>`;
    dialogElement.onclose = () => resolve();
    dialogElement.returnValue = "";
    dialogElement.showModal();
    $("#copy-codes").onclick = async () => {
      try {
        await navigator.clipboard.writeText(codes.join("\n"));
        toast(t("Codes copiés"));
      } catch (_) {
        toast(t("Copie impossible : sélectionne-les à la main."), true);
      }
    };
  });
}

async function addPasskey() {
  const name = await formBody({
    title: t("Ajouter le visage ou l'empreinte"),
    text: t(
      "Ton appareil va te demander ton visage, ton doigt ou son code. Seule une clé publique est envoyée au serveur : ton visage et ton empreinte ne quittent jamais l'appareil.",
    ),
    fields: [{ name: "name", label: t("Nom de cet appareil"), value: deviceName() }],
    confirmLabel: t("Continuer"),
  });
  if (!name || name === "secondary") return;
  try {
    const options = await api("/api/two-factor/key/begin", { method: "POST" });
    const credential = await navigator.credentials.create({ publicKey: creationOptions(options) });
    const result = await api("/api/two-factor/key/end", {
      method: "POST",
      json: { credential: credentialJson(credential), name: name.name },
    });
    toast(t("Clé d'accès ajoutée"));
    await showRecoveryCodes(result.codes);
  } catch (error) {
    toast(error.name === "NotAllowedError" ? t("Ajout annulé.") : error.message, true);
  }
}

async function addAuthenticatorApp() {
  let started;
  try {
    started = await api("/api/two-factor/app/begin", { method: "POST" });
  } catch (error) {
    return toast(error.message, true);
  }
  const spaced = started.secret.match(/.{1,4}/g).join(" ");
  const codes = await new Promise((resolve) => {
    let result = null;
    dialogForm.innerHTML = t`<h2>Ajouter une appli d'authentification</h2>
      <p>Dans ton appli de codes (celle des mots de passe de ton téléphone, ou une appli d'authentification), ajoute un compte en scannant ce QR code. Sur ce même téléphone : touche « Copier la clé » et colle-la dans l'appli.</p>
      <img class="qr-two-factor" src="/api/two-factor/app/qr.svg?t=${Date.now()}" alt="QR code à scanner avec l'appli d'authentification" width="220" height="220">
      <p class="note">Clé : <code class="key-text">${escapeHtml(spaced)}</code> <button class="link" type="button" id="copy-key">Copier la clé</button></p>
      <label class="field"><span>Code à 6 chiffres affiché par l'appli</span>
        <input type="text" name="code" id="app-code" autocomplete="one-time-code" inputmode="numeric" autocapitalize="off"></label>
      <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
      <button class="btn btn-primary" value="yes" type="submit">Activer</button></div>`;
    $("#copy-key").onclick = async () => {
      try {
        await navigator.clipboard.writeText(started.secret);
        toast(t("Clé copiée"));
      } catch (_) {
        toast(t("Copie impossible : recopie-la à la main."), true);
      }
    };
    dialogForm.onsubmit = async (event) => {
      if (!event.submitter || event.submitter.value !== "yes") return;
      event.preventDefault();
      try {
        const answer = await api("/api/two-factor/app/end", {
          method: "POST",
          json: { code: $("#app-code").value },
        });
        result = { codes: answer.codes };
        dialogElement.close("done");
      } catch (error) {
        toast(error.message, true);
      }
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(result);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
    $("#app-code").focus();
  });
  if (!codes) return;
  toast(t("Appli d'authentification activée"));
  await showRecoveryCodes(codes.codes);
}

async function clearForOtherAccount() {
  const answers = await formBody({
    title: t("Retirer la double vérification d'un compte"),
    text: t(
      "Pour quelqu'un qui a perdu son téléphone et ses codes de secours. Il se connectera avec son seul mot de passe, puis pourra en ajouter une nouvelle.",
    ),
    fields: [{ name: "username", label: t("Identifiant du compte") }],
    confirmLabel: t("Retirer"),
  });
  if (!answers || answers === "secondary") return;
  try {
    await api("/api/two-factor/erase", { method: "POST", json: { username: answers.username } });
    toast(t("Double vérification retirée"));
  } catch (error) {
    toast(error.message, true);
  }
}

// La carte « Double vérification » de Réglages → Moi.
export async function secondFactorCard() {
  const element = $("#double");
  if (!element) return;
  const summary = await api("/api/two-factor");
  const lines = methodsHtml(summary);
  element.innerHTML = t`<h2>Double vérification</h2>
    <p class="note" style="margin:6px 0 12px">${
      summary.active
        ? t("Active : après ton mot de passe, Jabba demande une deuxième preuve.")
        : t(
            "Après ton mot de passe, Jabba demandera une deuxième preuve : ton visage, ton empreinte, ou le code d'une appli d'authentification. Un mot de passe volé ne suffira plus.",
          )
    }</p>
    ${summary.active && summary.codes_left < 3 ? t('<div class="banner" style="margin-bottom:12px"><span>Il te reste peu de codes de secours : crées-en de nouveaux.</span></div>') : ""}
    <div class="device-list">${lines}</div>
    <div class="actions" style="margin-top:12px">
      ${passkeysAvailable() ? t('<button class="btn" type="button" id="add-key">Ajouter le visage ou l\'empreinte</button>') : ""}
      ${summary.app ? "" : t('<button class="btn" type="button" id="add-app">Ajouter une appli d\'authentification</button>')}
      ${state.admin && state.admin.rank === "super" ? t('<button class="link" type="button" id="clear-other">Téléphone perdu (autre compte)</button>') : ""}
    </div>`;
  const refresh = () => secondFactorCard().catch((error) => toast(error.message, true));
  const bind = (selector, action) => {
    const button = element.querySelector(selector);
    if (button) button.onclick = () => action(button).then(refresh);
  };
  bind("#add-key", addPasskey);
  bind("#add-app", addAuthenticatorApp);
  bind("#clear-other", clearForOtherAccount);
  bind("#new-codes", newCodes);
  bind("#remove-app", removeApp);
  element.querySelectorAll("[data-remove-key]").forEach((button) => {
    button.onclick = async () => {
      if (!(await confirmAction({ title: t("Retirer cette clé d'accès ?"), confirmLabel: t("Retirer"), danger: true })))
        return;
      try {
        await api(`/api/two-factor/key/${encodeURIComponent(button.dataset.removeKey)}/remove`, { method: "POST" });
      } catch (error) {
        toast(error.message, true);
      }
      refresh();
    };
  });
}

// Ce qui sert déjà de deuxième preuve : clés, appli, codes de secours.
function methodsHtml(summary) {
  return [
    ...summary.keys.map(
      (
        key,
      ) => t`<div class="device"><span>${escapeHtml(key.name)} <span class="note">· visage, empreinte ou clé</span></span>
        <button class="btn btn-small" type="button" data-remove-key="${escapeHtml(key.id)}">Retirer</button></div>`,
    ),
    summary.app
      ? t`<div class="device"><span>Appli d'authentification</span><button class="btn btn-small" type="button" id="remove-app">Retirer</button></div>`
      : "",
    summary.active
      ? t`<div class="device"><span>Codes de secours <span class="note">· ${summary.codes_left} restant${summary.codes_left > 1 ? "s" : ""}</span></span>
        <button class="btn btn-small" type="button" id="new-codes">Nouveaux codes</button></div>`
      : "",
  ].join("");
}

// « Nouveaux codes » : les anciens ne marchent plus.
async function newCodes() {
  const ok = await confirmAction({
    title: t("Créer de nouveaux codes de secours ?"),
    text: t("Les anciens codes ne marcheront plus."),
    confirmLabel: t("Créer"),
  });
  if (!ok) return;
  try {
    const result = await api("/api/two-factor/codes", { method: "POST" });
    await showRecoveryCodes(result.codes);
  } catch (error) {
    toast(error.message, true);
  }
}

// Retirer l'appli d'authentification.
async function removeApp() {
  if (
    !(await confirmAction({
      title: t("Retirer l'appli d'authentification ?"),
      confirmLabel: t("Retirer"),
      danger: true,
    }))
  )
    return;
  try {
    await api("/api/two-factor/app/remove", { method: "POST" });
  } catch (error) {
    toast(error.message, true);
  }
}
