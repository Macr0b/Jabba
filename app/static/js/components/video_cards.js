// Vidéothèque : les affiches et les cartes (film, épisode, série), partagées par l'accueil et les fiches.
//
// Sommaire :
//   partagé : clock, minutes, plain, searchText, posterHtml, cardHtml, showCardHtml, rowHtml, episodeCode
//   interne : dataAttributes, badgesHtml
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

/** Une position en secondes : « 42 min », « 1 h 05 ». */
export const clock = (seconds) => minutes(Math.floor(seconds / 60));

/** Une durée en minutes : « 95 min », « 2 h 28 ». */
export const minutes = (total) =>
  total >= 60 ? `${Math.floor(total / 60)} h ${String(total % 60).padStart(2, "0")}` : `${total} min`;

/** Sans accents ni majuscules : la recherche trouve « timothee » dans « Timothée ». */
export const plain = (text) =>
  String(text || "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();

/** Ce que la recherche lit : le titre, la réalisation et les acteurs. */
export const searchText = (video) => plain([video.name, ...(video.directors || []), ...(video.cast || [])].join(" | "));

export const episodeCode = (video) =>
  `S${String(video.season).padStart(2, "0")}E${String(video.episode).padStart(2, "0")}${video.episode_title ? " · " + video.episode_title : ""}`;

export function posterHtml(key, name, big = false, version = 0) {
  return key
    ? `<img class="video-poster${big ? " big" : ""}" src="/api/videos/poster?key=${encodeURIComponent(key)}&v=${version}" alt="" loading="lazy">`
    : `<span class="video-poster empty${big ? " big" : ""}" aria-hidden="true">${escapeHtml((name || "?").slice(0, 1).toUpperCase())}</span>`;
}

/** Ce qui sert à trier et filtrer une carte, côté navigateur. */
function dataAttributes(video) {
  return `data-name="${escapeHtml(searchText(video))}" data-title="${escapeHtml(plain(video.name))}" data-year="${video.year || 0}"
    data-added="${Math.round(video.added || 0)}" data-length="${video.length || 0}" data-seen="${video.watched ? 1 : 0}"
    data-genres="${escapeHtml((video.genres || []).join("|"))}"`;
}

function badgesHtml(video) {
  return [
    video.watched ? `<span class="video-seen" title="${escapeHtml(t("Vu"))}">✓</span>` : "",
    video.favorite ? `<span class="video-favorite" title="${escapeHtml(t("Favori"))}">★</span>` : "",
  ].join("");
}

/** Un film ou un épisode : affiche, titre, année et durée, et la barre « déjà vu » s'il est commencé. */
export function cardHtml(video) {
  const href = video.show
    ? `#/videotheque?serie=${encodeURIComponent(video.show)}`
    : `#/videotheque?film=${encodeURIComponent(video.id)}`;
  const subtitle = video.show
    ? episodeCode(video)
    : [video.year, video.length && minutes(video.length)].filter(Boolean).join(" · ");
  const done = video.duration ? Math.min(100, Math.round((100 * video.position) / video.duration)) : 0;
  return `<a class="video-card" href="${href}" ${dataAttributes(video)}>
      ${posterHtml(video.poster, video.name, false, video.poster_v)}
      ${done ? `<span class="video-progress" style="--done:${done}%"></span>` : ""}${badgesHtml(video)}
      <strong>${escapeHtml(video.name)}</strong><span class="note">${escapeHtml(String(subtitle))}</span></a>`;
}

export function showCardHtml(show) {
  const left = show.unwatched ? t`${show.unwatched} à voir` : t("Tout vu");
  return `<a class="video-card" href="#/videotheque?serie=${encodeURIComponent(show.name)}" ${dataAttributes({ ...show, watched: !show.unwatched })}>
      ${posterHtml(show.poster, show.name, false, show.poster_v)}${badgesHtml({ ...show, watched: !show.unwatched })}
      <strong>${escapeHtml(show.name)}</strong><span class="note">${t`${show.episodes} épisodes`} · ${escapeHtml(left)}</span></a>`;
}

/** Une rangée (défile sur le côté) ou une grille, avec son titre ; rien si elle est vide. */
export function rowHtml(title, cards, grid = false, id = "") {
  if (!cards.length) return "";
  return `<section class="video-row"${id ? ` id="${id}"` : ""}><h2>${escapeHtml(title)}</h2><div class="${grid ? "video-grid" : "video-strip"}">${cards.join("")}</div></section>`;
}
