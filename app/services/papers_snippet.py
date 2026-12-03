"""Le passage du document où sont les mots cherchés, mots surlignés (comme Paperless).

Sous chaque résultat, on voit pourquoi il est là : quelques mots avant et après, les mots trouvés
en surbrillance. Accents et majuscules ne comptent pas (« echeance » trouve « Échéance »).

Sommaire :
  snippet(text, words, width) : [[morceau, surligné ?], …] autour du premier mot trouvé ; [] si aucun
  interne : _flat, _window
"""

from services import papers_match

MAX_HITS = 30


def _flat(text):
    """Le texte sans accents ni majuscules, et pour chaque lettre, sa place dans le texte d'origine."""
    flat, origin = [], []
    for index, char in enumerate(text):
        for letter in papers_match.plain(char):
            flat.append(letter)
            origin.append(index)
    return "".join(flat), origin


def _window(text, first, width):
    """Début et fin du passage, calés sur des espaces (pas de mot coupé)."""
    start = max(0, first - width)
    if start:
        space = text.find(" ", start)
        start = space + 1 if 0 <= space < first else start
    end = min(len(text), first + width * 2)
    if end < len(text):
        space = text.rfind(" ", first, end)
        end = space if space > first else end
    return start, end


def snippet(text, words, width=70):
    text = " ".join(str(text or "").split())
    flat, origin = _flat(text)
    hits = []
    for word in words:
        position = flat.find(word) if word else -1
        while position != -1 and len(hits) < MAX_HITS:
            hits.append((origin[position], origin[position + len(word) - 1] + 1))
            position = flat.find(word, position + len(word))
    if not hits:
        return []
    hits.sort()
    start, end = _window(text, hits[0][0], width)
    parts, cursor = [["…" if start else "", False]], start
    for begin, finish in hits:
        if begin < cursor or finish > end:
            continue
        parts += [[text[cursor:begin], False], [text[begin:finish], True]]
        cursor = finish
    parts.append([text[cursor:end] + ("…" if end < len(text) else ""), False])
    return [part for part in parts if part[0]]
