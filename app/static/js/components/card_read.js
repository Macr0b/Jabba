// « 📷 Lire ma carte d'identité » (réglages des notes de frais) et « 📷 Lire la carte grise » (frais
// kilométriques) : la photo ou le PDF part dans Papiers, Jabba la lit (services/card_reader.py) et remplit le
// formulaire ; rien n'est gardé tant qu'on n'a pas cliqué « Enregistrer ».
//
// Sommaire :
//   partagé : cardReadHtml(kind), bindCardRead(form, kind, fill)
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const LABELS = { identity: () => t("📷 Lire ma carte d'identité"), vehicle: () => t("📷 Lire la carte grise") };

export function cardReadHtml(kind) {
  return `<label class="btn btn-small card-read">${escapeHtml(LABELS[kind]())}<input type="file" accept="image/*,application/pdf" data-card-read="${kind}" hidden></label>`;
}

/** fill(read) : met ce qui a été lu dans le formulaire `form` (seulement ce qui a été trouvé). */
export function bindCardRead(form, kind, fill) {
  const input = form.querySelector(`[data-card-read="${kind}"]`);
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    body.append("kind", kind);
    toast(t("Lecture de la carte…"));
    try {
      const result = await api("/api/expenses/card", { method: "POST", body });
      fill(result.read);
      toast(t("Lu ! Vérifie, puis « Enregistrer ». La carte est rangée dans Papiers."));
    } catch (error) {
      toast(error.message, true);
    }
    input.value = "";
  };
}
