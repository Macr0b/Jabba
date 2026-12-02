// Écran Vidéothèque : les films et les séries en affiches (fiches de Wikipédia), « Continuer à
// regarder », la reprise là où on s'était arrêté, vu / pas vu. Outil de l'appli, à activer dans
// l'Établi ; la lecture passe par le lecteur de Jabba (tous les formats).
// Données sur le serveur (services/video_library.py).
//
// Sommaire :
//   partagé : pages.videotheque (accueil ; ?film=… ; ?serie=… ; ?qui=… : chercher un réalisateur, un acteur)
//   interne : clock, plain, searchText, peopleHtml, posterHtml, cardHtml, showCardHtml, rowHtml, foldersHtml, homeHtml, bindHome,
//             play, playButtonsHtml, showMovie, episodeHtml, showShow, bindPlay, chooseFolders
import { confirmAction, toast } from "../components/dialogs.js";
import { pickFolder } from "../components/folder_picker.js";
import { openViewer, viewerElement } from "../components/viewer.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";

const clock = (seconds) => {
  const minutes = Math.floor(seconds / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}` : `${minutes} min`;
};

/** Ce que la recherche lit : le titre, la réalisation et les acteurs (sans accents ni majuscules). */
const plain = (text) =>
  String(text || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
const searchText = (video) => plain([video.name, ...(video.directors || []), ...(video.cast || [])].join(" | "));

/** Réalisation et acteurs : chaque nom mène à ses autres films de la vidéothèque. */
function peopleHtml(video) {
  const link = (name) => `<a class="link" href="#/videotheque?qui=${encodeURIComponent(name)}">${escapeHtml(name)}</a>`;
  const lines = [];
  if (video.directors?.length)
    lines.push(
      `<p><span class="note">${video.show ? t("Création") : t("Réalisation")}</span> ${video.directors.map(link).join(", ")}</p>`,
    );
  if (video.cast?.length)
    lines.push(`<p><span class="note">${t("Avec")}</span> ${video.cast.map(link).join(", ")}</p>`);
  return lines.join("");
}

function posterHtml(key, name, big = false) {
  return key
    ? `<img class="video-poster${big ? " big" : ""}" src="/api/videos/poster?key=${encodeURIComponent(key)}" alt="" loading="lazy">`
    : `<span class="video-poster empty${big ? " big" : ""}" aria-hidden="true">${escapeHtml((name || "?").slice(0, 1).toUpperCase())}</span>`;
}

/** Un film ou un épisode : affiche, titre, année, et la barre « déjà vu » s'il est commencé. */
function cardHtml(video) {
  const href = video.show
    ? `#/videotheque?serie=${encodeURIComponent(video.show)}`
    : `#/videotheque?film=${encodeURIComponent(video.id)}`;
  const subtitle = video.show
    ? `S${String(video.season).padStart(2, "0")}E${String(video.episode).padStart(2, "0")}${video.episode_title ? " · " + video.episode_title : ""}`
    : video.year || "";
  const done = video.duration ? Math.min(100, Math.round((100 * video.position) / video.duration)) : 0;
  return `<a class="video-card" href="${href}" data-name="${escapeHtml(searchText(video))}">
      ${posterHtml(video.poster, video.name)}
      ${done ? `<span class="video-progress" style="--done:${done}%"></span>` : ""}
      ${video.watched ? `<span class="video-seen" title="${escapeHtml(t("Vu"))}">✓</span>` : ""}
      <strong>${escapeHtml(video.name)}</strong><span class="note">${escapeHtml(String(subtitle))}</span></a>`;
}

function showCardHtml(show) {
  const left = show.unwatched ? t`${show.unwatched} à voir` : t("Tout vu");
  return `<a class="video-card" href="#/videotheque?serie=${encodeURIComponent(show.name)}" data-name="${escapeHtml(searchText(show))}">
      ${posterHtml(show.poster, show.name)}
      <strong>${escapeHtml(show.name)}</strong><span class="note">${t`${show.episodes} épisodes`} · ${escapeHtml(left)}</span></a>`;
}

function rowHtml(title, cards, grid = false) {
  if (!cards.length) return "";
  return `<section class="video-row"><h2>${escapeHtml(title)}</h2><div class="${grid ? "video-grid" : "video-strip"}">${cards.join("")}</div></section>`;
}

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

function homeHtml(data) {
  const empty = !data.movies.length && !data.shows.length;
  return t`<div class="header"><div><h1>Vidéothèque</h1><p class="subtitle">Tes films et séries, là où tu t'étais arrêté.</p></div>
      <div class="actions"><button class="btn" type="button" id="show-folders">Dossiers</button>
        <button class="btn" type="button" id="rescan">Actualiser</button></div></div>
    ${foldersHtml(data.folders)}
    ${
      empty
        ? data.folders.length
          ? t`<p class="note">Aucune vidéo trouvée pour l'instant : « Actualiser » relit les dossiers. Les affiches arrivent peu à peu.</p>`
          : ""
        : `<input type="search" id="video-search" class="video-search" placeholder="${escapeHtml(t("Un titre, un réalisateur, un acteur…"))}" aria-label="${escapeHtml(t("Chercher un film ou une série"))}">
      ${rowHtml(t("Continuer à regarder"), data.continue.map(cardHtml))}
      ${rowHtml(t("Films ajoutés récemment"), data.recent.map(cardHtml))}
      ${rowHtml(t("Séries"), data.shows.map(showCardHtml), true)}
      ${rowHtml(t("Tous les films"), data.movies.map(cardHtml), true)}`
    }`;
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

function bindHome(data, person = "") {
  const refresh = () => pages.videotheque(new URLSearchParams()).catch(showError);
  $("#show-folders").onclick = () => ($("#video-folders").hidden = !$("#video-folders").hidden);
  $("#rescan").onclick = async () => {
    try {
      const result = await api("/api/videos/scan", { method: "POST" });
      toast(t`${result.videos} vidéos`);
      refresh();
    } catch (error) {
      toast(error.message, true);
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
  if (search) {
    // Pendant une recherche, seules les grilles restent (les rangées « continuer », « récents » doublonnent).
    search.oninput = () => {
      const words = plain(search.value).trim();
      content
        .querySelectorAll(".video-card")
        .forEach((card) => (card.hidden = words && !card.dataset.name.includes(words)));
      content.querySelectorAll(".video-row").forEach((row) => {
        row.hidden = (words && !row.querySelector(".video-grid")) || !row.querySelector(".video-card:not([hidden])");
      });
    };
    if (person) {
      search.value = person;
      search.oninput();
    }
  }
}

/** Lance la lecture dans la visionneuse ; la position part au serveur, l'écran se met à jour à la fermeture. */
function play(video, from, refresh) {
  const name = video.path.split("/").pop();
  openViewer(
    [
      {
        name,
        path: video.path,
        resumeAt: from,
        onProgress: (position, duration) =>
          api(`/api/videos/${encodeURIComponent(video.id)}/progress`, {
            method: "POST",
            json: { position, duration },
          }).catch(() => {}),
      },
    ],
    0,
  );
  viewerElement.addEventListener("close", () => setTimeout(refresh, 300), { once: true });
}

function playButtonsHtml(video) {
  return video.position > 30
    ? t`<button class="btn btn-primary" type="button" data-play="${escapeHtml(video.id)}" data-from="${video.position}">▶ Reprendre à ${clock(video.position)}</button>
       <button class="btn" type="button" data-play="${escapeHtml(video.id)}" data-from="0">Depuis le début</button>`
    : t`<button class="btn btn-primary" type="button" data-play="${escapeHtml(video.id)}" data-from="0">▶ Lire</button>`;
}

/** Les boutons « Lire » et « Vu / pas vu » d'une page (film ou série). */
function bindPlay(videos, refresh) {
  const find = (id) => videos.find((video) => video.id === id);
  content.querySelectorAll("[data-play]").forEach((button) => {
    button.onclick = () => play(find(button.dataset.play), Number(button.dataset.from), refresh);
  });
  content.querySelectorAll("[data-watched]").forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`/api/videos/${encodeURIComponent(button.dataset.watched)}/watched`, {
          method: "POST",
          json: { watched: button.dataset.value === "true" },
        });
        refresh();
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
}

async function showMovie(id) {
  const movie = await api("/api/videos/movie/" + encodeURIComponent(id));
  content.innerHTML = t`<p><a class="link" href="#/videotheque">← Vidéothèque</a></p>
    <div class="video-detail">${posterHtml(movie.poster, movie.name, true)}
      <div><h1>${escapeHtml(movie.name)}</h1><p class="subtitle">${escapeHtml(String(movie.year || ""))}${movie.watched ? t` · <span class="badge">Vu</span>` : ""}</p>
        <div class="actions">${playButtonsHtml(movie)}
          <button class="btn" type="button" data-watched="${escapeHtml(movie.id)}" data-value="${!movie.watched}">${movie.watched ? t("Marquer comme pas vu") : t("Marquer comme vu")}</button></div>
        ${movie.summary ? `<p>${escapeHtml(movie.summary)}</p>` : ""}
        ${peopleHtml(movie)}
        ${movie.wiki ? `<p><a class="link" href="${escapeHtml(movie.wiki)}" target="_blank" rel="noopener noreferrer">${t("Sur Wikipédia ↗")}</a></p>` : ""}
        <p class="note"><code>${escapeHtml(movie.path)}</code></p></div></div>`;
  bindPlay([movie], () => showMovie(id).catch(showError));
}

function episodeHtml(episode) {
  const label = `${episode.episode}. ${episode.episode_title || t("Épisode")}`;
  const done = episode.duration && !episode.watched ? Math.round((100 * episode.position) / episode.duration) : 0;
  return `<li class="setting-row video-episode${episode.watched ? " seen" : ""}">
      <span><strong>${escapeHtml(label)}</strong>${done ? ` <span class="note">${t`${done} % vu`}</span>` : ""}</span>
      <span class="actions"><button class="btn btn-small" type="button" data-play="${escapeHtml(episode.id)}" data-from="${episode.position}" aria-label="${escapeHtml(t`Lire ${label}`)}">▶</button>
        <button class="btn btn-small" type="button" data-watched="${escapeHtml(episode.id)}" data-value="${!episode.watched}" aria-label="${escapeHtml(episode.watched ? t`Pas vu : ${label}` : t`Vu : ${label}`)}">${episode.watched ? "✓" : "○"}</button></span></li>`;
}

async function showShow(name) {
  const show = await api("/api/videos/show?name=" + encodeURIComponent(name));
  const next = show.next;
  const nextLabel = next
    ? `S${String(next.season).padStart(2, "0")}E${String(next.episode).padStart(2, "0")}${next.episode_title ? " · " + next.episode_title : ""}`
    : "";
  const seasons = show.seasons
    .map(
      (season) =>
        `<section class="card pad"><h2>${t`Saison ${season.number}`}</h2><ul class="workshop-list">${season.episodes.map(episodeHtml).join("")}</ul></section>`,
    )
    .join("");
  content.innerHTML = t`<p><a class="link" href="#/videotheque">← Vidéothèque</a></p>
    <div class="video-detail">${posterHtml(show.poster, show.name, true)}
      <div><h1>${escapeHtml(show.name)}</h1>
        ${next ? `<div class="actions"><button class="btn btn-primary" type="button" data-play="${escapeHtml(next.id)}" data-from="${next.position}">▶ ${escapeHtml(nextLabel)}</button></div>` : t`<p class="note">Tout est vu.</p>`}
        ${show.summary ? `<p>${escapeHtml(show.summary)}</p>` : ""}
        ${peopleHtml({ ...show, show: show.name })}
        ${show.wiki ? `<p><a class="link" href="${escapeHtml(show.wiki)}" target="_blank" rel="noopener noreferrer">${t("Sur Wikipédia ↗")}</a></p>` : ""}</div></div>
    ${seasons}`;
  bindPlay(
    show.seasons.flatMap((season) => season.episodes),
    () => showShow(name).catch(showError),
  );
}

pages.videotheque = async (params) => {
  if (params.get("film")) return showMovie(params.get("film"));
  if (params.get("serie")) return showShow(params.get("serie"));
  content.innerHTML = t`<div class="header"><div><h1>Vidéothèque</h1></div></div>${loadingHtml()}`;
  const data = await api("/api/videos");
  content.innerHTML = homeHtml(data);
  bindHome(data, params.get("qui") || ""); // ?qui= : un nom cliqué sur une fiche (réalisateur, acteur)
};
