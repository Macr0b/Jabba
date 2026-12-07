// Sauvegardes : l'exercice de restauration (services/backup_drill.py). Une fois par mois, Jabba relit une
// part de la sauvegarde et compare quelques fichiers restaurés à leur original : on sait qu'elle se
// restaure, pas seulement qu'elle s'est faite. « Tester maintenant » le lance tout de suite.
//
// Sommaire :
//   partagé : drillHtml(data), bindDrill(reload)
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { formatWhen } from "../core/format.js";
import { t } from "../core/i18n.js";
import { toast } from "./dialogs.js";

export function drillHtml(data) {
  const drill = data.drill || {};
  const when = drill.date ? formatWhen(new Date(drill.date * 1000).toISOString()) : "";
  const state = !drill.date
    ? t("Pas encore fait : le premier part pendant les prochaines heures de travail.")
    : drill.ok
      ? t`Réussi ${when} : ${drill.part}ᵉ douzième des données relu, ${drill.checked} fichier(s) restauré(s) identiques à l'original.`
      : t`Raté ${when} : ${drill.error}`;
  const disabled = data.in_progress || !data.plugged || !data.ready;
  return t`<section class="card pad" style="margin-top:16px"><div class="card-header"><h2>Exercice de restauration</h2>
      <button class="btn" type="button" id="drill-start"${disabled ? " disabled" : ""}>Tester maintenant</button></div>
    <p class="note" style="margin-top:8px">Chaque mois, Jabba vérifie que la sauvegarde se restaure vraiment : une part des données relue et déchiffrée (tout y passe en un an), et quelques fichiers récupérés comparés à l'original. Rien n'est écrit ni remplacé.</p>
    <p>${drill.date ? (drill.ok ? "✅ " : "⚠️ ") : ""}${escapeHtml(state)}</p></section>`;
}

export function bindDrill(reload) {
  const button = $("#drill-start");
  if (!button) return;
  button.onclick = async () => {
    button.disabled = true;
    try {
      await api("/api/backups/drill", { method: "POST" });
      toast(t("Exercice lancé : le résultat s'affiche ici quand il est fini (quelques minutes à une heure)."));
    } catch (error) {
      toast(error.message, true);
    }
    reload();
  };
}
