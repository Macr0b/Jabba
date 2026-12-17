// Écran Vidéothèque : les films et les séries en affiches (fiches de Wikipédia et Wikidata), comme une
// appli de streaming : continuer à regarder, mes favoris, à regarder plus tard, ajoutés récemment,
// une rangée par genre et « Genres ▾ » (comme les plateformes de streaming), films ou séries, tri (titre, année, ajout, durée), vus / pas vus, recherche (titre, réalisateur, acteur),
// et « Au hasard ». Fiches d'un film et d'une série : pages/video_detail.js.
// Outil de l'appli, à activer dans l'Établi ; la lecture passe par le lecteur de Jabba.
// Données sur le serveur (services/video_library.py).
//
// Sommaire :
//   partagé : pages.videotheque (accueil ; ?film=… ; ?serie=… ; ?qui=… : un nom ; ?genre=… : un genre)
//   interne : view, GENRE_ROWS, GENRE_ROW_MIN, mixedCard, foldersHtml, toolsHtml, homeHtml, genreRowsHtml,
//             chooseGenre, applyView, randomPick, chooseFolders, bindHome
import { chooseFromMenu, confirmAction, toast } from "../components/dialogs.js";
import { pickFolder } from "../components/folder_picker.js";
import { cardHtml, plain, rowHtml, showCardHtml } from "../components/video_cards.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { showMovie, showShow } from "./video_detail.js";

// Ce que l'accueil montre (gardé pendant la visite) : recherche, films ou séries, genre, tri, vus / pas vus.
const view = { words: "", kind: "", genre: "", sort: "title", seen: "all" };
// Comme les plateformes de streaming : une rangée par genre sur l'accueil (les plus fournis d'abord), pas un mur de pastilles.
const GENRE_ROWS = 8;
const GENRE_ROW_MIN = 4;
const mixedCard = (video) => ("episodes" in video ? showCardHtml(video) : cardHtml(video));

function foldersHtml(folders) {
  const kinds = { movies: t("Films"), shows: t("Séries") };
  const rows = folders
    .map((folder) => `<li><code>${escapeHtml(folder.path)}</code> · ${escapeHtml(kinds[folder.kind])}</li>`)
    .join("");
  return t`<section class="card pad" id="video-folders"${folders.length ? " hidden" : ""}><h2>Dossiers de la vidéothèque</h2>
      <p class="note">Choisis le dossier de tes films, puis celui de tes séries (un dossier par série, avec « S01E02 » dans le nom des épisodes). Les vidéos restent où elles sont.</p>
      ${rows ? `<ul>${rows}</ul>` : ""}
      <div class="actions"><button class="btn" type="button" data-add-folder="movies">Ajouter un dossier de films</button>
        <button class="btn" type="button" data-add-folder="shows">Ajouter un dossier de séries</button>
        ${rows ? t`<button class="btn" type="button" id="clear-folders">Tout retirer</button>` : ""}</div></section>`;
}

/** Recherche ; une seule ligne « Tout · Films · Séries · Genres ▾ » (comme les plateformes de streaming) ; tri, vus / pas vus, au hasard. */
function toolsHtml(data) {
  const kind = (value, label) =>
    `<button class="video-kind" type="button" data-kind="${value}" aria-pressed="${view.kind === value}">${escapeHtml(label)}</button>`;
  const option = (value, label, current) =>
    `<option value="${value}"${value === current ? " selected" : ""}>${escapeHtml(label)}</option>`;
  const genre = data.genres.length
    ? `<button class="video-kind video-genre-button" type="button" id="video-genres" aria-haspopup="dialog">${t("Genres ▾")}</button>`
    : "";
  return `<input type="search" id="video-search" class="video-search" value="${escapeHtml(view.words)}" placeholder="${escapeHtml(t("Un titre, un réalisateur, un acteur…"))}" aria-label="${escapeHtml(t("Chercher un film ou une série"))}">
    <div class="video-kinds">${kind("", t("Tout"))}${data.movies.length && data.shows.length ? kind("movies", t("Films")) + kind("shows", t("Séries")) : ""}${genre}
      <button class="video-kind" type="button" id="video-random">${t("🎲 Au hasard")}</button></div>
    <div class="video-tools">
      <label>${t("Trier")} <select id="video-sort">${option("title", t("Titre"), view.sort)}${option("year", t("Année"), view.sort)}${option("added", t("Ajout récent"), view.sort)}${option("length", t("Durée"), view.sort)}</select></label>
      <label>${t("Montrer")} <select id="video-seen">${option("all", t("Tout"), view.seen)}${option("unseen", t("Pas vus"), view.seen)}${option("seen", t("Vus"), view.seen)}</select></label>
    </div>`;
}

function homeHtml(data) {
  const empty = !data.movies.length && !data.shows.length;
  return t`<div class="header"><div><h1>Vidéothèque</h1><p class="subtitle">Tes films et séries, là où tu t'étais arrêté.</p></div>
      ${data.folders.length ? t`<div class="actions"><button class="btn" type="button" id="show-folders">Dossiers</button><button class="btn" type="button" id="rescan">Synchroniser</button></div>` : ""}</div>
    ${foldersHtml(data.folders)}
    ${
      empty
        ? data.folders.length
          ? t`<p class="note">Aucune vidéo trouvée pour l'instant : « Synchroniser » relit les dossiers. Les affiches arrivent peu à peu.</p>`
          : ""
        : `${toolsHtml(data)}
      <div class="video-shelves">
        ${rowHtml(t("Continuer à regarder"), data.continue.map(cardHtml))}
        ${rowHtml(t("Mes favoris"), data.favorites.map(mixedCard))}
        ${rowHtml(t("À regarder plus tard"), data.later.map(mixedCard))}
        ${rowHtml(t("Films ajoutés récemment"), data.recent.map(cardHtml))}
        ${genreRowsHtml(data)}
      </div>
      ${rowHtml(t("Séries"), data.shows.map(showCardHtml), true, "all-shows")}
      ${rowHtml(t("Tous les films"), data.movies.map(cardHtml), true, "all-movies")}
      <p class="note" id="video-none" hidden>${t("Rien ne correspond.")}</p>`
    }`;
}

/** Une rangée par genre (films et séries mêlés), les genres les plus fournis d'abord ; le titre ouvre le genre. */
function genreRowsHtml(data) {
  const all = [...data.movies, ...data.shows];
  return data.genres
    .filter((genre) => data.genre_counts[genre] >= GENRE_ROW_MIN)
    .slice(0, GENRE_ROWS)
    .map((genre) => {
      const cards = all.filter((video) => (video.genres || []).includes(genre)).slice(0, 20);
      return `<section class="video-row"><h2><button type="button" class="video-row-title" data-genre="${escapeHtml(genre)}">${escapeHtml(genre)} <span aria-hidden="true">›</span></button></h2>
        <div class="video-strip">${cards.map(mixedCard).join("")}</div></section>`;
    })
    .join("");
}

/** La feuille des genres (comme la liste des catégories des plateformes de streaming) : tous, avec leur nombre de titres. */
async function chooseGenre(data) {
  const choices = [
    { text: t("Tous les genres"), genre: "" },
    ...data.genres.map((genre) => ({ text: `${genre} · ${data.genre_counts[genre]}`, genre })),
  ];
  const picked = await chooseFromMenu(t("Genres"), choices);
  if (picked) {
    view.genre = picked.genre;
    applyView();
  }
}

/** Applique recherche, genre, tri et vus / pas vus aux grilles ; les rangées du haut se cachent dès qu'on filtre. */
function applyView() {
  const words = plain(view.words).trim();
  const filtering = words || view.kind || view.genre || view.seen !== "all";
  const shelves = $(".video-shelves");
  if (shelves) shelves.hidden = Boolean(filtering);
  const order = {
    title: (a, b) => a.dataset.title.localeCompare(b.dataset.title),
    year: (a, b) => b.dataset.year - a.dataset.year,
    added: (a, b) => b.dataset.added - a.dataset.added,
    length: (a, b) => b.dataset.length - a.dataset.length,
  }[view.sort];
  let shown = 0;
  ["#all-shows", "#all-movies"].forEach((id) => {
    const grid = $(`${id} .video-grid`);
    if (!grid) return;
    const cards = [...grid.children].sort(order);
    const wrongKind = view.kind && view.kind !== (id === "#all-shows" ? "shows" : "movies");
    cards.forEach((card) => {
      const visible =
        !wrongKind &&
        (!words || card.dataset.name.includes(words)) &&
        (!view.genre || card.dataset.genres.split("|").includes(view.genre)) &&
        (view.seen === "all" || (view.seen === "seen") === (card.dataset.seen === "1"));
      card.hidden = !visible;
      shown += visible ? 1 : 0;
      grid.appendChild(card); // dans l'ordre choisi
    });
    $(id).hidden = !cards.some((card) => !card.hidden);
  });
  const none = $("#video-none");
  if (none) none.hidden = shown > 0;
  content
    .querySelectorAll("[data-kind]")
    .forEach((chip) => chip.setAttribute("aria-pressed", chip.dataset.kind === view.kind));
  // Le bouton dit le genre choisi (« Science-fiction ✕ ») ; un appui sur ✕ revient à tous les genres.
  const genre = $("#video-genres");
  if (genre) {
    genre.textContent = view.genre ? `${view.genre} ✕` : t("Genres ▾");
    genre.setAttribute("aria-pressed", Boolean(view.genre));
  }
}

/** « Au hasard » : un film pas encore vu parmi ceux qui sont affichés (sinon parmi tous). */
function randomPick() {
  const visible = [...content.querySelectorAll("#all-movies .video-card:not([hidden])")];
  const unseen = visible.filter((card) => card.dataset.seen !== "1");
  const pool = unseen.length ? unseen : visible;
  if (!pool.length) return toast(t("Aucun film à tirer au sort."), true);
  location.hash = pool[Math.floor(Math.random() * pool.length)].getAttribute("href");
}

async function chooseFolders(folders, kind) {
  const path = await pickFolder({
    title: kind === "movies" ? t("Le dossier de tes films") : t("Le dossier de tes séries"),
    confirmLabel: t("Choisir ce dossier"),
  });
  if (!path) return;
  await api("/api/videos/folders", { method: "PUT", json: { folders: [...folders, { path, kind }] } });
  toast(t("Dossier ajouté : la vidéothèque se remplit, les affiches arrivent peu à peu"));
}

function bindHome(data) {
  const refresh = () => pages.videotheque(new URLSearchParams()).catch(showError);
  const showFolders = $("#show-folders");
  if (showFolders) showFolders.onclick = () => ($("#video-folders").hidden = !$("#video-folders").hidden);
  // Chaque heure, Jabba ne relit que les disques qui ont changé (les autres dorment) : ici, tout est relu.
  const rescan = $("#rescan");
  if (rescan)
    rescan.onclick = async (event) => {
      event.currentTarget.disabled = true;
      event.currentTarget.textContent = t("Synchronisation…");
      try {
        const result = await api("/api/videos/scan", { method: "POST" });
        toast(t`Synchronisé : ${result.videos} vidéos`);
        refresh();
      } catch (error) {
        toast(error.message, true);
        refresh();
      }
    };
  content.querySelectorAll("[data-add-folder]").forEach((button) => {
    button.onclick = () =>
      chooseFolders(data.folders, button.dataset.addFolder)
        .then(refresh)
        .catch((error) => toast(error.message, true));
  });
  const clear = $("#clear-folders");
  if (clear)
    clear.onclick = async () => {
      const ok = await confirmAction({
        title: t("Retirer tous les dossiers ?"),
        text: t("Les vidéos ne bougent pas ; la vidéothèque ne les montre plus."),
        confirmLabel: t("Retirer"),
      });
      if (ok) api("/api/videos/folders", { method: "PUT", json: { folders: [] } }).then(refresh, showError);
    };
  const search = $("#video-search");
  if (!search) return;
  search.oninput = () => {
    view.words = search.value;
    applyView();
  };
  content.querySelectorAll("[data-genre]").forEach((title) => {
    title.onclick = () => {
      view.genre = title.dataset.genre;
      applyView();
      window.scrollTo({ top: 0, behavior: "smooth" });
    };
  });
  content.querySelectorAll("[data-kind]").forEach((chip) => {
    chip.onclick = () => {
      view.kind = chip.dataset.kind;
      applyView();
    };
  });
  const genres = $("#video-genres");
  if (genres)
    genres.onclick = () => {
      if (!view.genre) return chooseGenre(data);
      view.genre = "";
      applyView();
    };
  $("#video-sort").onchange = (event) => {
    view.sort = event.target.value;
    applyView();
  };
  $("#video-seen").onchange = (event) => {
    view.seen = event.target.value;
    applyView();
  };
  $("#video-random").onclick = randomPick;
  applyView();
}

pages.videotheque = async (params) => {
  if (params.get("film")) return showMovie(params.get("film"));
  if (params.get("serie")) return showShow(params.get("serie"));
  // ?qui= : un nom cliqué sur une fiche ; ?genre= : une pastille de genre cliquée sur une fiche.
  if (params.has("qui")) Object.assign(view, { words: params.get("qui"), genre: "" });
  if (params.has("genre")) Object.assign(view, { words: "", genre: params.get("genre") });
  content.innerHTML = t`<div class="header"><div><h1>Vidéothèque</h1></div></div>${loadingHtml()}`;
  const data = await api("/api/videos");
  content.innerHTML = homeHtml(data);
  bindHome(data);
};
