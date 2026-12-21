// Lecteur vidéo : se déplacer dans la vidéo — la barre, ±10 s qui s'additionnent, deux touches à gauche ou à
// droite de l'image, le clavier — et les commandes qui se cachent pendant la lecture. Utilisé par player.js.
//
// `player` = l'état du lecteur ouvert (voir openPlayer dans player.js).
//
// Sommaire :
//   partagé : bindSeekBar, bindTaps, keyboardHandler, wakeControls, fill
//   interne : position, seekTo, shift, showJump, closeMenu, isDoubleTap, KEYS
import { playFrom, readableTime } from "./player_stream.js";
import { viewerElement } from "./viewer.js";
import { $ } from "../core/dom.js";

const position = (player) => player.playback.start + player.video.currentTime;

// La barre se remplit (partie vue) comme sur les lecteurs habituels.
export function fill(player) {
  const { bar, info } = player;
  bar.style.setProperty("--pct", (info.duration ? Math.min(100, (100 * +bar.value) / info.duration) : 0) + "%");
}

export function bindSeekBar(player) {
  const { bar, playback, timeLabel } = player;
  bar.addEventListener("input", () => {
    playback.dragging = true;
    timeLabel.textContent = readableTime(+bar.value);
    fill(player);
    wakeControls(player);
  });
  bar.addEventListener("change", () => {
    playback.dragging = false;
    seekTo(player, +bar.value);
  });
}

// Aller à `seconds` : directement si c'est déjà converti, sinon le serveur repart de là.
function seekTo(player, seconds) {
  const { info, playback, video, bar, timeLabel } = player;
  seconds = Math.max(0, Math.min(seconds, (info.duration || Infinity) - 1));
  timeLabel.textContent = readableTime(seconds);
  bar.value = String(Math.floor(seconds));
  const inside = seconds - playback.start;
  const end = video.buffered.length ? video.buffered.end(video.buffered.length - 1) : 0;
  if (player.direct) {
    playback.kept = false;
    playFrom(player, seconds);
  } else if (inside >= 0 && inside <= end) {
    playback.kept = false;
    video.currentTime = inside;
  } else playFrom(player, seconds);
}

// Plusieurs appuis rapides sur ±10 s s'additionnent avant de relancer (utile quand le serveur convertit).
function shift(player, amount) {
  if (!player.jump) player.jump = { target: position(player) };
  const jump = player.jump;
  jump.target = Math.max(0, jump.target + amount);
  player.timeLabel.textContent = readableTime(jump.target);
  player.bar.value = String(Math.floor(jump.target));
  clearTimeout(jump.timer);
  jump.timer = setTimeout(() => {
    player.jump = null;
    seekTo(player, jump.target);
  }, 350);
}

// « +30 s » qui s'affiche un instant du côté touché.
function showJump(player, side) {
  const { tap } = player;
  const element = side < 0 ? $("#skip-left") : $("#skip-right");
  element.textContent = (side < 0 ? "« −" : "+") + tap.streak * 10 + " s" + (side < 0 ? "" : " »");
  element.hidden = false;
  clearTimeout(tap.hidden);
  tap.hidden = setTimeout(() => {
    element.hidden = true;
  }, 700);
}

// Une touche sur l'image, menu ouvert : elle ferme juste le menu.
function closeMenu(player) {
  if (player.menu.hidden) return false;
  player.menu.hidden = true;
  if (player.settingsButton) player.settingsButton.setAttribute("aria-expanded", "false");
  wakeControls(player);
  return true;
}

// Deuxième touche rapide du même côté, ou suivante d'une série en cours.
function isDoubleTap(tap, side, now) {
  if (!side || tap.side !== side) return false;
  return now - tap.t < 320 || (tap.streak && now - tap.t < 700);
}

// Comme les lecteurs vidéo en ligne : deux touches rapides à gauche ou à droite de l'image = −10 s / +10 s,
// puis chaque touche suivante du même côté ajoute 10 s. Une seule touche = pause / lecture.
export function bindTaps(player) {
  const { video, area, playButton } = player;
  video.addEventListener("click", (event) => {
    const rect = video.getBoundingClientRect();
    const value = (event.clientX - rect.left) / rect.width;
    const side = value < 0.35 ? -1 : value > 0.65 ? 1 : 0;
    const now = Date.now();
    const hidden = area.classList.contains("idle");
    if (closeMenu(player)) return;
    wakeControls(player);
    if (hidden && !side) return; // commandes cachées : une touche au centre les fait juste revenir
    const tap = player.tap;
    if (isDoubleTap(tap, side, now)) {
      clearTimeout(tap.timer);
      tap.streak = tap.streak ? tap.streak + 1 : 1;
      tap.t = now;
      tap.side = side;
      shift(player, 10 * side);
      showJump(player, side);
      return;
    }
    Object.assign(tap, { t: now, side, streak: 0 });
    clearTimeout(tap.timer);
    tap.timer = setTimeout(
      () => {
        if (!tap.streak) playButton.onclick();
      },
      side ? 320 : 0,
    );
  });
  video.addEventListener("dblclick", (event) => event.preventDefault());
}

// Les touches du clavier : le bouton (ou l'action) de chacune.
const KEYS = {
  " ": (player) => player.playButton.onclick(),
  k: (player) => player.playButton.onclick(),
  m: () => $("#player-sound").onclick(),
  f: () => $("#player-fullscreen").onclick(),
  i: () => !$("#player-pip").hidden && $("#player-pip").onclick(),
};

export function keyboardHandler(player) {
  return (event) => {
    if (!viewerElement.open || /INPUT|SELECT|TEXTAREA/.test(event.target.tagName)) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const direction = event.key === "ArrowLeft" ? -1 : 1;
      shift(player, 10 * direction);
      const tap = player.tap;
      tap.streak = tap.side === direction && Date.now() - tap.t < 700 ? tap.streak + 1 : 1;
      tap.side = direction;
      tap.t = Date.now();
      showJump(player, direction);
    } else if (KEYS[event.key]) {
      if (event.key === "i" && $("#player-pip").hidden) return;
      event.preventDefault();
      KEYS[event.key](player);
    }
  };
}

// Les commandes se cachent après 3 s sans toucher pendant la lecture ; un geste les fait revenir.
export function wakeControls(player) {
  const { area, video, menu } = player;
  area.classList.remove("idle");
  clearTimeout(player.idleTimer);
  player.idleTimer = setTimeout(() => {
    if (!video.paused && menu.hidden) area.classList.add("idle");
  }, 3000);
}
