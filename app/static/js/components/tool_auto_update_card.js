// Carte « Mises à jour des outils » (Réglages › Serveur) : les outils se mettent à jour tout seuls, aux heures de
// travail, avec retour en arrière si la nouvelle version ne repart pas (services/tool_auto_update.py). Activé
// d'office ; un outil peut en être exclu depuis sa carte de l'Établi (menu ••• › Réglages).
//
// Sommaire :
//   partagé : toolAutoUpdateCard
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { toast } from "./dialogs.js";

export async function toolAutoUpdateCard() {
  const element = $("#maj-outils");
  if (!element) return;
  const data = await api("/api/tools-auto-update");
  const superAdmin = state.admin && state.admin.rank === "super";
  const label = t("Mettre à jour les outils tout seul");
  element.innerHTML = `<h2>${escapeHtml(t("Mises à jour des outils"))}</h2>
    <label class="setting-row"><span><strong>${escapeHtml(label)}</strong><br><span class="note">${escapeHtml(
      data.enabled
        ? t(
            "Trois jours après la sortie d'une version (le temps qu'un problème soit repéré), aux heures de travail, un outil à la fois. Si elle ne repart pas, Jabba remet l'ancienne et te prévient. Pour exclure un outil : menu ••• › Réglages, dans l'Établi.",
          )
        : t("Jabba te prévient quand une nouvelle version sort ; tu l'installes depuis l'Établi."),
    )}</span></span>
    <button class="switch" role="switch" aria-checked="${data.enabled}" aria-label="${escapeHtml(label)}"${superAdmin ? "" : " disabled"}><span></span></button></label>`;
  element.querySelector(".switch").onclick = async (event) => {
    event.currentTarget.disabled = true;
    try {
      await api("/api/tools-auto-update", { method: "POST", json: { enabled: !data.enabled } });
      toast(data.enabled ? t("Mises à jour des outils : à la main") : t("Mises à jour des outils : tout seul"));
    } catch (error) {
      toast(error.message, true);
    }
    toolAutoUpdateCard().catch(() => {});
  };
}
