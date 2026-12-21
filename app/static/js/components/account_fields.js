// Les champs qui reviennent dans plusieurs fenêtres de comptes : le rang d'un admin, le nouveau mot de passe
// (tapé deux fois). Écrits une seule fois, pour que les textes et les règles restent les mêmes partout.
//
// Sommaire :
//   partagé : rankFields(superAdmin), newPasswordFields()
import { t } from "../core/i18n.js";

/** Le choix du rang, seulement pour un super admin (les autres ajoutent des admins simples). */
export function rankFields(superAdmin) {
  if (!superAdmin) return [];
  return [
    {
      name: "rank",
      label: t("Rang"),
      options: [
        ["admin", t("Admin")],
        ["super", t("Super admin")],
      ],
      value: "admin",
    },
  ];
}

/** Le nouveau mot de passe et sa confirmation : la fenêtre vérifie ensuite qu'ils sont identiques. */
export function newPasswordFields() {
  return [
    {
      name: "new",
      type: "password",
      label: t("Nouveau mot de passe (15 caractères minimum, une phrase de quelques mots convient)"),
      autocomplete: "new-password",
    },
    {
      name: "confirmation",
      type: "password",
      label: t("Nouveau mot de passe, encore une fois"),
      autocomplete: "new-password",
    },
  ];
}
