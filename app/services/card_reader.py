"""Lire une carte grise ou une carte d'identité (texte reconnu par Papiers) pour remplir les réglages des notes de
frais et des frais kilométriques. Rien n'est enregistré ici : l'écran remplit le formulaire, on vérifie, on garde.

- La carte grise (certificat d'immatriculation) : chaque case a son code imprimé à côté. A = immatriculation,
  D.1 = marque, D.3 = modèle, P.3 = énergie (« EL » : 100 % électrique), P.6 = puissance fiscale (en CV).
- La carte d'identité (ou le passeport) : la bande du bas, faite pour les machines (« MRZ » : des lignes de
  lettres et de « < »), donne le nom et les prénoms sans erreur de lecture ; sinon les mentions « Nom » et
  « Prénom(s) » du recto. Le numéro du document n'est jamais repris.

Sommaire :
  PLATE, PLATE_OLD
  vehicle(text)   : {plate, brand, model, power, electric} (ce qui a été trouvé ; le reste vide)
  identity(text)  : {last_name, first_names, name} ; name = « NOM Prénom », comme sur la fiche
  interne : _code, _mrz_lines, _mrz_names, _label_names, _clean_name
"""

import re

PLATE = re.compile(r"\b([A-Z]{2})[\s-]?(\d{3})[\s-]?([A-Z]{2})\b")  # depuis 2009 : AB-123-CD
PLATE_OLD = re.compile(r"\b(\d{1,4})\s?([A-Z]{1,3})\s?(\d{2}|2A|2B)\b")  # avant : 1234 AB 67
ENERGY_ELECTRIC = {"EL"}  # P.3 : EL = électricité seule (les hybrides n'ont pas la majoration)


def _code(text, code, pattern):
    """La valeur imprimée après le code d'une case (« P.6 5 », « D.1 : PEUGEOT »), sur la même ligne."""
    spaced = re.escape(code).replace(r"\.", r"\s?[.,]?\s?")
    found = re.search(rf"(?:^|\s|\(){spaced}\)?\s*[:.]?\s*{pattern}", text, re.MULTILINE)
    return found.group(1).strip() if found else ""


def vehicle(text):
    text = text or ""
    upper = text.upper()
    plate = ""
    found = PLATE.search(_code(upper, "A", r"([A-Z0-9 -]{6,12})") or "") or PLATE.search(upper)
    if found:
        plate = "-".join(found.groups())
    elif found := PLATE_OLD.search(_code(upper, "A", r"([A-Z0-9 ]{5,12})") or ""):
        plate = " ".join(found.groups())
    power = _code(upper, "P.6", r"(\d{1,2})\b")
    energy = _code(upper, "P.3", r"([A-Z]{2})\b")
    return {
        "plate": plate,
        # jusqu'à la fin de la ligne, ou jusqu'au code de case suivant (un mot à part : « D.2 », « E »…)
        "brand": _code(upper, "D.1", r"([A-Z][A-Z0-9 -]{1,30}?)\s*(?=$|\s(?:D\.\s?\d)\b)"),
        "model": _code(upper, "D.3", r"([A-Z0-9][A-Z0-9 .-]{0,30}?)\s*(?=$|\s(?:D\.\s?\d|E|F\.\s?\d|J\.\s?\d)\b)"),
        "power": int(power) if power and 1 <= int(power) <= 99 else None,
        "electric": energy in ENERGY_ELECTRIC if energy else None,
    }


# ---------------------------------------------------------------- la carte d'identité
def _mrz_lines(text):
    lines = []
    for line in (text or "").upper().splitlines():
        line = re.sub(r"\s", "", line.replace("«", "<"))  # la lecture prend parfois « < » pour « « »
        if len(line) >= 28 and re.fullmatch(r"[A-Z0-9<]+", line) and "<" in line:
            lines.append(line)
    return lines


def _clean_name(value):
    return " ".join(part for part in re.split(r"[<\s]+", value) if part)


def _mrz_names(lines):
    """Passeport et carte de 2021 : « NOM<<PRENOM<SECOND » ; ancienne carte : nom en ligne 1, prénoms en ligne 2."""
    for index, line in enumerate(lines):
        if line.startswith("P<") and len(line) >= 44:  # passeport : P<FRA puis NOM<<PRENOMS
            last, _, first = line[5:].partition("<<")
            return _clean_name(last), _clean_name(first)
        if line.startswith("IDFRA") and len(line) in range(34, 38) and index + 1 < len(lines):  # avant 2021
            last = _clean_name(line[5:30])
            first = _clean_name(lines[index + 1][13:27].split("<<")[0])
            return last, first
    for line in lines:  # carte de 2021 : la 3e ligne est « NOM<<PRENOMS »
        if "<<" in line and not re.search(r"\d", line):
            last, _, first = line.partition("<<")
            if last.strip("<") and first.strip("<"):
                return _clean_name(last), _clean_name(first)
    return "", ""


def _label_names(text):
    """Le recto : « Nom : MARTIN », « Prénom(s) : Jeanne, Marie » (la ligne suivante si la valeur est dessous)."""
    lines = [line.strip() for line in (text or "").splitlines()]

    def after(pattern):
        for index, line in enumerate(lines):
            found = re.match(rf"^(?:{pattern})(?:\(s\))?(?=$|[\s:/])(.*)$", line, re.IGNORECASE)
            if not found:
                continue
            value = re.split(r"[:/]", found.group(1))[-1]  # ce qui suit le dernier « : » ou « / »
            value = re.sub(r"^\s*(?:surname|given names?|name)\s*$", "", value, flags=re.IGNORECASE).strip()
            return value or (lines[index + 1] if index + 1 < len(lines) else "")
        return ""

    return after(r"nom(?! d'usage)|surname"), after(r"pr[ée]noms?|given names?")


def identity(text):
    last, first = _mrz_names(_mrz_lines(text))
    if not last:
        last, first = _label_names(text)
    last = last.upper().strip()
    first = " ".join(part.capitalize() for part in re.split(r"[\s,]+", first.strip()) if part)
    first_name = first.split(" ")[0] if first else ""
    return {"last_name": last, "first_names": first, "name": " ".join(part for part in (last, first_name) if part)}
