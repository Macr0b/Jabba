// Lecteur vidéo : lit tous les formats (conversion par le serveur), sous-titres, son, plein écran, image dans l'image.
//
// Sommaire :
//   partagé : activePlayer, startVideo (entry.resumeAt : partir de là ; entry.onProgress : suivre la position ;
//             entry.onEnded : à la fin)
//   interne : readableTime, loadHls, openPlayer (son, plein écran, image dans l'image : player_controls.js)
import { PLAYER_ICONS, setupFullscreen, setupPictureInPicture, setupSound } from "./player_controls.js";
import { viewUrl, viewerElement } from "./viewer.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

// ------------------------------------------------------------ lecteur vidéo
// Si le navigateur sait lire le fichier, on le lit tel quel. Sinon le serveur le
// convertit pendant la lecture (comme VLC le ferait), en HLS : certains navigateurs le lisent seuls,
// les autres navigateurs avec hls.js (livré avec l'appli).
export let activePlayer = null;
const readableTime = (value) => {
  value = Math.max(0, Math.floor(value || 0));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const amount = value % 60;
  return (hours ? hours + ":" + String(minutes).padStart(2, "0") : minutes) + ":" + String(amount).padStart(2, "0");
};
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

// Icônes du lecteur (traits blancs, comme les lecteurs vidéo habituels).

async function openPlayer(entry, info, directPlay) {
  const area = $("#player");
  if (!area) return;
  const defaultAudio = (info.audios.find((track) => track.default) || info.audios[0] || {}).index;
  const playback = {
    sid: null,
    start: 0,
    audio: defaultAudio,
    subtitle: null,
    hls: null,
    dragging: false,
    finished: false,
  };
  const texts = info.subtitles.filter((value) => value.text);
  area.innerHTML = t`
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
  const video = area.querySelector("video");
  const bar = $("#player-bar");
  const timeLabel = $("#player-time");
  const playButton = $("#player-play");
  const state = $("#player-state");
  const show = (message) => {
    state.textContent = message;
    state.hidden = !message;
  };

  const subtitles = () => {
    video.querySelectorAll("track").forEach((seconds) => seconds.remove());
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
  };

  const from = async (seconds) => {
    if (directPlay) {
      // fichier lu tel quel : le navigateur va où on veut tout seul
      if (!playback.sid) {
        playback.sid = "direct";
        video.src = viewUrl(entry.path);
        subtitles();
        video.addEventListener(
          "error",
          () => {
            if (!playback.finished && !info.inconnu) {
              directPlay = false;
              playback.sid = null;
              from(seconds);
            } else
              show(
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
              bar.max = String(Math.floor(video.duration));
              $("#player-duration").textContent = readableTime(video.duration);
            }
            if (seconds) video.currentTime = seconds;
          },
          { once: true },
        );
        video.play().catch(() => show(t("Clique sur ▶ pour lancer la lecture.")));
      } else video.currentTime = seconds;
      return;
    }
    show(t("Le serveur prépare la vidéo…"));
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
      show(error.message);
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
    subtitles();
    // hls.js partout où il marche (téléphones récents compris) : il suit nos consignes. Le lecteur
    // intégré du navigateur, qui saute « au plus récent », ne sert qu'en dernier recours.
    try {
      await loadHls();
    } catch (_) {
      /* hors ligne : lecteur intégré */
    }
    if (!(window.Hls && window.Hls.isSupported())) {
      video.src = session.url;
      playback.kept = true;
      setTimeout(() => {
        playback.kept = false;
      }, 8000);
      video.addEventListener("timeupdate", function keep() {
        if (!playback.kept) return video.removeEventListener("timeupdate", keep);
        if (video.currentTime > target + 3) video.currentTime = target;
      });
    } else {
      // La liste grandit pendant la conversion : hls.js la prendrait pour du direct et sauterait
      // « au plus récent ». On le lui interdit : lecture depuis le début, sans rattrapage.
      playback.hls = new window.Hls({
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
      });
      playback.hls.on(window.Hls.Events.MANIFEST_PARSED, () => playback.hls.startLoad(0)); // toujours depuis le premier morceau
      playback.hls.on(window.Hls.Events.ERROR, (_, data) => {
        if (data.fatal) show(t("Lecture interrompue. Clique sur ▶ pour reprendre."));
      });
      playback.hls.loadSource(session.url);
      playback.hls.attachMedia(video);
    }
    video.play().catch(() => show(t("Clique sur ▶ pour lancer la lecture.")));
  };

  video.addEventListener("playing", () => show(""));
  video.addEventListener("waiting", () => show(t("Chargement…")));
  video.addEventListener("play", () => {
    playButton.innerHTML = PLAYER_ICONS.pause;
    playButton.setAttribute("aria-label", t("Pause"));
  });
  video.addEventListener("pause", () => {
    playButton.innerHTML = PLAYER_ICONS.jouer;
    playButton.setAttribute("aria-label", t("Lecture"));
  });
  // La vidéothèque suit où on en est : entry.onProgress(position, durée), toutes les 15 s et à la pause.
  let lastReport = 0;
  const report = (force = false) => {
    if (!entry.onProgress || !playback.sid) return;
    const now = Date.now();
    if (!force && now - lastReport < 15000) return;
    lastReport = now;
    entry.onProgress(playback.start + video.currentTime, info.duration || video.duration || 0);
  };
  video.addEventListener("pause", () => report(true));
  // Fin de la vidéo : la vidéothèque lance l'épisode suivant (entry.onEnded).
  video.addEventListener("ended", () => {
    report(true);
    if (entry.onEnded && !playback.finished) entry.onEnded();
  });
  video.addEventListener("timeupdate", () => {
    report();
    const seconds = playback.start + video.currentTime;
    timeLabel.textContent = readableTime(seconds);
    if (!playback.dragging) bar.value = String(Math.floor(seconds));
    fill();
  });
  playButton.onclick = () => {
    if (!playback.sid) from(0);
    else if (video.paused) video.play();
    else video.pause();
  };
  // La barre se remplit (partie vue) comme sur les lecteurs habituels.
  const fill = () =>
    bar.style.setProperty("--pct", (info.duration ? Math.min(100, (100 * +bar.value) / info.duration) : 0) + "%");
  bar.addEventListener("input", () => {
    playback.dragging = true;
    timeLabel.textContent = readableTime(+bar.value);
    fill();
    wakeControls();
  });
  const position = () => playback.start + video.currentTime;
  const seekTo = (seconds) => {
    seconds = Math.max(0, Math.min(seconds, (info.duration || Infinity) - 1));
    timeLabel.textContent = readableTime(seconds);
    bar.value = String(Math.floor(seconds));
    const inside = seconds - playback.start;
    const end = video.buffered.length ? video.buffered.end(video.buffered.length - 1) : 0;
    if (directPlay || (inside >= 0 && inside <= end)) {
      playback.kept = false;
      if (directPlay) from(seconds);
      else video.currentTime = inside;
    } // déjà converti : on y va directement
    else from(seconds);
  };
  bar.addEventListener("change", () => {
    playback.dragging = false;
    seekTo(+bar.value);
  });
  // Plusieurs appuis rapides sur ±10 s s'additionnent avant de relancer (utile quand le serveur convertit).
  let jump = null;
  const shift = (data) => {
    if (!jump) jump = { target: position() };
    jump.target = Math.max(0, jump.target + data);
    timeLabel.textContent = readableTime(jump.target);
    bar.value = String(Math.floor(jump.target));
    clearTimeout(jump.timer);
    jump.timer = setTimeout(() => {
      const direction = jump.target;
      jump = null;
      seekTo(direction);
    }, 350);
  };
  // Comme les lecteurs vidéo en ligne : deux touches rapides à gauche ou à droite de l'image = −10 s / +10 s,
  // puis chaque touche suivante du même côté ajoute 10 s. Une seule touche = pause / lecture.
  const indicator = { "-1": $("#skip-left"), 1: $("#skip-right") };
  let tap = { t: 0, side: 0, streak: 0, timer: null, hidden: null };
  const showJump = (side) => {
    const element = indicator[side];
    element.textContent = (side < 0 ? "« −" : "+") + tap.streak * 10 + " s" + (side < 0 ? "" : " »");
    element.hidden = false;
    clearTimeout(tap.hidden);
    tap.hidden = setTimeout(() => {
      element.hidden = true;
    }, 700);
  };
  video.onclick = null;
  video.addEventListener("click", (event) => {
    const rect = video.getBoundingClientRect();
    const value = (event.clientX - rect.left) / rect.width;
    const side = value < 0.35 ? -1 : value > 0.65 ? 1 : 0;
    const now = Date.now();
    const hidden = area.classList.contains("idle");
    if (!playerMenu.hidden) {
      playerMenu.hidden = true;
      if (settingsButton) settingsButton.setAttribute("aria-expanded", "false");
      wakeControls();
      return;
    }
    wakeControls();
    if (hidden && !side) return; // commandes cachées : une touche au centre les fait juste revenir
    if (side && ((now - tap.t < 320 && tap.side === side) || (tap.streak && tap.side === side && now - tap.t < 700))) {
      clearTimeout(tap.timer);
      tap.streak = tap.streak ? tap.streak + 1 : 1;
      tap.t = now;
      tap.side = side;
      shift(10 * side);
      showJump(side);
      return;
    }
    tap = { ...tap, t: now, side, streak: 0 };
    clearTimeout(tap.timer);
    tap.timer = setTimeout(
      () => {
        if (!tap.streak) playButton.onclick();
      },
      side ? 320 : 0,
    );
  });
  video.addEventListener("dblclick", (event) => event.preventDefault());
  const keyboard = (event) => {
    if (!viewerElement.open || /INPUT|SELECT|TEXTAREA/.test(event.target.tagName)) return;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      shift(-10);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      shift(10);
    } else if (event.key === " " || event.key === "k") {
      event.preventDefault();
      playButton.onclick();
    } else if (event.key === "m") {
      event.preventDefault();
      $("#player-sound").onclick();
    } else if (event.key === "f") {
      event.preventDefault();
      $("#player-fullscreen").onclick();
    } else if (event.key === "i" && !$("#player-pip").hidden) {
      event.preventDefault();
      $("#player-pip").onclick();
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      const direction = event.key === "ArrowLeft" ? -1 : 1;
      tap.streak = tap.side === direction && Date.now() - tap.t < 700 ? tap.streak + 1 : 1;
      tap.side = direction;
      tap.t = Date.now();
      showJump(direction);
    }
  };
  document.addEventListener("keydown", keyboard);
  const audio = $("#player-audio");
  if (audio)
    audio.onchange = () => {
      playback.audio = +audio.value;
      from(playback.start + video.currentTime);
    };
  const subtitleTrack = $("#player-subtitles");
  if (subtitleTrack)
    subtitleTrack.onchange = () => {
      playback.subtitle = subtitleTrack.value === "" ? null : +subtitleTrack.value;
      subtitles();
    };
  setupSound(video);
  const isFullscreen = setupFullscreen(area, wakeControls);
  setupPictureInPicture(video, isFullscreen);
  // Son et sous-titres : un petit menu, comme les lecteurs habituels.
  const playerMenu = $("#player-menu");
  const settingsButton = $("#player-settings");
  if (settingsButton)
    settingsButton.onclick = (event) => {
      event.stopPropagation();
      playerMenu.hidden = !playerMenu.hidden;
      settingsButton.setAttribute("aria-expanded", String(!playerMenu.hidden));
      wakeControls();
    };
  playerMenu.addEventListener("click", (event) => event.stopPropagation());
  // Les commandes se cachent après 3 s sans toucher pendant la lecture ; un geste les fait revenir.
  let idleTimer = null;
  function wakeControls() {
    area.classList.remove("idle");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      if (!video.paused && playerMenu.hidden) area.classList.add("idle");
    }, 3000);
  }
  area.addEventListener("pointermove", wakeControls);
  video.addEventListener("pause", wakeControls);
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
  activePlayer = {
    end: () => {
      report(true);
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
    },
  };
  from(entry.resumeAt || 0); // la vidéothèque reprend là où on s'était arrêté
}
