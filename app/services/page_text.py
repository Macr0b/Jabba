"""Le texte qu'on voit sur une page web, ligne par ligne (pour la veille des pages).

Comme le « texte seulement » de changedetection.io : sans scripts, styles, menus cachés ni code, une ligne
par bloc (paragraphe, titre, ligne de tableau…), espaces resserrés. On peut ne garder qu'un morceau de la
page avec un sélecteur CSS simple : « main », « .prix », « #annonce », « div.fiche h2 » (balise, classe,
identifiant, l'un dans l'autre) — plusieurs morceaux séparés par des virgules.

Sommaire :
  lines(html, selector="")   : les lignes de texte (ValueError si le sélecteur est mal écrit ou ne trouve rien)
  check_selector(selector)   : le sélecteur vérifié (ValueError sinon)
  interne : Node, _Tree, _parse_selector, _matches, _select, _text, _lines
"""

import re
from html.parser import HTMLParser

HIDDEN = {"script", "style", "noscript", "template", "svg", "head", "iframe", "canvas", "button", "select"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
BLOCKS = {
    "p", "div", "section", "article", "main", "header", "footer", "aside", "nav", "li", "ul", "ol", "dl", "dt",
    "dd", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "form", "fieldset", "figure",
    "figcaption", "address", "details", "summary", "br", "hr", "td", "th", "caption", "label", "option",
}  # fmt: skip
SIMPLE = re.compile(r"^([a-z][a-z0-9-]*)?((?:[.#][A-Za-z0-9_-]+)*)$")
MAX_LINES = 5000


class Node:
    __slots__ = ("tag", "classes", "id", "children", "parent", "hidden")

    def __init__(self, tag, attrs, parent):
        attrs = dict(attrs)
        self.tag, self.parent, self.children = tag, parent, []
        self.classes = set((attrs.get("class") or "").split())
        self.id = attrs.get("id") or ""
        self.hidden = tag in HIDDEN or "hidden" in attrs or (attrs.get("aria-hidden") == "true")


class _Tree(HTMLParser):
    """L'arbre de la page, assez pour choisir un morceau et lire son texte (HTML mal fermé toléré)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document", [], None)
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root and node.tag != tag:  # balise oubliée : on remonte jusqu'à la bonne
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


def _parse_selector(selector):
    """« div.fiche h2, #prix » → [[(tag, classes, id), …], …] ; ValueError si ce n'est pas un sélecteur simple."""
    groups = []
    for group in selector.split(","):
        steps = []
        for part in group.split():
            found = SIMPLE.match(part)
            if not found or not part:
                raise ValueError(f"« {part} » : écris une balise, .classe ou #identifiant (ex. « main », « .prix »).")
            names = re.findall(r"([.#])([A-Za-z0-9_-]+)", found[2])
            ids = [name for mark, name in names if mark == "#"]
            steps.append((found[1] or "", {name for mark, name in names if mark == "."}, ids[0] if ids else ""))
        if steps:
            groups.append(steps)
    if not groups:
        raise ValueError("Sélecteur vide.")
    return groups


def check_selector(selector):
    selector = " ".join(str(selector or "").split())[:200]
    if selector:
        _parse_selector(selector)
    return selector


def _matches(node, step):
    tag, classes, ident = step
    return (not tag or node.tag == tag) and classes <= node.classes and (not ident or node.id == ident)


def _select(root, steps):
    """Les nœuds qui vont avec la suite d'étapes (chacune dans la précédente, à n'importe quelle profondeur),
    dans l'ordre de la page ; un nœud trouvé n'est pas fouillé plus bas (son texte contient déjà le reste)."""
    found, seen = [], set()

    def walk(node, index):
        for child in node.children:
            if not isinstance(child, Node) or (id(child), index) in seen:
                continue
            seen.add((id(child), index))
            if _matches(child, steps[index]):
                if index == len(steps) - 1:
                    found.append(child)
                    continue
                walk(child, index + 1)
            walk(child, index)

    walk(root, 0)
    return found


def _text(node, out):
    """Le texte visible, avec un saut de ligne autour de chaque bloc."""
    if node.hidden:
        return
    if node.tag in BLOCKS:
        out.append("\n")
    for child in node.children:
        if isinstance(child, Node):
            _text(child, out)
        else:
            out.append(child)
    if node.tag in BLOCKS:
        out.append("\n")


def lines(html, selector=""):
    try:
        return _lines(html, selector)
    except RecursionError:
        raise ValueError("page trop imbriquée pour être lue") from None


def _lines(html, selector):
    tree = _Tree()
    tree.feed(html or "")
    tree.close()
    nodes = [tree.root]
    if selector:
        nodes = []
        for steps in _parse_selector(selector):
            known = {id(node) for node in nodes}
            nodes += [node for node in _select(tree.root, steps) if id(node) not in known]
        if not nodes:
            raise ValueError(f"rien ne correspond à « {selector} » sur la page")
    out = []
    for node in nodes:
        _text(node, out)
        out.append("\n")
    result = [" ".join(line.split()) for line in "".join(out).split("\n")]
    return [line for line in result if line][:MAX_LINES]
