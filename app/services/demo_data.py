"""Données fictives, utilisées seulement avec JABBA_DEMO=1 (tests hors de Jabba).

Sommaire :
  folder_listing : le contenu d'un dossier de démonstration
  search_results : la recherche dans les dossiers de démonstration
  interne : _demo_disk_report (le bilan d'un disque sur 30 jours)
"""

import time

from version import VERSION


def _demo_disk_report():
    """Un bilan de disque sur 30 jours, pour la démo : il dort la plupart du temps, la sauvegarde le réveille."""
    days = [time.strftime("%Y-%m-%d", time.localtime(time.time() - offset * 86400)) for offset in range(29, -1, -1)]
    return {
        "days": [{"day": day, "hours": 17 + (index * 7) % 6, "wakes": 1 + index % 3} for index, day in enumerate(days)],
        "measured_days": 30,
        "hours_per_day": 19.4,
        "wakes_per_day": 2.0,
        "top": [{"who": "Sauvegarde", "count": 30}, {"who": "Jellyfin", "count": 21}, {"who": "inconnu", "count": 9}],
        "habits": [
            {"who": "Sauvegarde", "time": "04:31", "days": 30, "advice": "C'est la sauvegarde de la nuit : normal."},
            {
                "who": "Jellyfin",
                "time": "02:15",
                "days": 18,
                "advice": "Sa relecture des médiathèques : place-la dans tes heures de travail (Réglages › Serveur).",
            },
        ],
    }


G = 1024**3

RAID = [
    {
        "name": "md0",
        "level": "raid1",
        "devices": 2,
        "uuid": "demo-miroir",
        "metadata": "1.2",
        "size": 3998639865856,
        "disk_size": 4000787030016,
        "members": [
            {"partition": "/dev/sdb1", "disk": "sdb", "role": "active"},
            {"partition": "/dev/sdc1", "disk": "sdc", "role": "active"},
        ],
        "degraded": False,
        "mismatch": 0,
        "sync": {"action": "idle", "progress": None},
        "missing": 0,
        "health": "ok",
    }
]

HEALTH = [
    {"id": "disques", "label": "Disques", "link": "#/disques", "level": "ok", "text": "3 disque(s) en bonne santé."},
    {
        "id": "sauvegarde",
        "label": "Sauvegarde",
        "link": "#/sauvegardes",
        "level": "ok",
        "text": "Dernière sauvegarde aujourd'hui. Restauration vérifiée.",
    },
    {
        "id": "mises-a-jour",
        "label": "Mises à jour",
        "link": "#/systeme",
        "level": "warn",
        "text": "Une mise à jour attend un redémarrage.",
    },
    {
        "id": "place",
        "label": "Place libre",
        "link": "#/disques",
        "level": "ok",
        "text": "Disque le plus rempli : 62 %.",
    },
    {"id": "outils", "label": "Outils", "link": "#/outils", "level": "ok", "text": "9 outil(s) en marche."},
    {
        "id": "nextcloud",
        "label": "Nextcloud",
        "link": "#/outils",
        "level": "ok",
        "text": "Nextcloud en marche et relié à Fichiers.",
    },
]

TODAY = [
    {"text": "2 tâches : Sortir les poubelles, Arroser les plantes", "url": "#/taches"},
    {"text": "1 prêt à récupérer : Perceuse", "url": "#/atelier"},
]

HOME_STATE = {
    "cpu": 4,
    "memory": {"total": 8 * G, "used": int(2.0 * G)},
    "temperature": 46,
    "system": {"total": 117 * G, "used": 9 * G},
    "data": {"total": 916 * G, "used": 12 * G},
    "duration": 3 * 86400 + 4 * 3600,
    "restart_required": False,
    "active_tools": 5,
    "tools_total": 5,
    "issues": [],
}

TOOLS = [
    {
        "id": "adguard-home",
        "name": "AdGuard Home",
        "role": "Bloque les publicités et les traqueurs, appareil par appareil",
        "state": "active",
        "link": "https://jabba.exemple.ts.net:3000",
        "folder": "/opt/stacks/adguard-home",
        "containers": [{"name": "adguard-home", "state": "running", "status": "Up 1 hour"}],
        "editable": True,
        "system": False,
        "icon": False,
        "in_app": False,
        "port_https": 3000,
        "optional": True,
    },
    {
        "id": "adresses",
        "name": "Adresses",
        "role": "Les adresses https des outils",
        "state": "active",
        "link": None,
        "folder": "/opt/stacks/adresses",
        "containers": [{"name": "adresse-jellyfin", "state": "running", "status": "Up 1 hour"}],
        "editable": True,
        "system": True,
        "icon": False,
        "in_app": True,
    },
    {
        "id": "jabba-app",
        "name": "Appli Jabba",
        "role": "Cette appli",
        "state": "active",
        "link": None,
        "folder": "/opt/stacks/jabba-app",
        "containers": [{"name": "jabba-app", "state": "running", "status": "Up 2 minutes"}],
        "editable": False,
        "system": True,
        "icon": False,
        "in_app": True,
    },
    {
        "id": "vaultwarden",
        "name": "Vaultwarden",
        "role": "Mots de passe, sur ordinateur, téléphone et navigateur",
        "state": "active",
        "link": "https://jabba.exemple.ts.net:8222",
        "folder": "/opt/stacks/vaultwarden",
        "containers": [{"name": "vaultwarden", "state": "running", "status": "Up 3 days"}],
        "editable": True,
        "system": False,
        "icon": False,
        "in_app": False,
    },
    {
        "id": "jellyfin",
        "name": "Jellyfin",
        "role": "Films et séries",
        "state": "active",
        "link": "https://jabba.exemple.ts.net:8443",
        "folder": "/opt/stacks/jellyfin",
        "containers": [{"name": "jellyfin", "state": "running", "status": "Up 3 days (healthy)"}],
        "editable": True,
        "system": False,
        "icon": False,
        "in_app": True,
    },
    {
        "id": "nextcloud",
        "name": "Nextcloud",
        "role": "Fichiers, photos, agenda",
        "state": "active",
        "link": "https://jabba.exemple.ts.net",
        "folder": "/opt/stacks/nextcloud",
        "containers": [
            {"name": "nextcloud", "state": "running", "status": "Up 3 days"},
            {"name": "nextcloud-db", "state": "running", "status": "Up 3 days"},
            {"name": "nextcloud-redis", "state": "running", "status": "Up 3 days"},
        ],
        "editable": True,
        "system": False,
        "icon": False,
        "in_app": False,
    },
]

SYSTEM = {
    "name": "jabba",
    "os": "Debian GNU/Linux 13 (trixie)",
    "kernel": "6.12.48-amd64",
    "duration": 3 * 86400 + 4 * 3600,
    "restart_required": False,
    "last_auto_update": "2026-11-03 06:12",
    "devices": [
        {"name": "macbook", "os": "macOS", "online": True},
        {"name": "iphone", "os": "iOS", "online": True},
    ],
    "app_version": VERSION,
    "power": {"mains": True, "battery": 100, "state": "Full", "shutdown_planned": False},
}

DISKS = [
    {
        "name": "sdb",
        "title": "Disque système",
        "genre": "Disque interne",
        "model": "SSD 128 Go",
        "size": 128 * 10**9,
        "external": False,
        "partitions": [
            {
                "name": "sdb1",
                "size": 512 * 1024**2,
                "type": "vfat",
                "label": None,
                "mount": "/boot/efi",
                "role": "Démarrage",
                "usage": None,
                "technical": True,
            },
            {
                "name": "sdb2",
                "size": 120 * 10**9,
                "type": "ext4",
                "label": None,
                "mount": "/",
                "role": "Système",
                "usage": {"total": 117 * G, "used": 9 * G},
            },
        ],
    },
    {
        "name": "sda",
        "title": "Disque de données",
        "genre": "Disque interne",
        "model": "HDD 1 To",
        "size": 10**12,
        "external": False,
        "partitions": [
            {
                "name": "sda1",
                "size": 10**12,
                "type": "ext4",
                "label": "data",
                "mount": "/srv/data",
                "role": "Données",
                "usage": {"total": 916 * G, "used": 12 * G},
            }
        ],
    },
    {
        "name": "sdc",
        "title": "R2-D2",
        "genre": "Disque externe USB",
        "model": "WDC WD20SDRW",
        "size": 2 * 10**12,
        "external": True,
        "partitions": [
            {
                "name": "sdc1",
                "size": 2 * 10**12,
                "type": "exfat",
                "label": "R2-D2",
                "mount": "/srv/disques/R2-D2",
                "role": "Disque externe",
                "usage": {"total": 1863 * G, "used": 1210 * G},
                "jabba_disk": {
                    "name": "R2-D2",
                    "writable": False,
                    "auto": False,
                    "sleeps": True,
                    "sleep": {
                        "sleeps": True,
                        "trial": False,
                        "refused": None,
                        "asleep": True,
                        "idle_since": time.time() - 2 * 3600,
                        "wakes": [
                            {
                                "t": int(time.time()) - 3 * 3600,
                                "slept": True,
                                "by": ["Jellyfin"],
                                "first": [{"who": "Jellyfin", "at": int(time.time()) - 3 * 3600 - 2, "count": 12}],
                            },
                            {"t": int(time.time()) - 26 * 3600, "slept": True, "by": ["Sauvegarde"]},
                            {"t": int(time.time()) - 30 * 3600, "slept": False, "by": []},
                        ],
                        "listens": [
                            {
                                "t": int(time.time()) - 3 * 3600,
                                "kind": "wake",
                                "seconds": 60,
                                "by": [{"who": "Jellyfin", "count": 214, "folders": ["Films › Film test", "Séries"]}],
                            },
                            {"t": int(time.time()) - 26 * 3600, "kind": "awake", "seconds": 60, "by": []},
                        ],
                        "report": _demo_disk_report(),
                    },
                },
            }
        ],
    },
    {
        "name": "sdd",
        "title": "PHOTOS 2019",
        "genre": "Disque externe USB",
        "model": "Clé USB",
        "size": 64 * 10**9,
        "external": True,
        "partitions": [
            {
                "name": "sdd1",
                "size": 64 * 10**9,
                "type": "exfat",
                "label": "PHOTOS 2019",
                "mount": "/srv/disques/PHOTOS-2019",
                "role": "Disque externe",
                "usage": {"total": 59 * G, "used": 22 * G},
                "jabba_disk": {"name": "PHOTOS 2019", "writable": False, "auto": True},
            }
        ],
    },
    {
        "name": "sde",
        "title": "Time Machine",
        "genre": "Disque externe USB",
        "model": "Disque Mac",
        "size": 500 * 10**9,
        "external": True,
        "partitions": [
            {
                "name": "sde2",
                "size": 500 * 10**9,
                "type": "apfs",
                "label": "Time Machine",
                "mount": None,
                "role": "Non utilisé",
                "usage": None,
                "jabba_disk": None,
                "forgotten": None,
                "unreadable": "APFS (format Mac récent)",
            }
        ],
    },
]

TREE = {
    "/": [
        ("Documents", True, None, True),
        ("Photos", True, None, True),
        ("Films et séries", True, None, False),
        ("R2-D2", True, None, False),
        ("Téléchargements", True, None, False),
        ("Lisez-moi.md", False, 1200, True),
    ],
    "/Documents": [("Atelier", True, None, True), ("Administratif", True, None, True)],
    "/Documents/Atelier": [
        ("Plans CNC", True, None, True),
        ("Photos chantier", True, None, True),
        ("Devis vinaigrier.pdf", False, 220_000, True),
        ("Gabarit tiroir.ai", False, 4_800_000, True),
        ("Liste matériaux.xlsx", False, 36_000, True),
    ],
    "/R2-D2": [("Flim", True, None, False), ("Séries", True, None, False)],
}


def folder_listing(path):
    entries = []
    for name, folder, size, writable in TREE.get(path, []):
        entries.append(
            {
                "name": name,
                "path": (path.rstrip("/") + "/" + name),
                "folder": folder,
                "size": size if size else (340_000_000 if folder else None),
                "modified": "2026-11-02T10:12:00+00:00",
                "type": None,
                "writable": writable,
                "external": not writable,
            }
        )
    read_only = any(path.startswith(prefix) for prefix in ("/Films", "/R2-D2", "/Téléchargements"))
    return {
        "path": path,
        "items": entries,
        "writable": not read_only,
        "nextcloud_link": "https://jabba.exemple.ts.net/apps/files/?dir=" + path,
    }


def search_results(query):
    result = []
    for path, items in TREE.items():
        for name, folder, size, writable in items:
            if query.lower() in name.lower():
                result.append(
                    {
                        "name": name,
                        "path": path.rstrip("/") + "/" + name,
                        "folder": folder,
                        "size": size,
                        "modified": "2026-11-02T10:12:00+00:00",
                        "type": None,
                        "writable": writable,
                        "external": False,
                    }
                )
    return {"items": result, "full": True}


TRASH = [
    {
        "id": "a.d1",
        "name": "Ancien devis.pdf",
        "origin": "/Documents/Atelier",
        "deleted": 1793600000,
        "folder": False,
        "size": 180_000,
        "source": "nextcloud",
    },
    {
        "id": "b.d2",
        "name": "Brouillons",
        "origin": "/Documents",
        "deleted": 1793400000,
        "folder": True,
        "size": 3_400_000,
        "source": "nextcloud",
    },
    {
        "id": "20261101-101010-abc123",
        "name": "film-test.mkv",
        "origin": "/Téléchargements/film-test.mkv",
        "deleted": 1793300000,
        "folder": False,
        "size": 1_400_000_000,
        "source": "disk",
    },
]

ACTIVITY = [
    {
        "t": 1793770000,
        "family": "disk",
        "text": "Nouveau disque : PHOTOS 2019 — Prêt, en lecture seule, visible dans Nextcloud. Jellyfin le voit dans /disques/PHOTOS-2019.",
    },
    {"t": 1793760000, "family": "file", "text": "3 fichiers envoyés dans /Documents/Atelier", "who": "Alex"},
    {"t": 1793750000, "family": "tool", "text": "Mise à jour de Jellyfin : terminé", "who": "Alex"},
    {"t": 1793740000, "family": "admin", "text": "Mot de passe du serveur saisi", "who": "Alex"},
    {"t": 1793700000, "family": "power", "text": "Courant revenu — Le serveur est de nouveau sur secteur (82 %)."},
    {
        "t": 1793699000,
        "family": "power",
        "text": "Coupure de courant — Le serveur tourne sur batterie (97 %). Il s'éteindra proprement sous 15 %.",
    },
    {"t": 1793600000, "family": "app", "text": "Appli Jabba 0.5.0 installée (avant : 0.4.0)"},
]
