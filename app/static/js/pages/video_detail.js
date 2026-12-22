// Vidéothèque : la fiche d'un film (résumé, réalisation, acteurs, genres, durée, saga, films voisins)
// et celle d'une série (saisons, épisodes, épisode suivant), avec lecture, reprise, vu / pas vu,
// favoris et « à regarder plus tard », et « Corriger la fiche » (components/video_fix.js). À la fin d'un épisode, le suivant se lance tout seul.
// Données sur le serveur (services/video_library.py).
//
// Sommaire :
//   partagé : showMovie(id), showShow(name)
//   interne : peopleHtml, genresHtml, toggleHtml, listButtonsHtml, watchedHtml, playButtonsHtml, relatedHtml, episodeHtml, play,
//             playNext, bindPage, wikiHtml, bindFix
import { toast } from "../components/dialogs.js";
import { fixMatch } from "../components/video_fix.js";
import { cardHtml, clock, episodeCode, minutes, posterHtml, rowHtml } from "../components/video_cards.js";
import { openViewer, viewerElement } from "../components/viewer.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

/** Réalisation et acteurs : chaque nom mène à ses autres films de la vidéothèque. */
function peopleHtml(video, isShow) {
  const link = (name) => `<a class="link" href="#/videotheque?qui=${encodeURIComponent(name)}">${escapeHtml(name)}</a>`;
  const lines = [];
  if (video.directors?.length)
    lines.push(
      `<p><span class="note">${isShow ? t("Création") : t("Réalisation")}</span> ${video.directors.map(link).join(", ")}</p>`,
    );
  if (video.cast?.length)
    lines.push(`<p><span class="note">${t("Avec")}</span> ${video.cast.map(link).join(", ")}</p>`);
  return lines.join("");
}

/** Les genres : chaque pastille mène à l'accueil filtré sur ce genre. */
function genresHtml(genres) {
  return (genres || [])
    .map(
      (genre) =>
        `<a class="video-genre" href="#/videotheque?genre=${encodeURIComponent(genre)}">${escapeHtml(genre)}</a>`,
    )
    .join("");
}

// Une bascule (vu, favori, plus tard) : une marque et un mot court, comme sur les applis de streaming ;
// la phrase entière pour les lecteurs d'écran.
function toggleHtml(attributes, on, marks, label, spoken) {
  return `<button class="btn video-toggle" type="button" ${attributes} aria-pressed="${on}" aria-label="${escapeHtml(spoken)}"><span class="video-toggle-mark" aria-hidden="true">${on ? marks[1] : marks[0]}</span><span>${escapeHtml(label)}</span></button>`;
}

/** Mes favoris, à regarder plus tard : `key` = l'id du film, ou « show:Nom » pour une série. */
function listButtonsHtml(key, video) {
  const data = (list) => `data-list="${list}" data-key="${escapeHtml(key)}"`;
  return (
    toggleHtml(data("favorites"), video.favorite, ["☆", "★"], t("Favori"), t("Dans mes favoris")) +
    toggleHtml(data("later"), video.later, ["+", "✓"], t("Plus tard"), t("À regarder plus tard"))
  );
}

/** Vu ou pas vu. */
function watchedHtml(video) {
  return toggleHtml(
    `data-watched="${escapeHtml(video.id)}" data-value="${!video.watched}"`,
    video.watched,
    ["○", "✓"],
    t("Vu"),
    t("Déjà vu"),
  );
}

function playButtonsHtml(video) {
  return video.position > 30
    ? t`<button class="btn btn-primary" type="button" data-play="${escapeHtml(video.id)}" data-from="${video.position}">▶ Reprendre à ${clock(video.position)}</button>
       <button class="btn" type="button" data-play="${escapeHtml(video.id)}" data-from="0">Depuis le début</button>`
    : t`<button class="btn btn-primary" type="button" data-play="${escapeHtml(video.id)}" data-from="0">▶ Lire</button>`;
}

function relatedHtml(movie) {
  const related = movie.related || {};
  return [
    rowHtml(movie.saga ? t`La saga : ${movie.saga}` : "", (related.saga || []).map(cardHtml)),
    rowHtml(t`Du même réalisateur`, (related.director || []).map(cardHtml)),
    rowHtml(t`Dans le même genre`, (related.genre || []).map(cardHtml)),
  ].join("");
}

/** Lance la lecture ; la position part au serveur, la fiche se met à jour à la fermeture. */
function play(video, from, refresh, onEnded = null) {
  openViewer(
    [
      {
        name: video.path.split("/").pop(),
        path: video.path,
        resumeAt: from,
        onEnded,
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

/** Fin d'un épisode : le suivant (pas encore vu) part tout seul après 5 s, comme sur les applis de streaming. */
function playNext(showName, refresh) {
  return async () => {
    const show = await api("/api/videos/show?name=" + encodeURIComponent(showName)).catch(() => null);
    if (!show || !show.next) return toast(t("C'était le dernier épisode."));
    toast(t`Épisode suivant dans 5 s : ${episodeCode(show.next)}`);
    setTimeout(() => {
      if (!viewerElement.open) return; // la visionneuse a été fermée entre-temps : on s'arrête là
      play(show.next, show.next.position, refresh, playNext(showName, refresh));
    }, 5000);
  };
}

/** Boutons d'une fiche : lire, vu / pas vu, listes. */
function bindPage(videos, refresh, showName = "") {
  const find = (id) => videos.find((video) => video.id === id);
  const send = async (url, json) => {
    try {
      await api(url, { method: "POST", json });
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  content.querySelectorAll("[data-play]").forEach((button) => {
    const video = find(button.dataset.play);
    if (!video) return; // une carte « voisine » : c'est un lien vers sa fiche
    button.onclick = () =>
      play(video, Number(button.dataset.from), refresh, showName ? playNext(showName, refresh) : null);
  });
  content.querySelectorAll("[data-watched]").forEach((button) => {
    button.onclick = () =>
      send(`/api/videos/${encodeURIComponent(button.dataset.watched)}/watched`, {
        watched: button.dataset.value === "true",
      });
  });
  content.querySelectorAll("[data-list]").forEach((button) => {
    button.onclick = () =>
      send("/api/videos/list", {
        list: button.dataset.list,
        key: button.dataset.key,
        on: button.getAttribute("aria-pressed") !== "true",
      });
  });
}

/** Le lien vers Wikipédia, et « Corriger la fiche » quand ce n'est pas la bonne (ou qu'il n'y en a pas). */
function wikiHtml(wiki) {
  const link = wiki
    ? `<a class="link" href="${escapeHtml(wiki)}" target="_blank" rel="noopener noreferrer">${t("Sur Wikipédia ↗")}</a> · `
    : "";
  return `<p>${link}<button type="button" class="link fix-open" id="fix-open">${wiki ? t("Pas la bonne fiche ? Corriger") : t("Trouver la fiche")}</button></p>`;
}

function bindFix(target, title, reload) {
  $("#fix-open").onclick = async () => {
    if (await fixMatch(target, title)) reload();
  };
}

export async function showMovie(id) {
  const movie = await api("/api/videos/movie/" + encodeURIComponent(id));
  const facts = [movie.year, movie.length && minutes(movie.length)].filter(Boolean).join(" · ");
  content.innerHTML = t`<a hidden data-parent href="#/videotheque">Vidéothèque</a>
    <div class="video-detail">${posterHtml(movie.poster, movie.name, true, movie.poster_v)}
      <div><h1>${escapeHtml(movie.name)}</h1><p class="subtitle">${escapeHtml(facts)}${movie.watched ? t` · <span class="badge">Vu</span>` : ""}</p>
        <div class="video-genres">${genresHtml(movie.genres)}</div>
        <div class="actions video-play">${playButtonsHtml(movie)}</div>
        <div class="video-toggles">${watchedHtml(movie)}${listButtonsHtml(movie.id, movie)}</div>
        ${movie.summary ? `<p>${escapeHtml(movie.summary)}</p>` : ""}
        ${peopleHtml(movie, false)}
        ${wikiHtml(movie.wiki)}
        <p class="note"><code>${escapeHtml(movie.path)}</code></p></div></div>
    ${relatedHtml(movie)}`;
  bindPage([movie], () => showMovie(id).catch(showError));
  bindFix({ movie: movie.id }, movie.name, () => showMovie(id).catch(showError));
}

function episodeHtml(episode) {
  const label = `${episode.episode}. ${episode.episode_title || t("Épisode")}`;
  const done = episode.duration && !episode.watched ? Math.round((100 * episode.position) / episode.duration) : 0;
  return `<li class="setting-row video-episode${episode.watched ? " seen" : ""}">
      <span><strong>${escapeHtml(label)}</strong>${done ? ` <span class="note">${t`${done} % vu`}</span>` : ""}</span>
      <span class="actions"><button class="btn btn-small" type="button" data-play="${escapeHtml(episode.id)}" data-from="${episode.position}" aria-label="${escapeHtml(t`Lire ${label}`)}">▶</button>
        <button class="btn btn-small" type="button" data-watched="${escapeHtml(episode.id)}" data-value="${!episode.watched}" aria-label="${escapeHtml(episode.watched ? t`Pas vu : ${label}` : t`Vu : ${label}`)}">${episode.watched ? "✓" : "○"}</button></span></li>`;
}

export async function showShow(name) {
  const show = await api("/api/videos/show?name=" + encodeURIComponent(name));
  const next = show.next;
  const seasons = show.seasons
    .map(
      (season) =>
        `<section class="card pad"><h2>${t`Saison ${season.number}`}</h2><ul class="workshop-list">${season.episodes.map(episodeHtml).join("")}</ul></section>`,
    )
    .join("");
  content.innerHTML = t`<a hidden data-parent href="#/videotheque">Vidéothèque</a>
    <div class="video-detail">${posterHtml(show.poster, show.name, true, show.poster_v)}
      <div><h1>${escapeHtml(show.name)}</h1>
        <div class="video-genres">${genresHtml(show.genres)}</div>
        <div class="actions video-play">${next ? `<button class="btn btn-primary" type="button" data-play="${escapeHtml(next.id)}" data-from="${next.position}">▶ ${escapeHtml(episodeCode(next))}</button>` : t`<span class="note">Tout est vu.</span>`}</div>
        <div class="video-toggles">${listButtonsHtml("show:" + show.name, show)}</div>
        ${show.summary ? `<p>${escapeHtml(show.summary)}</p>` : ""}
        ${peopleHtml(show, true)}
        ${wikiHtml(show.wiki)}</div></div>
    ${seasons}`;
  bindPage(
    show.seasons.flatMap((season) => season.episodes),
    () => showShow(name).catch(showError),
    name,
  );
  bindFix({ show: show.name }, show.name, () => showShow(name).catch(showError));
}
