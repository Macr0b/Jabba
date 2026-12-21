// Lecteur vidéo : faire venir l'image. Lu tel quel quand le navigateur sait le lire ; sinon le serveur le convertit
// pendant la lecture (comme VLC le ferait), en HLS : certains navigateurs le lisent seuls, les autres avec hls.js
// (livré avec l'appli). Utilisé par components/player.js.
//
// `player` = l'état du lecteur ouvert (voir openPlayer dans player.js).
//
// Sommaire :
//   partagé : readableTime, showState, subtitles, playFrom
//   interne : loadHls, playDirect, playConverted, keepNativeAt, attachHls, HLS_SETTINGS
import { viewUrl } from "./viewer.js";
import { api } from "../core/api.js";
import { $ } from "../core/dom.js";
import { t } from "../core/i18n.js";

export function readableTime(value) {
  value = Math.max(0, Math.floor(value || 0));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const amount = value % 60;
  return (hours ? hours + ":" + String(minutes).padStart(2, "0") : minutes) + ":" + String(amount).padStart(2, "0");
}

// Le message au milieu de l'image (« Chargement… ») ; vide, il disparaît.
export function showState(player, message) {
  player.state.textContent = message;
  player.state.hidden = !message;
}

function loadHls() {
  if (window.Hls) return Promise.resolve();
  return new Promise((ok, failed) => {
    const script = document.createElement("script");
    script.src = "/static/vendor/hls.min.js";
    script.onload = ok;
    script.onerror = failed;
    document.head.appendChild(script);
  });
}

// Les sous-titres choisis, recalés sur le point de départ de la conversion.
export function subtitles(player) {
  const { video, playback, entry } = player;
  video.querySelectorAll("track").forEach((element) => element.remove());
  if (playback.subtitle === null) return;
  const trackElement = document.createElement("track");
  trackElement.kind = "subtitles";
  trackElement.default = true;
  trackElement.label = "Sous-titres";
  trackElement.src = `/api/playback/subtitles?path=${encodeURIComponent(entry.path)}&track=${playback.subtitle}&start=${playback.start}`;
  video.appendChild(trackElement);
  trackElement.addEventListener("load", () => {
    trackElement.track.mode = "showing";
  });
}

// Lire à partir de `seconds`.
export function playFrom(player, seconds) {
  if (player.direct) playDirect(player, seconds);
  else return playConverted(player, seconds);
}

// Fichier lu tel quel : le navigateur va où on veut tout seul. S'il n'y arrive pas, le serveur convertit.
function playDirect(player, seconds) {
  const { video, playback, info, entry } = player;
  if (playback.sid) {
    video.currentTime = seconds;
    return;
  }
  playback.sid = "direct";
  video.src = viewUrl(entry.path);
  subtitles(player);
  video.addEventListener(
    "error",
    () => {
      if (!playback.finished && !info.inconnu) {
        player.direct = false;
        playback.sid = null;
        playFrom(player, seconds);
      } else
        showState(
          player,
          t("Ce format ne se lit pas dans le navigateur.") +
            (info.error ? " " + t`Le serveur n'a pas pu le convertir : ${info.error}` : ""),
        );
    },
    { once: true },
  );
  video.addEventListener(
    "loadedmetadata",
    () => {
      if (!info.duration && isFinite(video.duration)) {
        info.duration = video.duration;
        player.bar.max = String(Math.floor(video.duration));
        $("#player-duration").textContent = readableTime(video.duration);
      }
      if (seconds) video.currentTime = seconds;
    },
    { once: true },
  );
  video.play().catch(() => showState(player, t("Clique sur ▶ pour lancer la lecture.")));
}

// Converti par le serveur : une session de conversion qui part de `seconds`.
async function playConverted(player, seconds) {
  const { video, playback, entry } = player;
  showState(player, t("Le serveur prépare la vidéo…"));
  if (playback.hls) {
    playback.hls.destroy();
    playback.hls = null;
  }
  video.removeAttribute("src");
  video.load();
  let session;
  try {
    session = await api("/api/playback/start", {
      method: "POST",
      json: { path: entry.path, start: seconds, audio: playback.audio, replaces: playback.sid },
    });
  } catch (error) {
    showState(player, error.message);
    return;
  }
  if (playback.finished) {
    api(`/api/playback/${session.id}/stop`, { method: "POST" }).catch(() => {});
    return;
  }
  playback.sid = session.id;
  playback.start = session.start ?? seconds; // le serveur peut repartir un peu avant (image clé)…
  // … on avance alors jusqu'au moment demandé. Et les lecteurs HLS intégrés (ceux des téléphones, et des navigateurs récents)
  // partent « au plus récent » d'une liste qui grandit : on les ramène au bon endroit.
  const target = Math.max(0, seconds - playback.start);
  video.addEventListener(
    "loadedmetadata",
    () => {
      if (Math.abs(video.currentTime - target) > 0.5) video.currentTime = target;
    },
    { once: true },
  );
  subtitles(player);
  // hls.js partout où il marche (téléphones récents compris) : il suit nos consignes. Le lecteur
  // intégré du navigateur, qui saute « au plus récent », ne sert qu'en dernier recours.
  try {
    await loadHls();
  } catch (_) {
    /* hors ligne : lecteur intégré */
  }
  if (window.Hls && window.Hls.isSupported()) attachHls(player, session.url);
  else keepNativeAt(player, session.url, target);
  video.play().catch(() => showState(player, t("Clique sur ▶ pour lancer la lecture.")));
}

// Lecteur intégré : pendant 8 s, on l'empêche de sauter « au plus récent ».
function keepNativeAt(player, url, target) {
  const { video, playback } = player;
  video.src = url;
  playback.kept = true;
  setTimeout(() => {
    playback.kept = false;
  }, 8000);
  video.addEventListener("timeupdate", function keep() {
    if (!playback.kept) return video.removeEventListener("timeupdate", keep);
    if (video.currentTime > target + 3) video.currentTime = target;
  });
}

// La liste grandit pendant la conversion : hls.js la prendrait pour du direct et sauterait
// « au plus récent ». On le lui interdit : lecture depuis le début, sans rattrapage.
const HLS_SETTINGS = {
  autoStartLoad: false,
  maxBufferLength: 40,
  manifestLoadingMaxRetry: 10,
  levelLoadingMaxRetry: 10,
  fragLoadingMaxRetry: 10,
  liveSyncDurationCount: 1e9,
  liveMaxLatencyDurationCount: Infinity,
  maxLiveSyncPlaybackRate: 1,
  liveDurationInfinity: true,
  lowLatencyMode: false,
};

function attachHls(player, url) {
  const { playback } = player;
  playback.hls = new window.Hls(HLS_SETTINGS);
  playback.hls.on(window.Hls.Events.MANIFEST_PARSED, () => playback.hls.startLoad(0)); // toujours depuis le premier morceau
  playback.hls.on(window.Hls.Events.ERROR, (_, data) => {
    if (data.fatal) showState(player, t("Lecture interrompue. Clique sur ▶ pour reprendre."));
  });
  playback.hls.loadSource(url);
  playback.hls.attachMedia(player.video);
}
