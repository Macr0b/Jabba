# Debian 13 : ffmpeg 7 (lecture d'un fichier déjà ouvert, pour le bac à sable) et setpriv (util-linux).
# Papiers : poppler (texte et pages des PDF), qpdf (tourner des pages) et tesseract (lecture des scans,
# en français et en anglais).
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends util-linux ffmpeg i965-va-driver intel-media-va-driver mesa-va-drivers \
    poppler-utils qpdf tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
    && (command -v setpriv || apt-get install -y --no-install-recommends setpriv) \
    && rm -rf /var/lib/apt/lists/*
# Le bac à sable est obligatoire : sans setpriv ou sans lecture par descripteur, la construction échoue
# (et l'appli déjà installée continue de tourner).
RUN command -v setpriv && ffmpeg -hide_banner -protocols | grep -qw fd \
    && command -v pdftotext && command -v qpdf && tesseract --list-langs 2>&1 | grep -qx fra
WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ .
# Lisible par tous : ffmpeg et Pillow tournent sous « nobody » (bac_a_sable.py), la porte du Wi-Fi sous le compte du serveur.
RUN chmod -R a+rX /app
# Avant l'appli : les données d'avant la 0.17 passent en anglais (data_migration.py, sans effet ensuite).
# L'appli complète (127.0.0.1:8090, publiée seulement par Tailscale). La porte du Wi-Fi
# (page invités) est un autre service de compose.yaml, dans son propre conteneur sans pouvoirs.
CMD ["sh", "-c", "python -m data_migration; exec uvicorn main:app --host 127.0.0.1 --port 8090 --proxy-headers --no-server-header"]
