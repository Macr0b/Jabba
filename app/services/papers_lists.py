"""Papiers : les listes qui servent à ranger les documents — expéditeurs, types, étiquettes (devinés dans le texte
par services/papers_match.py), champs à toi, règles et vues (vérifiés par services/papers_rules.py).

Tout est rangé dans papiers.json avec les documents (services/papers.py garde le fichier et son verrou).
Supprimer un expéditeur, un type, une étiquette ou un champ l'enlève aussi des documents qui l'avaient.

Sommaire :
  MODES, CLEANERS
  add(kind, fields)                 : un élément de plus dans une liste (ValueError si le nom existe déjà)
  update(kind, entry_id, fields)    : le modifier
  delete(kind, entry_id)            : le retirer, et des documents
  interne : _entity_fields, _clean
"""

from services import papers, papers_match, papers_rules, workshop

MODES = ("auto", "any", "all", "exact", "none")
CLEANERS = {"fields": papers_rules.clean_field, "rules": papers_rules.clean_rule, "views": papers_rules.clean_view}


def _entity_fields(kind, fields, current=None):
    result = {}
    if current is None or "name" in fields:
        result["name"] = workshop._text(fields.get("name"), "name", required=True)
    if current is None or "match" in fields:
        result["match"] = workshop._text(fields.get("match"), "title")
    if current is None or "mode" in fields:
        mode = fields.get("mode") or "auto"
        if mode not in MODES:
            raise ValueError("Mode inconnu.")
        result["mode"] = mode
    if kind == "tags" and (current is None or "color" in fields):
        color = fields.get("color") or "grey"
        if color not in ("green", "blue", "orange", "purple", "red", "yellow", "grey"):
            raise ValueError("Couleur inconnue.")
        result["color"] = color
    return result


def _clean(kind, fields, current=None):
    if kind not in papers.LIST_KINDS:
        raise ValueError("Liste inconnue.")
    if kind in CLEANERS:  # champ, règle, vue : remplacés en entier
        return CLEANERS[kind]({**(current or {}), **fields})
    return _entity_fields(kind, fields, current)


def add(kind, fields):
    with papers._lock:
        state = papers._read()
        entry = {"id": workshop._new_id(), **_clean(kind, fields)}
        if any(e["name"].lower() == entry["name"].lower() for e in state[kind]):
            raise ValueError(f"« {entry['name']} » existe déjà.")
        state[kind].append(entry)
        if kind in papers.ENTITY_KINDS or kind == "fields":  # les règles et les vues gardent leur ordre
            state[kind].sort(key=lambda e: papers_match.plain(e["name"]))
        papers._write(state)
    return entry


def update(kind, entry_id, fields):
    with papers._lock:
        state = papers._read()
        entry = workshop._find(state.get(kind, []), entry_id, "élément")
        entry.update(_clean(kind, fields, entry))
        papers._write(state)
    return entry


def delete(kind, entry_id):
    if kind not in papers.LIST_KINDS:
        raise ValueError("Liste inconnue.")
    with papers._lock:
        state = papers._read()
        workshop._find(state[kind], entry_id, "élément")
        state[kind] = [e for e in state[kind] if e["id"] != entry_id]
        key = {"correspondents": "correspondent", "types": "type"}.get(kind)
        for document in state["documents"]:
            if key and document[key] == entry_id:
                document[key] = None
            if kind == "tags" and entry_id in document["tags"]:
                document["tags"].remove(entry_id)
            if kind == "fields":
                document.get("fields", {}).pop(entry_id, None)
        papers._write(state)
