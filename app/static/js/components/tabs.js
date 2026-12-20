// Des onglets dans un écran : une rangée de boutons, un seul panneau visible à la fois (data-tab="clé").
// L'écran garde l'onglet choisi d'un affichage à l'autre (après une action, on revient au même).
//
// Sommaire :
//   partagé : tabsHtml(tabs, current), bindTabs(root, current, onChange)

/** `tabs` : [[clé, nom, compteur facultatif], …] ; le nom est déjà traduit. */
export function tabsHtml(tabs, current) {
  return `<nav class="subtabs" role="tablist">${tabs
    .map(
      ([key, name, count]) =>
        `<button type="button" role="tab" data-tab-btn="${key}" aria-selected="${key === current}">${name}${count ? ` <span class="counter">${count}</span>` : ""}</button>`,
    )
    .join("")}</nav>`;
}

/** Montre l'onglet `current` (ou le premier s'il n'existe plus) ; `onChange(clé)` à chaque clic. */
export function bindTabs(root, current, onChange = () => {}) {
  const show = (key) => {
    root.querySelectorAll("[data-tab]").forEach((element) => {
      element.hidden = element.dataset.tab !== key;
    });
    root
      .querySelectorAll("[data-tab-btn]")
      .forEach((element) => element.setAttribute("aria-selected", String(element.dataset.tabBtn === key)));
  };
  root.querySelectorAll("[data-tab-btn]").forEach((element) =>
    element.addEventListener("click", () => {
      show(element.dataset.tabBtn);
      onChange(element.dataset.tabBtn);
    }),
  );
  const first = root.querySelector("[data-tab-btn]");
  show(root.querySelector(`[data-tab-btn="${current}"]`) ? current : first?.dataset.tabBtn);
}
