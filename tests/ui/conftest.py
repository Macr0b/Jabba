"""Tests de l'interface : l'appli en démo, ouverte dans un vrai navigateur (Chromium), sur ordinateur et sur téléphone."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

import pytest
from ui_tools import wait_until

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "app")
playwright = pytest.importorskip("playwright.sync_api")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def jabba_app():
    """Démarre Jabba en démo avec un dossier « Films » contenant une petite vidéo."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg absent")
    d = tempfile.mkdtemp(prefix="jabba-ui-")
    os.chmod(d, 0o711)
    movies = os.path.join(d, "films", "Films")
    os.makedirs(movies)
    srt = os.path.join(d, "st.srt")
    with open(srt, "w") as f:
        f.write("1\n00:00:01,000 --> 00:00:05,000\nBonjour\n")
    # HEVC (donc converti par le serveur), deux pistes son et des sous-titres : tout le lecteur sert.
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "quiet",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=20:size=640x360:rate=25",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=20",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=20:frequency=880",
            "-i",
            srt,
            "-map",
            "0",
            "-map",
            "1",
            "-map",
            "2",
            "-map",
            "3",
            "-c:v",
            "libx265",
            "-x265-params",
            "log-level=none",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-c:s",
            "srt",
            "-metadata:s:a:0",
            "language=fre",
            "-metadata:s:a:1",
            "language=eng",
            os.path.join(movies, "Film test.mkv"),
        ],
        check=True,
    )
    os.makedirs(os.path.join(d, "invites"))
    port = free_port()
    env = dict(
        os.environ,
        JABBA_DEMO="1",
        TS_USERS="rob@exemple.fr",
        JABBA_DATA=d,
        JABBA_ADMIN=f"{d}/admin.json",
        JABBA_JOURNAL=f"{d}/journal.jsonl",
        JABBA_DONNEES=f"{d}/accueil.json",
        JABBA_DOSSIER_INVITES=f"{d}/invites",
        JABBA_LECTURE=f"{d}/lecture",
        JABBA_DEMO_SOURCE="disk",
        JABBA_CORBEILLE=f"{d}/corbeille",
        DOSSIERS_DISQUE=f"Films et séries={d}/films",
        JABBA_JOURNAUX_AUTRES="",
        JABBA_PHOTOS_ATTENTE="0",
    )
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--port", str(port)],
        cwd=APP,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=open(f"{d}/appli.log", "w"),
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/api/me", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.fail("L'appli ne démarre pas : " + open(f"{d}/appli.log").read()[-500:])
    yield url
    p.terminate()
    p.wait(10)
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="session")
def browser():
    with playwright.sync_playwright() as pw:
        # Sur GitHub, le navigateur complet (le Chromium de Playwright ne lit pas le H.264) ; ailleurs, celui qui est là.
        channel = os.environ.get("JABBA_UI_NAVIGATEUR")
        # Une fausse caméra (une mire qui bouge) : pour tester Numériser sans appareil.
        fake_camera = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
        b = pw.chromium.launch(args=fake_camera, **({"channel": channel} if channel else {}))
        yield pw, b
        b.close()


DEVICES = {"ordinateur": {"viewport": {"width": 1280, "height": 800}}, "iphone": "iPhone 13"}


@pytest.fixture(params=list(DEVICES))
def page(request, browser, jabba_app):
    """Une page connectée en admin, sur ordinateur puis sur téléphone. Toute erreur JavaScript fait échouer le test."""
    pw, b = browser
    opts = DEVICES[request.param]
    ctx = b.new_context(
        **(pw.devices[opts] if isinstance(opts, str) else opts),
        permissions=["clipboard-read", "clipboard-write", "camera"],
    )
    p = ctx.new_page()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    # Tout ce que la politique de sécurité de la page bloque est une erreur aussi.
    p.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
    p.device = request.param
    p.goto(jabba_app + "/")
    p.wait_for_selector("#login", state="attached")
    p.evaluate("document.querySelector('#login').click()")
    p.fill("input[name=username]", "serveur-demo")
    p.fill("input[name=password]", "demo-mot-de-passe")
    p.press("input[name=password]", "Enter")
    # Connecté pour de bon : le compte s'affiche en bas du menu (une double vérification restée d'un autre test
    # laisserait une fenêtre ouverte, et l'échec le dit ici plutôt que plus loin).
    p.wait_for_selector("#who .who-text", state="attached", timeout=15000)
    wait_until(p, "!document.querySelector('dialog[open]')")
    p.wait_for_timeout(500)
    p.root = jabba_app
    yield p
    ctx.close()
    assert not errors, "Erreurs JavaScript : " + " | ".join(errors)
