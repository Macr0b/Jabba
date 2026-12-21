"""Papiers : retrouver un document par n'importe quel mot (titre, texte lu, note, numéro d'archive, expéditeur,
type, étiquettes), avec des filtres, du plus récent au plus ancien ; le passage trouvé est surligné.

Sommaire :
  overview(query, filters, viewer) : documents (filtrés, du plus récent), expéditeurs, types, étiquettes, réglages
  interne : _search_text
"""

from services import papers, papers_access, papers_match, papers_paths, papers_snippet


def _search_text(document, names, text=None):
    text = papers._text(document["id"]) if text is None else text
    parts = [document["title"], document["note"], str(document["asn"]), document["name"], text]
    parts += [names.get(document["correspondent"], ""), names.get(document["type"], "")]
    parts += [names.get(tag, "") for tag in document["tags"]]
    return papers_match.plain(" ".join(parts))


def overview(query="", filters=None, viewer=None):
    """Les documents qui contiennent tous les mots cherchés (titre, texte, expéditeur…), du plus récent.
    `viewer` : seulement ceux que ce compte voit (papers_access)."""
    filters = filters or {}
    state = papers._read()
    if viewer is not None:
        state["documents"] = [d for d in state["documents"] if papers_access.can_see(d, viewer)]
    names = {entry["id"]: entry["name"] for kind in papers.ENTITY_KINDS for entry in state[kind]}
    words = papers_match.plain(query).split()
    documents = []
    for document in state["documents"]:
        if any(document.get(key) != value for key, value in filters.items() if key in ("correspondent", "type")):
            continue
        if filters.get("tag") and filters["tag"] not in document["tags"]:
            continue
        if filters.get("inbox") and not document["inbox"]:
            continue
        text = papers._text(document["id"]) if words else ""
        if words and not all(word in _search_text(document, names, text) for word in words):
            continue
        # Le passage où sont les mots, surlignés (papers_snippet), pour voir d'un coup d'œil pourquoi.
        documents.append({**document, "snippet": papers_snippet.snippet(text, words)} if words else document)
    documents.sort(key=lambda d: (d["date"] or "", d["added"]), reverse=True)
    counts = {"all": len(state["documents"]), "inbox": sum(1 for d in state["documents"] if d["inbox"])}
    entities = {kind: state[kind] for kind in papers.LIST_KINDS}
    return {
        "root": state.get("root", ""),
        "ready": bool(papers._root_real(state)),
        "documents": documents,
        "counts": counts,
        "path_template": state.get("path_template") or papers_paths.DEFAULT,
        **entities,
    }
