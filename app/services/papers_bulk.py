"""Papiers : modifier plusieurs documents d'un coup (le « bulk edit » de Paperless-ngx, la barre d'actions
d'une messagerie) : ajouter ou retirer une étiquette, changer l'expéditeur ou le type, marquer vérifié, supprimer.

Sommaire :
  ACTIONS, MAX_DOCUMENTS
  apply(ids, action, value)   : le nombre de documents changés (ValueError si l'action ou le choix est inconnu)
  interne : _ids, _change
"""

from services import papers, workshop

ACTIONS = ("add_tag", "remove_tag", "correspondent", "type", "checked", "delete")
MAX_DOCUMENTS = 1000


def _ids(ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_DOCUMENTS or not all(isinstance(i, str) for i in ids):
        raise ValueError(f"Choisis de 1 à {MAX_DOCUMENTS} documents.")
    return list(dict.fromkeys(ids))


def _change(document, action, value):
    if action == "add_tag" and value not in document["tags"]:
        document["tags"].append(value)
    elif action == "remove_tag" and value in document["tags"]:
        document["tags"].remove(value)
    elif action in ("correspondent", "type"):
        document[action] = value or None
    elif action == "checked":
        document["inbox"] = False


def apply(ids, action, value=None):
    ids = _ids(ids)
    if action not in ACTIONS:
        raise ValueError("Action inconnue.")
    if action == "delete":  # chacun à la corbeille, comme d'habitude ; tous vérifiés avant d'en toucher un
        for document_id in ids:
            papers.document(document_id)
        for document_id in ids:
            papers.delete(document_id)
        return len(ids)
    with papers._lock:
        state = papers._read()
        kind = {"add_tag": "tags", "remove_tag": "tags", "correspondent": "correspondents", "type": "types"}.get(action)
        if kind and (value or action in ("add_tag", "remove_tag")) and value not in {e["id"] for e in state[kind]}:
            raise ValueError("Choix inconnu.")
        documents = [workshop._find(state["documents"], document_id, "document") for document_id in ids]
        for document in documents:
            _change(document, action, value)
        papers._write(state)
    if action in ("correspondent", "type"):  # le fichier suit, si le modèle de rangement s'en sert
        for document_id in ids:
            papers._file_away(document_id)
    return len(documents)
