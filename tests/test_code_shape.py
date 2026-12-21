"""Le découpage et la propreté du code, vérifiés à chaque essai (en plus de tests/test_standards.py) :
- un fichier = une responsabilité : pas de fichier trop long (Python, interface) ;
- des fonctions courtes : 50 lignes en Python (test_standards.py), 80 dans l'interface (le HTML y prend de la place) ;
- pas de code recopié : un bloc de 8 lignes identiques à deux endroits doit devenir une fonction partagée ;
- pas d'export inutile dans l'interface (exporté mais utilisé nulle part ailleurs : code mort ou export de trop).
La complexité des fonctions Python (trop de chemins) est vérifiée par ruff (C901, ruff.toml).

Les quelques fichiers et fonctions déjà trop longs sont listés dans DEBT avec leur taille d'aujourd'hui : ils ne
peuvent que maigrir. Une fois redécoupé sous la limite, on les retire de la liste (le test le demande).

Sommaire :
  measure_interface()   : les mesures de tests/js_tools/shape.cjs
  code_lines(path)      : les lignes qui comptent pour repérer du code recopié
  test_*                : les règles
"""

import collections
import glob
import json
import os
import re
import subprocess

from conftest import ROOT

APP = os.path.join(ROOT, "app")
JS = os.path.join(APP, "static", "js")
PY_FILE_MAX = 600
JS_FILE_MAX = 500
JS_FUNCTION_MAX = 80
REPEAT_LINES = 8

# À redécouper (décembre 2026) : la taille d'aujourd'hui, qui ne doit pas grandir.
DEBT = {
    "services/papers.py": 693,
    "services/workshop_stock.py": 604,
    "components/player.js › openPlayer": 399,
    "pages/admins.js › pages.utilisateurs": 237,
    "components/cloud_sharing.js › bindSharing": 217,
    "pages/files.js › pages.fichiers": 195,
    "components/cloud_accounts.js › bindAccounts": 189,
    "pages/backups.js › pages.sauvegardes": 159,
    "pages/cloud.js › pages.nuage": 156,
    "pages/guests_admin.js › pages.invites": 129,
    "pages/disks.js › pages.disques": 126,
    "components/player.js › from": 113,
    "pages/system.js › appUpdateCard": 106,
    "pages/trash.js › pages.corbeille": 99,
    "components/domain_card.js › bindDomain": 99,
    "pages/workshop_item.js › bindItem": 94,
    "pages/workshop_item.js › itemHtml": 90,
    "pages/tools.js › pages.outils": 88,
    "pages/workshop.js › bindMachine": 87,
    "components/domain_card.js › render": 86,
    "components/second_factor.js › secondFactorCard": 84,
}


def measure_interface():
    result = subprocess.run(
        ["node", os.path.join(ROOT, "tests", "js_tools", "shape.cjs"), JS], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def code_lines(path):
    """Les lignes non vides, sans les commentaires, les imports ni les lignes qui ne font que fermer."""
    kept = []
    for number, line in enumerate(open(path), start=1):
        text = line.strip()
        if text and not re.match(r'^(#|//|\*|"""|import |from |[)\]}]+[,;]?$)', text):
            kept.append((number, text))
    return kept


def _check(sizes, limit):
    """`sizes` : {nom: lignes}. Renvoie les écarts : trop long hors liste, dette qui grandit, dette soldée."""
    gaps = []
    for name, lines in sizes.items():
        allowed = DEBT.get(name)
        if allowed is None and lines > limit:
            gaps.append(f"{name} : {lines} lignes (au plus {limit}) : redécoupe")
        elif allowed is not None and lines > allowed:
            gaps.append(f"{name} : {lines} lignes, plus qu'avant ({allowed}) : la dette ne doit pas grandir")
        elif allowed is not None and lines <= limit:
            gaps.append(f"{name} : redécoupé ({lines} lignes) : retire-le de DEBT")
    return gaps


def test_python_files_stay_short():
    sizes = {}
    for path in glob.glob(os.path.join(APP, "**", "*.py"), recursive=True):
        if "__pycache__" not in path:
            sizes[os.path.relpath(path, APP)] = sum(1 for _ in open(path))
    assert not (gaps := _check(sizes, PY_FILE_MAX)), "\n".join(gaps)


def test_interface_files_and_functions_stay_short():
    report = measure_interface()
    files = {entry["file"]: entry["lines"] for entry in report["files"]}
    assert not (gaps := _check(files, JS_FILE_MAX)), "\n".join(gaps)
    functions = {}
    for entry in report["files"]:
        for function in entry["functions"]:
            key = f"{entry['file']} › {function['name']}"
            functions[key] = max(functions.get(key, 0), function["lines"])
    assert not (gaps := _check(functions, JS_FUNCTION_MAX)), "\n".join(gaps)


def test_every_debt_still_exists():
    """Un nom de DEBT qui ne correspond plus à rien (fichier renommé…) : à mettre à jour."""
    report = measure_interface()
    known = {f"{entry['file']} › {function['name']}" for entry in report["files"] for function in entry["functions"]}
    python = {os.path.relpath(path, APP) for path in glob.glob(os.path.join(APP, "**", "*.py"), recursive=True)}
    assert not [name for name in DEBT if name not in known and name not in python]


def test_no_interface_export_unused_elsewhere():
    assert not (unused := measure_interface()["unused_exports"]), "\n".join(unused)


def test_no_copied_code():
    sources = [
        path
        for path in glob.glob(os.path.join(APP, "**", "*.py"), recursive=True)
        + glob.glob(os.path.join(JS, "**", "*.js"), recursive=True)
        if "__pycache__" not in path and os.sep + "vendor" + os.sep not in path and "demo_data" not in path
    ]
    seen = collections.defaultdict(list)
    for path in sources:
        lines = code_lines(path)
        for start in range(len(lines) - REPEAT_LINES + 1):
            block = "\n".join(text for _, text in lines[start : start + REPEAT_LINES])
            seen[block].append(f"{os.path.relpath(path, APP)}:{lines[start][0]}")
    copies = sorted({" = ".join(places) for places in seen.values() if len(places) > 1})
    assert not copies, "Code recopié (à mettre dans une fonction partagée) :\n" + "\n".join(copies)


def test_the_checks_see_the_gaps():
    """Les règles elles-mêmes : trop long, dette qui grandit, dette soldée."""
    DEBT["exemple.js › f"] = 100
    try:
        gaps = _check({"neuf.js › g": 81, "exemple.js › f": 101}, JS_FUNCTION_MAX)
        assert any("neuf.js › g : 81" in gap for gap in gaps) and any("plus qu'avant" in gap for gap in gaps)
        assert any("retire-le" in gap for gap in _check({"exemple.js › f": 60}, JS_FUNCTION_MAX))
    finally:
        del DEBT["exemple.js › f"]


# Marques et produits du commerce : jamais dans les notes de version ni dans les commentaires du code (des mots
# génériques à la place : « téléphone », « ordinateur », « navigateur »…). Les textes de l'appli peuvent nommer un
# système quand l'usager en a besoin pour agir (le nom du navigateur où toucher « Partager », par exemple).
BRANDS = (
    "iPhone iPad iOS macOS Mac Safari Chrome Android Windows Apple Google Microsoft Dropbox iCloud Netflix Synology "
    "Adobe Visualping WhatsApp Gmail Outlook Plex Ugreen Samsung Lenovo Freebox Authenticator"
).split() + ["Face ID", "Touch ID"]
BRAND = re.compile(r"(?<![\w/.-])(" + "|".join(map(re.escape, BRANDS)) + r")(?![\w])")


def _comments(path):
    """Les commentaires d'un fichier : # (Python, shell), // et /* */ (interface), et les docstrings Python."""
    text = open(path).read()
    if path.endswith(".py"):
        import ast
        import io
        import tokenize

        found = [
            tok.string for tok in tokenize.generate_tokens(io.StringIO(text).readline) if tok.type == tokenize.COMMENT
        ]
        found += [
            ast.get_docstring(node) or ""
            for node in ast.walk(ast.parse(text))
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        return found
    if path.endswith(".sh"):
        return re.findall(r"(?:^|\s)#.*", text, re.M)
    return re.findall(r"^\s*//.*|/\*[\s\S]*?\*/", text, re.M)


def test_no_brand_in_notes_or_comments():
    found = []
    for change in [c for version in json.load(open(os.path.join(APP, "versions.json"))) for c in version["changes"]]:
        found += [f"versions.json : {m}" for m in BRAND.findall(change["text"])]
    paths = (
        glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True)
        + glob.glob(os.path.join(JS, "**", "*.js"), recursive=True)
        + glob.glob(os.path.join(APP, "static", "css", "*.css"))
        + glob.glob(os.path.join(APP, "host", "scripts", "*.sh"))
        + [os.path.join(ROOT, "installer.sh")]
    )
    for path in paths:
        if "__pycache__" in path or os.sep + "vendor" + os.sep in path or "node_modules" in path:
            continue
        for comment in _comments(path):
            found += [f"{os.path.relpath(path, ROOT)} : {m}" for m in BRAND.findall(comment)]
    assert not found, "Marques à remplacer par un mot générique :\n" + "\n".join(sorted(set(found)))
