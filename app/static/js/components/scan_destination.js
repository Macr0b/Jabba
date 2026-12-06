// Numériser : où va le PDF. « Dans Papiers » (sur le serveur : lu, rangé, cherchable) ou « Sur cet appareil »
// (le téléphone ou l'ordinateur, comme une appli de scanner qui enregistre dans Fichiers) : le serveur assemble
// le PDF et n'en garde rien. Sur téléphone, la feuille de partage du système (« Enregistrer dans Fichiers »,
// envoyer à l'ordinateur…) ; sur ordinateur, la fenêtre « Enregistrer sous » quand le navigateur l'a, sinon un
// téléchargement. Le dernier choix est retenu sur l'appareil.
//
// Sommaire :
//   partagé : readDestination(), rememberDestination(value), destinationHtml(current), fetchPdf(json), readyHtml(file), saveOnDevice(file)
//   interne : KEY, onPhone, download
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const KEY = "jabba-scan-destination";

export function readDestination() {
  try {
    return localStorage.getItem(KEY) === "device" ? "device" : "papers";
  } catch {
    return "papers"; // stockage refusé (navigation privée…) : Papiers par défaut
  }
}

export function rememberDestination(value) {
  try {
    localStorage.setItem(KEY, value);
  } catch {
    // rien : le choix vaut pour cette fois
  }
}

export function destinationHtml(current) {
  const chip = (value, label) =>
    `<button class="stock-chip" type="button" data-destination="${value}" aria-pressed="${current === value}">${escapeHtml(label)}</button>`;
  return `<div class="stock-chips scan-destination" role="group" aria-label="${escapeHtml(t("Où enregistrer"))}">
    ${chip("papers", t("🗄️ Dans Papiers"))}${chip("device", t("📱 Sur cet appareil"))}</div>`;
}

/** Le PDF assemblé par le serveur, comme un fichier prêt à enregistrer. */
export async function fetchPdf(json) {
  const response = await fetch("/api/papers/scan/pdf", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-Jabba": "1", "Content-Type": "application/json" },
    body: JSON.stringify(json),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || t("Assemblage impossible."));
  }
  const name = decodeURIComponent((response.headers.get("Content-Disposition") || "").split("''")[1] || "scan.pdf");
  return new File([await response.blob()], name, { type: "application/pdf" });
}

export function readyHtml(file) {
  const size = `${Math.max(1, Math.round(file.size / 1024))} ko`;
  return t`<a hidden data-parent href="#/papiers">Papiers</a>
    <div class="header"><div><h1>PDF prêt</h1><p class="subtitle">${escapeHtml(file.name)} · ${size}</p></div></div>
    <div class="card pad"><p class="note">Rien n'est gardé sur le serveur. Sur téléphone, choisis « Enregistrer dans Fichiers » (ou envoie-le à ton ordinateur) ; sur ordinateur, choisis le dossier.</p>
      <div class="actions"><button class="btn btn-primary" type="button" id="scan-save-device">Enregistrer…</button>
        <button class="btn" type="button" id="scan-also-papers">Mettre aussi dans Papiers</button>
        <button class="btn" type="button" id="scan-again">Nouveau scan</button></div></div>`;
}

const onPhone = () => matchMedia("(pointer: coarse)").matches;

function download(file) {
  const url = URL.createObjectURL(file);
  Object.assign(document.createElement("a"), { href: url, download: file.name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Appelé au toucher du bouton (le partage et « Enregistrer sous » demandent un geste tout frais).
 * Renvoie vrai si c'est enregistré ou envoyé, faux si on a annulé. */
export async function saveOnDevice(file) {
  try {
    if (onPhone() && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file], title: file.name });
      return true;
    }
    if (window.showSaveFilePicker) {
      const handle = await window.showSaveFilePicker({
        suggestedName: file.name,
        types: [{ description: "PDF", accept: { "application/pdf": [".pdf"] } }],
      });
      const output = await handle.createWritable();
      await output.write(file);
      await output.close();
      return true;
    }
  } catch (error) {
    if (error.name === "AbortError") return false; // annulé par toi
  }
  download(file);
  return true;
}
