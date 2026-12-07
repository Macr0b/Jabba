// Numériser : l'aperçu d'une page telle qu'elle sera dans le PDF (redressée, tournée, filtrée), calculé
// par le serveur avec le même traitement que le document final (scan_seul.py) — pas une imitation dans le
// navigateur. Comme dans les applis de scanner : on voit le résultat avant de terminer (gomme comprise).
//
// Sommaire :
//   partagé : FILTERS, isCurrent(page), loadPreview(page)
//   interne : WAITING, running, inTurn, next, signature
import { t } from "../core/i18n.js";

// Comme les applis de scanner : « Couleur nette » d'abord (ombre retirée, papier blanc, couleurs gardées).
export const FILTERS = () => ({
  auto: t("Couleur nette"),
  document: t("Noir et blanc"),
  gray: t("Gris"),
  color: t("Original"),
});

// Deux aperçus à la fois au plus : 20 pages prises d'un coup ne lancent pas 20 calculs sur le serveur.
const WAITING = [];
let running = 0;
function inTurn(job) {
  return new Promise((resolve, reject) => {
    WAITING.push(() =>
      job()
        .then(resolve, reject)
        .finally(() => {
          running -= 1;
          next();
        }),
    );
    next();
  });
}
function next() {
  while (running < 2 && WAITING.length) {
    running += 1;
    WAITING.shift()();
  }
}

const signature = (page) => JSON.stringify([page.corners, page.rotate, page.filter, page.erase || []]);

/** L'aperçu montré est-il celui des coins, de la rotation et du filtre actuels ? */
export const isCurrent = (page) => Boolean(page.preview) && page.previewOf === signature(page) && !page.loading;

/** Demande l'aperçu si les coins, la rotation ou le filtre ont changé ; garde l'adresse dans page.preview.
 * Renvoie null si le même aperçu est déjà en route (celui-là redessinera la page). */
export async function loadPreview(page) {
  const wanted = signature(page);
  if (page.previewOf === wanted && page.loading) return null; // déjà demandé : il arrive
  if (page.previewOf === wanted && page.preview) return page.preview;
  page.previewOf = wanted;
  page.loading = true;
  const { image, corners, rotate, filter } = page;
  const erase = page.erase || [];
  const response = await inTurn(() =>
    fetch("/api/papers/scan/preview", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-Jabba": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ page: { image, corners, rotate, filter, erase } }),
    }),
  ).catch(() => ({ ok: false }));
  if (!response.ok) {
    page.loading = false;
    throw new Error(t("Aperçu impossible."));
  }
  const blob = await response.blob();
  if (page.previewOf !== wanted) return page.preview; // déjà changé entre-temps : un autre aperçu arrive
  page.loading = false;
  if (page.preview) URL.revokeObjectURL(page.preview);
  page.preview = URL.createObjectURL(blob);
  return page.preview;
}
