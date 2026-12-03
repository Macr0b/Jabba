// Numériser : trouver les 4 coins de la feuille sur une photo, comme le font les applis de scanner.
// La feuille est la grande zone claire : seuil d'Otsu (clair / sombre), puis la plus grande zone claire
// d'un seul tenant, et ses 4 points extrêmes (haut-gauche, haut-droite, bas-droite, bas-gauche).
// Sur une feuille posée sur un fond plus sombre, c'est juste ; sinon, un cadre un peu en retrait, à
// ajuster au doigt. Tout se fait sur une copie réduite (160 px), en un clin d'œil.
//
// Sommaire :
//   partagé : detectCorners(source) → [[x, y] ×4] en fractions de la largeur et de la hauteur ; INSET ;
//             findSheet(source) → les mêmes coins, ou null sans feuille nette
//   interne : SIZE, grayPixels, otsu, largestBright

const SIZE = 160;
export const INSET = [
  [0.05, 0.05],
  [0.95, 0.05],
  [0.95, 0.95],
  [0.05, 0.95],
];

function grayPixels(source) {
  const scale = SIZE / Math.max(source.width, source.height);
  const width = Math.max(1, Math.round(source.width * scale));
  const height = Math.max(1, Math.round(source.height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(source, 0, 0, width, height);
  const { data } = context.getImageData(0, 0, width, height);
  const gray = new Uint8Array(width * height);
  for (let i = 0; i < gray.length; i += 1) gray[i] = (data[i * 4] * 3 + data[i * 4 + 1] * 6 + data[i * 4 + 2]) / 10;
  return { gray, width, height };
}

/** Le seuil qui sépare le mieux clair et sombre (méthode d'Otsu). */
function otsu(gray) {
  const histogram = new Array(256).fill(0);
  gray.forEach((value) => (histogram[value] += 1));
  const total = gray.length;
  const sum = histogram.reduce((acc, count, value) => acc + count * value, 0);
  let below = 0;
  let sumBelow = 0;
  let best = 0;
  let threshold = 128;
  for (let value = 0; value < 256; value += 1) {
    below += histogram[value];
    if (!below || below === total) continue;
    sumBelow += value * histogram[value];
    const meanBelow = sumBelow / below;
    const meanAbove = (sum - sumBelow) / (total - below);
    const between = below * (total - below) * (meanBelow - meanAbove) ** 2;
    if (between > best) [best, threshold] = [between, value];
  }
  return threshold;
}

/** La plus grande zone claire d'un seul tenant : la liste de ses points. */
function largestBright(gray, width, height, threshold) {
  const seen = new Uint8Array(gray.length);
  let best = [];
  for (let start = 0; start < gray.length; start += 1) {
    if (seen[start] || gray[start] <= threshold) continue;
    const zone = [];
    const stack = [start];
    seen[start] = 1;
    while (stack.length) {
      const index = stack.pop();
      zone.push(index);
      const x = index % width;
      const neighbours = [index - width, index + width, x > 0 ? index - 1 : -1, x < width - 1 ? index + 1 : -1];
      for (const next of neighbours) {
        if (next >= 0 && next < gray.length && !seen[next] && gray[next] > threshold) {
          seen[next] = 1;
          stack.push(next);
        }
      }
    }
    if (zone.length > best.length) best = zone;
  }
  return best;
}

/** Les coins, ou le cadre en retrait (INSET) s'il n'y a pas de feuille nette, pour l'ajuster au doigt. */
export function detectCorners(source) {
  return findSheet(source) || INSET.map((point) => [...point]);
}

/** Les 4 coins de la feuille, ou null s'il n'y a pas de feuille nette (la capture automatique attend). */
export function findSheet(source) {
  const { gray, width, height } = grayPixels(source);
  const zone = largestBright(gray, width, height, otsu(gray));
  if (zone.length < gray.length * 0.15) return null; // pas de feuille nette
  let [topLeft, topRight, bottomRight, bottomLeft] = [zone[0], zone[0], zone[0], zone[0]];
  const score = (index, sx, sy) => sx * (index % width) + sy * Math.floor(index / width);
  for (const index of zone) {
    if (score(index, -1, -1) > score(topLeft, -1, -1)) topLeft = index;
    if (score(index, 1, -1) > score(topRight, 1, -1)) topRight = index;
    if (score(index, 1, 1) > score(bottomRight, 1, 1)) bottomRight = index;
    if (score(index, -1, 1) > score(bottomLeft, -1, 1)) bottomLeft = index;
  }
  return [topLeft, topRight, bottomRight, bottomLeft].map((index) => [
    (index % width) / (width - 1 || 1),
    Math.floor(index / width) / (height - 1 || 1),
  ]);
}
