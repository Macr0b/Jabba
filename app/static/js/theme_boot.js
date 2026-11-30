// Thème (light, dark : clair, sombre) et style (Cube, Salle des machines, Atelier clair) choisis sur cet appareil
// (Réglages → Moi → Apparence), posés avant l'affichage pour éviter un flash.
// Script classique (pas un module) chargé dans <head> : la politique de sécurité interdit le script en ligne.
// « auto » (ou rien) : le thème suit l'appareil.
//
// Sommaire : une seule fonction, lancée tout de suite, sans nom.
(function () {
  var theme = "auto";
  var style = "cube";
  try {
    theme = localStorage.getItem("jabba-theme") || "auto";
    theme = { clair: "light", sombre: "dark" }[theme] || theme; // choix d'avant la 0.18
    style = localStorage.getItem("jabba-style") || "cube";
  } catch (_) {
    /* navigation privée : on suit l'appareil, style Cube */
  }
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  if (style === "machines" || style === "atelier") document.documentElement.dataset.style = style;
})();
