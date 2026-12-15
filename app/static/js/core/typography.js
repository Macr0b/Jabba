// La typographie française à l'écran : une espace fine insécable avant ; : ! ? » et après «, pour que la
// ponctuation ne parte jamais seule à la ligne (« partagée\n; ce »). Seulement le texte affiché : jamais les
// champs, le code, ni les noms de fichiers saisis (les champs ne sont pas des nœuds de texte).
//
// Sommaire :
//   partagé : startTypography(root)
//   interne : NARROW, SKIP, fixText, fixTree
const NARROW = " "; // espace fine insécable
const SKIP = new Set(["SCRIPT", "STYLE", "CODE", "PRE", "TEXTAREA", "KBD"]);

function fixText(node) {
  const before = node.nodeValue;
  if (!/[;:!?»«]/.test(before)) return;
  const after = before.replace(/[  ]([;:!?»])/g, NARROW + "$1").replace(/«[  ]/g, "«" + NARROW);
  if (after !== before) node.nodeValue = after; // ne change que si besoin : pas de boucle avec l'observateur
}

function fixTree(root) {
  if (root.nodeType === Node.TEXT_NODE) {
    if (!SKIP.has(root.parentElement?.tagName)) fixText(root);
    return;
  }
  if (root.nodeType !== Node.ELEMENT_NODE || SKIP.has(root.tagName) || root.isContentEditable) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => (node.parentElement?.closest("code, pre, textarea, kbd, [contenteditable]") ? 2 : 1),
  });
  for (let node = walker.nextNode(); node; node = walker.nextNode()) fixText(node);
}

/** Corrige ce qui est déjà là, puis tout ce qui s'affiche ensuite (écrans, dialogues, messages). */
export function startTypography(root = document.body) {
  fixTree(root);
  new MutationObserver((changes) => {
    for (const change of changes) {
      if (change.type === "characterData") fixTree(change.target);
      else change.addedNodes.forEach(fixTree);
    }
  }).observe(root, { childList: true, subtree: true, characterData: true });
}
