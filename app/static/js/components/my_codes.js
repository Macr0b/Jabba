// « Mes codes », dans Réglages → Sécurité (super admin) : tous les codes qui existent autour du serveur, à quoi
// ils servent et où ils sont rangés. Jabba ne montre jamais un code ici : seulement quoi en faire.
// « Fiche à imprimer » : les codes à garder, avec une ligne vide pour chacun, à remplir à la main et à
// ranger chez soi (une copie qui ne dépend ni du serveur, ni du trousseau).
//
// Sommaire :
//   partagé : myCodesCard
//   interne : codeHtml, sheetHtml, printSheet, GROUPS
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";

const GROUPS = [
  ["keychain", t("À garder dans ton trousseau")],
  ["jabba", t("Gardés par Jabba : rien à retenir")],
  ["delete", t("Tu peux les supprimer de ton trousseau")],
];

function codeHtml(code) {
  const missing = code.arrangement !== "delete" && !code.present;
  return `<li class="${missing ? "code-absent" : ""}"><strong>${escapeHtml(code.name)}</strong>${missing ? ` <span class="badge p-grey">${escapeHtml(t("pas encore"))}</span>` : ""}
    <br><span class="note">${escapeHtml(code.purpose)}${code.note ? " " + escapeHtml(code.note) : ""}</span></li>`;
}

function sheetHtml(codes) {
  const today = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const toKeep = codes.filter((code) => code.arrangement === "keychain");
  return t`<h1>Codes du serveur ${escapeHtml((state.me && state.me.server) || location.hostname.split(".")[0])}</h1>
    <p>Fiche du ${escapeHtml(today)}. Remplis-la à la main, puis range-la dans une enveloppe, chez toi, loin du serveur.
      Elle sert le jour où tu n'as plus accès à ton trousseau.</p>
    <p><strong>Adresse de Jabba</strong> (avec Tailscale allumé) : ${escapeHtml(location.origin)}</p>
    <ol>${toKeep
      .map(
        (code) =>
          `<li><strong>${escapeHtml(code.name)}</strong><br><span>${escapeHtml(code.purpose)}</span><div class="blank-line"></div></li>`,
      )
      .join("")}
      <li><strong>${escapeHtml(t("Compte Tailscale"))}</strong><br><span>${escapeHtml(t("L'adresse mail et la façon de te connecter (Apple, Google…) : sans lui, plus d'accès à distance."))}</span><div class="blank-line"></div></li>
    </ol>
    <p>${escapeHtml(t("Jabba n'écrit jamais un code sur cette fiche : c'est toi qui les recopies."))}</p>`;
}

function printSheet(codes) {
  let sheet = document.getElementById("codes-sheet");
  if (!sheet) {
    sheet = document.createElement("section");
    sheet.id = "codes-sheet";
    document.body.appendChild(sheet);
  }
  sheet.innerHTML = sheetHtml(codes);
  document.body.classList.add("codes-print");
  window.addEventListener("afterprint", () => document.body.classList.remove("codes-print"), { once: true });
  window.print();
}

export async function myCodesCard() {
  const card = $("#mes-codes");
  if (!card) return;
  const { codes } = await api("/api/codes");
  card.innerHTML = t`<div class="card-header"><h2>Mes codes</h2><button class="btn btn-small" type="button" data-print>Fiche à imprimer</button></div><p class="note">Tous les codes autour de ton serveur, et où ils sont rangés. Jabba ne les affiche jamais ici. Un code qui n'est pas dans cette liste ne vient pas de Jabba : dans le doute, garde-le.</p>
    ${GROUPS.map(([place, title]) => {
      const items = codes.filter((code) => code.arrangement === place);
      return items.length
        ? `<h3 class="codes-title">${escapeHtml(title)}</h3><ul class="codes-list">${items.map(codeHtml).join("")}</ul>`
        : "";
    }).join("")}`;
  card.querySelector("[data-print]").onclick = () => printSheet(codes);
}
