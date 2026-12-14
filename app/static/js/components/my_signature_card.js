// « Ma signature » : la signature et le paraphe dessinés une fois et gardés sur le serveur, pour les caler d'un toucher
// dans les cases de signature (Remplir et signer) et au bas des notes de frais. Dans Réglages › Moi et dans
// Papiers › Notes de frais. Gardée pour ce compte (/api/papers/signature, services/papers_sign.py).
//
// Sommaire :
//   partagé : loadMySignature(place)
//   interne : markHtml, render
import { confirmAction, toast } from "./dialogs.js";
import { drawSignature, signatureSvg } from "./sign_pad.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

/** Une des deux marques gardées (signature, paraphe) : son aperçu, Dessiner / Changer, Oublier. */
function markHtml(mark, value) {
  const name = mark === "initials" ? t("Mon paraphe") : t("Ma signature");
  const draw = mark === "initials" ? t("Dessiner mon paraphe") : t("Dessiner ma signature");
  return `<div class="my-mark" data-mark="${mark}"><h3>${escapeHtml(name)}</h3>
    ${value ? `<div class="my-signature${mark === "initials" ? " initials" : ""}">${signatureSvg(value)}</div>` : `<p class="note">${escapeHtml(t("Pas encore dessiné."))}</p>`}
    <div class="actions"><button class="btn${value ? "" : " btn-primary"}" type="button" data-sign-draw>${escapeHtml(value ? t("Changer") : draw)}</button>
      ${value ? `<button class="btn" type="button" data-sign-forget>${escapeHtml(t("Oublier"))}</button>` : ""}</div></div>`;
}

function render(place, marks) {
  place.innerHTML = t`<h2>Signature et paraphe</h2>
    <p class="note">Dessinés une fois, ta signature et ton paraphe se calent d'un toucher dans les cases des documents (Papiers › Remplir et signer, avec « Parapher toutes les pages ») et au bas de tes notes de frais.</p>
    <div class="my-marks">${markHtml("signature", marks.signature)}${markHtml("initials", marks.initials)}</div>`;
  place.querySelectorAll("[data-mark]").forEach((zone) => {
    const mark = zone.dataset.mark;
    zone.querySelector("[data-sign-draw]").onclick = async () => {
      const drawn = await drawSignature(mark);
      if (!drawn) return;
      try {
        const saved = await api("/api/papers/signature", { method: "PUT", json: { signature: drawn, mark } });
        toast(mark === "initials" ? t("Paraphe gardé") : t("Signature gardée"));
        render(place, { ...marks, [mark]: saved.signature });
      } catch (error) {
        toast(error.message, true);
      }
    };
    const forget = zone.querySelector("[data-sign-forget]");
    if (!forget) return;
    forget.onclick = async () => {
      const ok = await confirmAction({
        title: mark === "initials" ? t("Oublier ton paraphe ?") : t("Oublier ta signature ?"),
        text: t("Le tracé est retiré du serveur ; les documents déjà signés ne changent pas."),
        confirmLabel: t("Oublier"),
        danger: true,
      });
      if (!ok) return;
      await api("/api/papers/signature", { method: "PUT", json: { signature: null, mark } });
      render(place, { ...marks, [mark]: null });
    };
  });
}

/** Remplit la carte ; sans Papiers (outil pas activé), elle reste cachée. */
export async function loadMySignature(place) {
  if (!place) return;
  try {
    const found = await api("/api/papers/signature");
    place.hidden = false;
    render(place, found);
  } catch {
    place.hidden = true;
  }
}
