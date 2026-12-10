"""Les notes d'une version, rangées par catégorie, telles que publiées sur GitHub (et lues dans Système
quand une mise à jour attend). Lancé par .github/workflows/release.yml : python3 release_notes.py versions.json 0.20.8 (rien si la
version n'y est pas). Les notes des versions déjà publiées suivent aussi ce fichier, à chaque publication.

Sommaire :
  KINDS : les catégories, dans l'ordre d'affichage (les mêmes que dans pages/system.js)
  notes(entry) : le texte Markdown des notes d'une entrée de versions.json
"""

import json
import sys

KINDS = (
    ("new", "✨ Nouveautés"),
    ("improved", "👍 Améliorations"),
    ("fixed", "🐛 Corrections"),
    ("security", "🔒 Sécurité"),
    ("internal", "🔧 Sous le capot"),
)


def notes(entry):
    changes = [{"type": "new", "text": item} if isinstance(item, str) else item for item in entry["changes"]]
    blocks = []
    for kind, label in KINDS:
        lines = [f"- {item['text']}" for item in changes if item["type"] == kind]
        if lines:
            blocks.append(f"### {label}\n" + "\n".join(lines))
    return "\n\n".join(blocks)


if __name__ == "__main__":
    path, version = sys.argv[1], sys.argv[2]
    with open(path) as file:
        found = [entry for entry in json.load(file) if entry["version"] == version]
    print(notes(found[0]) if found else "")
