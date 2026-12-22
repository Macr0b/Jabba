// L'écran d'un outil de l'appli pas encore ajouté (Papiers, Photos…) : au lieu d'un « Oups », ce qu'il apporte
// et un bouton pour l'ajouter (super admin), ou à qui le demander. Un compte sans accès à l'outil le lit aussi.
//
// Sommaire :
//   partagé :  showToolOffer(page) (vrai si l'écran a été remplacé)
//   interne : TOOL_OF_PAGE
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { icon, toolIconName } from "../core/icons.js";
import { refreshNav } from "../core/nav.js";
import { state } from "../core/state.js";

// L'outil de chaque écran (les sous-écrans de Photos comptent pour Photos).
const TOOL_OF_PAGE = {
  atelier: "atelier",
  videotheque: "videotheque",
  courses: "courses",
  taches: "taches",
  papiers: "papiers",
  photos: "photos",
  menage: "photos",
  trier: "photos",
  imprimer: "photos",
  veille: "veille",
};

export function showToolOffer(page) {
  const id = TOOL_OF_PAGE[page];
  if (!id || !state.me || (state.me.tools || []).some((tool) => tool.id === id)) return false;
  const offer = (state.me.offers || []).find((tool) => tool.id === id);
  const super_admin = state.admin?.rank === "super";
  const action = !offer
    ? t`<p class="note">Ton compte n'a pas accès à cet outil : demande-le à un super admin.</p>`
    : super_admin
      ? t`<button class="btn btn-primary" type="button" id="offer-add">${icon("plus", 18)} Ajouter ${escapeHtml(offer.name)}</button><p class="note">Intégré à Jabba : rien à installer, il ne prend rien de plus.</p>`
      : t`<p class="note">Un super admin peut l'ajouter depuis l'Établi.</p>`;
  content.innerHTML = `<section class="tool-offer">
      <span class="tool-offer-icon icon" aria-hidden="true">${icon(toolIconName(id) || "tools", 40)}</span>
      <h1>${escapeHtml(offer?.name || t("Outil"))}</h1>
      ${offer ? `<p class="tool-offer-role">${escapeHtml(offer.role)}.</p>` : ""}
      ${action}
    </section>`;
  content.querySelector("#offer-add")?.addEventListener("click", async (event) => {
    event.currentTarget.disabled = true;
    try {
      await api(`/api/workbench/${encodeURIComponent(id)}/install`, { method: "POST", json: {} });
      await refreshNav();
      state.me.offers = (state.me.offers || []).filter((tool) => tool.id !== id);
      toast(t`${offer.name} est ajouté`);
      window.dispatchEvent(new Event("hashchange")); // l'écran de l'outil, maintenant qu'il est là
    } catch (error) {
      toast(error.message, true);
      event.currentTarget.disabled = false;
    }
  });
  return true;
}
