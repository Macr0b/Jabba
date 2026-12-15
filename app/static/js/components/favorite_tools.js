// Les outils favoris (étoile dans l'Établi), dans l'ordre choisi : pour l'écran Favoris et pour les tuiles
// « Mes outils » de l'accueil (components/home_tools.js).
//
// Sommaire :
//   partagé : favoriteTools
import { api } from "../core/api.js";
import { loadArrangement } from "./card_order.js";

/** {chosen, arrangement} : les outils favoris trouvés (les conteneurs et ceux de l'appli ajoutés). */
export async function favoriteTools() {
  const [containers, favorites, arrangement, catalog] = await Promise.all([
    api("/api/tools"),
    api("/api/tools-favorites"),
    loadArrangement("favorites"),
    api("/api/workbench/catalog").catch(() => ({ tools: [] })),
  ]);
  // Les outils de l'appli ajoutés (Mémoire d'atelier, Vidéothèque) s'ouvrent dans Jabba, toujours en marche.
  const builtIn = catalog.tools
    .filter((tool) => tool.built_in && tool.installed)
    .map((tool) => ({ ...tool, state: "active" }));
  const tools = [...containers, ...builtIn];
  tools.forEach((item) => {
    if (!item.link && item.port_https) item.link = `https://${location.hostname}:${item.port_https}`;
  });
  const chosen = favorites.tools.map((id) => tools.find((item) => item.id === id)).filter(Boolean);
  const rank = new Map(arrangement.order.map((id, index) => [id, index]));
  chosen.sort((a, b) => (rank.get(a.id) ?? 1e3) - (rank.get(b.id) ?? 1e3));
  return { chosen, arrangement };
}
