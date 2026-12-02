// Qui a accès à un outil (menu « ••• » → Accès, super admin) : tout le monde, ou seulement les statuts
// et les comptes cochés. Ceux qui n'y ont pas accès ne le voient plus (Établi, Favoris, accueil) ; pour
// les outils de l'appli (atelier, vidéothèque), le serveur refuse aussi leurs données.
// Tout se fait dans la carte, sans fenêtre par-dessus. Serveur : security/tool_access.py.
//
// Sommaire :
//   partagé : renderToolAccess
//   interne : checkboxHtml, accessHtml, readChoice
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function checkboxHtml(kind, value, label, checked) {
  return `<label class="check-line"><input type="checkbox" data-${kind}="${escapeHtml(value)}"${checked ? " checked" : ""}> ${escapeHtml(label)}</label>`;
}

function accessHtml(item, data) {
  const rankNames = { super: t("Super admins"), admin: t("Admins") };
  const rule = data.rules[item.id];
  const ranks = data.ranks.map((rank) =>
    checkboxHtml("rank", rank.id, rankNames[rank.id] || rank.name, rule?.ranks.includes(rank.id)),
  );
  const people = data.accounts.map((person) =>
    checkboxHtml(
      "account",
      person.username,
      `${person.name} (${person.rank === "super" ? t("super admin") : t("admin")})`,
      rule?.accounts.includes(person.username),
    ),
  );
  const external = item.built_in
    ? ""
    : t`<p class="note">${escapeHtml(item.name)} a sa propre adresse et ses propres comptes : c'est sa page de connexion qui le ferme vraiment. Jabba, lui, ne le montre plus et ne donne plus ses identifiants.</p>`;
  return t`<p class="note">Qui peut ouvrir ${escapeHtml(item.name)} ?</p>
    <label class="check-line"><input type="radio" name="access-${escapeHtml(item.id)}" value="everyone"${rule ? "" : " checked"}> Tous les comptes</label>
    <label class="check-line"><input type="radio" name="access-${escapeHtml(item.id)}" value="some"${rule ? " checked" : ""}> Seulement…</label>
    <fieldset class="access-choice"${rule ? "" : " hidden"}><legend class="note">Par statut</legend>${ranks.join("")}
      ${people.length ? `<p class="note">${t("Ou compte par compte")}</p>${people.join("")}` : ""}
      <p class="note">Le compte du serveur (${escapeHtml(data.server)}) garde toujours l'accès.</p></fieldset>
    ${external}
    <div class="actions"><button class="btn btn-primary" type="button" data-save-access>Enregistrer</button></div>`;
}

function readChoice(panel) {
  const checked = (kind) => [...panel.querySelectorAll(`[data-${kind}]:checked`)].map((box) => box.dataset[kind]);
  return {
    everyone: panel.querySelector('input[type="radio"]:checked').value === "everyone",
    ranks: checked("rank"),
    accounts: checked("account"),
  };
}

export async function renderToolAccess(panel, item) {
  panel.innerHTML = `<p class="note">${t("Chargement…")}</p>`;
  let data;
  try {
    data = await api("/api/workbench/access");
  } catch (error) {
    panel.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
    return;
  }
  panel.innerHTML = accessHtml(item, data);
  const choice = panel.querySelector(".access-choice");
  panel.querySelectorAll('input[type="radio"]').forEach((radio) => {
    radio.onchange = () => (choice.hidden = radio.value === "everyone" && radio.checked);
  });
  panel.querySelector("[data-save-access]").onclick = async () => {
    const body = readChoice(panel);
    try {
      await api(`/api/workbench/${encodeURIComponent(item.id)}/access`, { method: "PUT", json: body });
      toast(body.everyone ? t`${item.name} : tous les comptes` : t`${item.name} : accès enregistré`);
      panel.hidden = true;
    } catch (error) {
      toast(error.message, true);
    }
  };
}
