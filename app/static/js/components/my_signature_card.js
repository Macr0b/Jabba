// « Ma signature » : la signature dessinée une fois et gardée sur le serveur, pour la caler ensuite d'un toucher
// dans les cases de signature (Remplir et signer) et au bas des notes de frais. Dans Réglages › Moi et dans
// Papiers › Notes de frais. Gardée pour ce compte (/api/papers/signature, services/papers_sign.py).
//
// Sommaire :
//   partagé : loadMySignature(place)
//   interne : render
import { confirmAction, toast } from "./dialogs.js";
import { drawSignature, signatureSvg } from "./sign_pad.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function render(place, signature) {
  place.innerHTML = t`<h2>Ma signature</h2>
    <p class="note">Dessinée une fois, elle se cale d'un toucher dans les cases de signature des documents (Papiers › Remplir et signer) et au bas de tes notes de frais.</p>
    ${signature ? `<div class="my-signature">${signatureSvg(signature)}</div>` : t`<p class="note">Pas encore de signature.</p>`}
    <div class="actions"><button class="btn${signature ? "" : " btn-primary"}" type="button" data-sign-draw>${escapeHtml(signature ? t("Changer") : t("Dessiner ma signature"))}</button>
      ${signature ? t`<button class="btn" type="button" data-sign-forget>Oublier</button>` : ""}</div>`;
  place.querySelector("[data-sign-draw]").onclick = async () => {
    const drawn = await drawSignature();
    if (!drawn) return;
    try {
      const saved = await api("/api/papers/signature", { method: "PUT", json: { signature: drawn } });
      toast(t("Signature gardée"));
      render(place, saved.signature);
    } catch (error) {
      toast(error.message, true);
    }
  };
  const forget = place.querySelector("[data-sign-forget]");
  if (forget)
    forget.onclick = async () => {
      const ok = await confirmAction({
        title: t("Oublier ta signature ?"),
        text: t("Elle est retirée du serveur ; les documents déjà signés ne changent pas."),
        confirmLabel: t("Oublier"),
        danger: true,
      });
      if (!ok) return;
      await api("/api/papers/signature", { method: "PUT", json: { signature: null } });
      render(place, null);
    };
}

/** Remplit la carte ; sans Papiers (outil pas activé), elle reste cachée. */
export async function loadMySignature(place) {
  if (!place) return;
  try {
    const found = await api("/api/papers/signature");
    place.hidden = false;
    render(place, found.signature);
  } catch {
    place.hidden = true;
  }
}
