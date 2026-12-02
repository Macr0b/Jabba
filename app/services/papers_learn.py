"""Papiers : apprendre de tes documents vérifiés (le mode « Auto » de Paperless-ngx).

Quand tu enregistres un document (il n'est plus « À vérifier »), son expéditeur, son type et ses
étiquettes deviennent des exemples. Pour un nouveau document, Jabba compare ses mots à ceux des exemples
(classement bayésien naïf, comme les filtres anti-pourriel) et propose ce qui ressemble le plus — seulement
avec au moins 2 exemples et une forte certitude ; sinon il ne devine rien. Il n'apprend que pour les
expéditeurs, types et étiquettes en mode « auto ».

Sommaire :
  MIN_EXAMPLES, CONFIDENCE
  words(text)                       : les mots qui comptent (sans accents, 3 lettres et plus, pas les mots vides)
  model(examples)                   : le modèle, à partir de [(mots, {"correspondent", "type", "tags"})]
  predict(model, text, allowed)     : {"correspondent", "type", "tags"} (None / [] si pas assez sûr)
  interne : STOP, _probability, _best
"""

import math
import re
from collections import Counter

from services import papers_match

MIN_EXAMPLES = 2
CONFIDENCE = 0.8
STOP = set(
    "les des une pour par sur dans avec que qui est aux vos votre nos notre son ses leur pas plus ont sont "
    "the and for with this that from you your are was were will have has not page date total montant".split()
)


def words(text):
    found = re.findall(r"[a-z0-9]{3,}", papers_match.plain(text)[:20000])
    return [word for word in found if word not in STOP and not word.isdigit()]


def model(examples):
    """Pour chaque choix (expéditeur, type, étiquette) : combien d'exemples, et ses mots comptés."""
    learned = {
        "documents": len(examples),
        "vocabulary": set(),
        "all": Counter(),
        "correspondent": {},
        "type": {},
        "tags": {},
    }
    for found, labels in examples:
        unique = Counter(set(found))
        learned["vocabulary"].update(unique)
        learned["all"].update(unique)
        for key in ("correspondent", "type"):
            if labels.get(key):
                entry = learned[key].setdefault(labels[key], {"count": 0, "words": Counter()})
                entry["count"] += 1
                entry["words"].update(unique)
        for tag in labels.get("tags", []):
            entry = learned["tags"].setdefault(tag, {"count": 0, "words": Counter()})
            entry["count"] += 1
            entry["words"].update(unique)
    return learned


def _probability(learned, key, label, found):
    """Probabilité que ce document ait ce choix : ses exemples contre tous les autres (lissage de Laplace)."""
    entry = learned[key][label]
    others = learned["documents"] - entry["count"]
    if entry["count"] < MIN_EXAMPLES or others <= 0:
        return 0.0
    size = len(learned["vocabulary"]) or 1
    rest = learned["all"] - entry["words"]
    with_total, rest_total = sum(entry["words"].values()), sum(rest.values())
    yes = math.log(entry["count"] / learned["documents"])
    yes += sum(math.log((entry["words"][word] + 1) / (with_total + size)) for word in found)
    no = math.log(others / learned["documents"])
    no += sum(math.log((rest[word] + 1) / (rest_total + size)) for word in found)
    return 1 / (1 + math.exp(min(700, no - yes)))


def _best(learned, key, found, allowed):
    """Le choix le plus probable, s'il est sûr (et nettement devant le deuxième)."""
    ranked = sorted(
        ((_probability(learned, key, label, found), label) for label in learned[key] if label in allowed), reverse=True
    )
    if not ranked or ranked[0][0] < CONFIDENCE or (len(ranked) > 1 and ranked[1][0] >= CONFIDENCE):
        return None
    return ranked[0][1]


def predict(learned, text, allowed):
    """`allowed` : {"correspondents": ids, "types": ids, "tags": ids} en mode « auto »."""
    found = [word for word in set(words(text)) if word in learned["vocabulary"]]
    if not found or learned["documents"] < MIN_EXAMPLES:
        return {"correspondent": None, "type": None, "tags": []}
    tags = [
        tag
        for tag in learned["tags"]
        if tag in allowed["tags"] and _probability(learned, "tags", tag, found) >= CONFIDENCE
    ]
    return {
        "correspondent": _best(learned, "correspondent", found, allowed["correspondents"]),
        "type": _best(learned, "type", found, allowed["types"]),
        "tags": tags,
    }
