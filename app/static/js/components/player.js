// Lecteur vidéo : lit tous les formats (conversion par le serveur), sous-titres, son, plein écran, image dans l'image.
//
// Sommaire :
//   partagé : activePlayer, startVideo (entry.resumeAt : partir de là ; entry.onProgress : suivre la position ;
//             entry.onEnded : à la fin)
//   interne : openPlayer, playerHtml, report, bindPlayback, bindMenu, endPlayer
//   (l'image : player_stream.js ; se déplacer : player_gestures.js ; son, plein écran, image dans l'image :
//   player_controls.js)
import { PLAYER_ICONS, setupFullscreen, setupPictureInPicture, setupSound } from "./player_controls.js";
import { bindSeekBar, bindTaps, fill, keyboardHandler, wakeControls } from "./player_gestures.js";
import { playFrom, readableTime, showState, subtitles } from "./player_stream.js";
import { viewerElement } from "./viewer.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

export let activePlayer = null;

export async function startVideo(entry) {
  if (activePlayer) activePlayer.end();
  let info = null;
  let serverError = "";
  try {
    info = await api("/api/playback/info?path=" + encodeURIComponent(entry.path));
  } catch (error) {
    serverError = error.message || ""; // moteur indisponible ou fichier illisible : on essaie la lecture directe
  }
  if (!$("#player")) return;
  // Même lecteur pour toutes les vidéos : lu tel quel quand le navigateur sait le faire, converti sinon.
  return openPlayer(
    entry,
    info || { duration: 0, audios: [], subtitles: [], video: { codec: "" }, inconnu: true, error: serverError },
    !info || info.direct,
  );
}

// Le lecteur : l'image, la barre, les boutons, le menu son et sous-titres.
function playerHtml(info, directPlay, defaultAudio, texts) {
  return t`
    <video playsinline webkit-playsinline disablepictureinpicture></video>
    <div class="skip-hint left" id="skip-left" hidden></div><div class="skip-hint right" id="skip-right" hidden></div>
    <div class="player-state" id="player-state">${directPlay ? t("Chargement…") : t("Le serveur prépare la vidéo…")}</div>
    <div class="commands">
      <input type="range" class="bar" id="player-bar" min="0" max="${Math.floor(info.duration)}" value="0" step="1" aria-label="Position">
      <div class="command-row">
        <div class="group">
          <button class="player-icon" type="button" id="player-play" aria-label="Lecture">${PLAYER_ICONS.jouer}</button>
          <span class="volume-group"><button class="player-icon" type="button" id="player-sound" aria-label="Couper le son">${PLAYER_ICONS.sound}</button>
          <input type="range" id="player-volume" class="volume" min="0" max="1" step="0.05" value="1" aria-label="Volume"></span>
          <span class="time"><span id="player-time">0:00</span> / <span id="player-duration">${readableTime(info.duration)}</span></span>
        </div>
        <div class="group">
          ${info.audios.length > 1 || texts.length ? t`<button class="player-icon" type="button" id="player-settings" aria-label="Son et sous-titres" aria-expanded="false">${PLAYER_ICONS.reglages}</button>` : ""}
          <button class="player-icon" type="button" id="player-pip" aria-label="Image dans l'image" hidden>${PLAYER_ICONS.picture_in_picture}</button>
          <button class="player-icon" type="button" id="player-fullscreen" aria-label="Plein écran">${PLAYER_ICONS.plein}</button>
        </div>
      </div>
      <div class="player-menu" id="player-menu" hidden>
        ${info.audios.length > 1 ? t`<label>Son<select id="player-audio">${info.audios.map((track) => `<option value="${track.index}"${track.index === defaultAudio ? " selected" : ""}>${escapeHtml(track.name)}</option>`).join("")}</select></label>` : ""}
        ${texts.length ? t`<label>Sous-titres<select id="player-subtitles"><option value="">Aucun</option>${texts.map((value) => `<option value="${value.index}">${escapeHtml(value.name)}</option>`).join("")}</select></label>` : ""}
      </div>
    </div>
    <p class="note player-info">${directPlay ? t("Lu directement") : t`Lu par le serveur (format ${escapeHtml((info.video.codec || "?").toUpperCase())})`}${info.subtitles.length > texts.length ? t(" · certains sous-titres sont des images : non affichés") : ""} · touche deux fois à gauche ou à droite de l'image : 10 s</p>`;
}

function openPlayer(entry, info, directPlay) {
  const area = $("#player");
  if (!area) return;
  const defaultAudio = (info.audios.find((track) => track.default) || info.audios[0] || {}).index;
  const texts = info.subtitles.filter((value) => value.text);
  area.innerHTML = playerHtml(info, directPlay, defaultAudio, texts);
  // L'état du lecteur, partagé avec player_stream.js et player_gestures.js.
  const player = {
    entry,
    info,
    direct: directPlay,
    area,
    video: area.querySelector("video"),
    bar: $("#player-bar"),
    timeLabel: $("#player-time"),
    playButton: $("#player-play"),
    state: $("#player-state"),
    menu: $("#player-menu"),
    settingsButton: $("#player-settings"),
    playback: { sid: null, start: 0, audio: defaultAudio, subtitle: null, hls: null, dragging: false, finished: false },
    tap: { t: 0, side: 0, streak: 0, timer: null, hidden: null },
    jump: null,
    idleTimer: null,
    lastReport: 0,
  };
  bindPlayback(player);
  bindSeekBar(player);
  bindTaps(player);
  const keyboard = keyboardHandler(player);
  document.addEventListener("keydown", keyboard);
  bindMenu(player);
  setupSound(player.video);
  const isFullscreen = setupFullscreen(area, () => wakeControls(player));
  setupPictureInPicture(player.video, isFullscreen);
  area.addEventListener("pointermove", () => wakeControls(player));
  viewerElement.addEventListener(
    "cancel",
    (event) => {
      if (area.classList.contains("full")) {
        event.preventDefault();
        area.classList.remove("full");
      }
    },
    { once: true },
  );
  activePlayer = { end: () => endPlayer(player, keyboard) };
  playFrom(player, entry.resumeAt || 0); // la vidéothèque reprend là où on s'était arrêté
}

// La vidéothèque suit où on en est : entry.onProgress(position, durée), toutes les 15 s et à la pause.
function report(player, force = false) {
  const { entry, playback, video, info } = player;
  if (!entry.onProgress || !playback.sid) return;
  const now = Date.now();
  if (!force && now - player.lastReport < 15000) return;
  player.lastReport = now;
  entry.onProgress(playback.start + video.currentTime, info.duration || video.duration || 0);
}

// Lecture, pause, fin, temps qui passe.
function bindPlayback(player) {
  const { video, playButton, playback, entry, bar, timeLabel } = player;
  video.addEventListener("playing", () => showState(player, ""));
  video.addEventListener("waiting", () => showState(player, t("Chargement…")));
  video.addEventListener("play", () => {
    playButton.innerHTML = PLAYER_ICONS.pause;
    playButton.setAttribute("aria-label", t("Pause"));
  });
  video.addEventListener("pause", () => {
    playButton.innerHTML = PLAYER_ICONS.jouer;
    playButton.setAttribute("aria-label", t("Lecture"));
    report(player, true);
    wakeControls(player);
  });
  // Fin de la vidéo : la vidéothèque lance l'épisode suivant (entry.onEnded).
  video.addEventListener("ended", () => {
    report(player, true);
    if (entry.onEnded && !playback.finished) entry.onEnded();
  });
  video.addEventListener("timeupdate", () => {
    report(player);
    const seconds = playback.start + video.currentTime;
    timeLabel.textContent = readableTime(seconds);
    if (!playback.dragging) bar.value = String(Math.floor(seconds));
    fill(player);
  });
  playButton.onclick = () => {
    if (!playback.sid) playFrom(player, 0);
    else if (video.paused) video.play();
    else video.pause();
  };
}

// Son et sous-titres : un petit menu, comme les lecteurs habituels.
function bindMenu(player) {
  const { playback, video, menu, settingsButton } = player;
  const audio = $("#player-audio");
  if (audio)
    audio.onchange = () => {
      playback.audio = +audio.value;
      playFrom(player, playback.start + video.currentTime);
    };
  const subtitleTrack = $("#player-subtitles");
  if (subtitleTrack)
    subtitleTrack.onchange = () => {
      playback.subtitle = subtitleTrack.value === "" ? null : +subtitleTrack.value;
      subtitles(player);
    };
  if (settingsButton)
    settingsButton.onclick = (event) => {
      event.stopPropagation();
      menu.hidden = !menu.hidden;
      settingsButton.setAttribute("aria-expanded", String(!menu.hidden));
      wakeControls(player);
    };
  menu.addEventListener("click", (event) => event.stopPropagation());
}

// Fermer le lecteur : dire où on en est, arrêter la conversion, tout lâcher.
function endPlayer(player, keyboard) {
  const { playback, video } = player;
  report(player, true);
  playback.finished = true;
  document.removeEventListener("keydown", keyboard);
  try {
    if (document.pictureInPictureElement === video) document.exitPictureInPicture();
  } catch (_) {
    /* rien */
  }
  if (playback.hls) playback.hls.destroy();
  if (playback.sid && playback.sid !== "direct")
    api(`/api/playback/${playback.sid}/stop`, { method: "POST" }).catch(() => {});
  video.removeAttribute("src");
  video.load();
  activePlayer = null;
}
