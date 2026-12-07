"""Papiers : les documents qui ressemblent à celui-ci (comme « Documents similaires » de Paperless-ngx) : mêmes
mots peu courants (TF-IDF, cosinus), un petit bonus pour le même expéditeur et le même type. Rien n'est
appris ni gardé sur le disque ; les mots de chaque document sont gardés en mémoire tant que son texte ne
change pas.

Sommaire :
  LIMIT, MIN_SCORE
  similar(id, viewer)   : jusqu'à 6 documents semblables [{id, title, asn, date, score}], du plus proche
  interne : _cache, _counts, _vectors
"""

import math
from collections import Counter

from services import papers, papers_access, papers_learn

LIMIT, MIN_SCORE = 6, 0.12
_cache = {}  # id -> (empreinte, mots comptés)


def _counts(document):
    key = (document.get("sha256"), document.get("status"))
    cached = _cache.get(document["id"])
    if cached and cached[0] == key:
        return cached[1]
    counts = Counter(papers_learn.words(f"{document['title']} {papers._text(document['id'])}"))
    _cache[document["id"]] = (key, counts)
    return counts


def _vectors(documents):
    counts = {document["id"]: _counts(document) for document in documents}
    seen_in = Counter(word for words in counts.values() for word in words)
    total = len(documents)
    vectors = {}
    for document_id, words in counts.items():
        vector = {word: (1 + math.log(n)) * math.log((1 + total) / (1 + seen_in[word])) for word, n in words.items()}
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1
        vectors[document_id] = {word: value / norm for word, value in vector.items()}
    return vectors


def similar(document_id, viewer=None):
    state = papers._read()
    documents = [
        d for d in state["documents"] if d["status"] == "ready" and (viewer is None or papers_access.can_see(d, viewer))
    ]
    target = next((d for d in documents if d["id"] == document_id), None)
    if target is None:
        return []
    vectors = _vectors(documents)
    mine = vectors[document_id]
    found = []
    for other in documents:
        if other["id"] == document_id:
            continue
        theirs = vectors[other["id"]]
        score = sum(value * theirs.get(word, 0) for word, value in mine.items())
        score += 0.08 * (bool(other.get("correspondent")) and other.get("correspondent") == target.get("correspondent"))
        score += 0.04 * (bool(other.get("type")) and other.get("type") == target.get("type"))
        if score >= MIN_SCORE:
            found.append({key: other[key] for key in ("id", "title", "asn", "date")} | {"score": round(score, 3)})
    return sorted(found, key=lambda item: -item["score"])[:LIMIT]
