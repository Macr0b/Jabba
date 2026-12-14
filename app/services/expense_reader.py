"""Notes de frais : deviner, dans le texte d'une facture, ce qu'il faut recopier sur la fiche.

Le texte vient de Papiers (services/papers_ocr.py : le texte du PDF, ou la lecture d'une photo). On en
tire le vendeur, le numéro de facture, la date, les articles (désignation, quantité, HT, taux, TVA) et
les totaux. Aucune liste de magasins : tout se lit à la forme de la facture, pour qu'une facture d'un
vendeur jamais vu marche aussi.

Les articles, dans l'ordre de confiance :
  1. les lignes du tableau (une désignation suivie de nombres), avec le HT et la TVA écrits sous l'article
     quand la facture les donne (« Montant TVA : 3,63 € Montant HT : 18,17 € ») ;
  2. sinon, le récapitulatif par taux de TVA (« 20 %   49,97 €   10,00 € ») : une ligne par taux.
Les articles retenus doivent retomber sur le total de la facture ; sinon, c'est le récapitulatif qui
gagne (on préfère une ligne juste à trois lignes fausses). « checked » dit si tout retombe juste.

Sommaire :
  parse(text)               : {"vendor", "number", "date", "lines", "total_ht", "total_tva", "total_ttc", "checked"}
  amount(text)              : « 1 234,56 € » → 1234.56 (None si ce n'est pas un montant)
  merge_lines(lines)        : les articles identiques fusionnés (quantités et montants additionnés)
  line_sum(lines)           : (HT, TVA) des articles, arrondis au centime
  interne : AMOUNT, PERCENT, DATE_PATTERNS, _plain, _cells, _date, _first_date, _find_date, _find_number, _find_vendor,
            _clean_name, _rate_summary, _summary_from_totals, _total_ttc, _header, _tokens, _items, _row, _row_ht, _row_label,
            _detail_block, _loose_labels,
            _spread_vat, _summary_lines, _cents
"""

import datetime
import re
import unicodedata

# Un montant : « 1 234,56 », « 1234.56 », « 10,00 € » (toujours deux décimales, pour ne pas prendre une quantité).
AMOUNT = re.compile(
    r"(?<![\w.,])-?\d{1,3}(?:[ \u00a0\u202f.]\d{3})*[.,]\d{2}(?![\d])|(?<![\w.,])-?\d+[.,]\d{2}(?![\d])"
)
PERCENT = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%")
MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
    "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}  # fmt: skip
DATE_PATTERNS = (
    re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)"),  # 08/10/2026, 08.10.26
    re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"),  # 2026-10-08
    re.compile(r"(?<!\d)(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})(?!\d)"),  # 8 octobre 2026 (texte sans accents)
)
# Les étiquettes de la date, de la plus sûre à la moins sûre.
DATE_LABELS = (
    r"date de (la )?facture",
    r"date d.?emission",
    r"date de (la )?vente",
    r"date de (la )?livraison",
    r"date de (la )?commande",
    r"invoice date",
    r"date",
)
NUMBER_LABELS = (
    r"num[eé]ro de (la )?facture\s*:?\s*",
    r"n[°o]\.?\s*de (la )?facture\s*:?\s*",
    r"facture\s*n[°o]\.?\s*:?\s*",
    r"invoice\s*(n[°o]\.?|number|#)\s*:?\s*",
    r"r[ée]f[ée]rence (de (la )?)?facture\s*:?\s*",
)
LEGAL_FORMS = r"S\.?A\.?S\.?U?\.?|S\.?A\.?R\.?L\.?|E\.?U\.?R\.?L\.?|S\.?A\.?|S\.?N\.?C\.?|GmbH|S\.?à\.? ?r\.?l\.?"
# Ce qui n'est jamais un article : les lignes de totaux, de TVA, de paiement.
NOT_AN_ITEM = re.compile(
    r"^(sous[- ]?total|total|facture total|montant|tva|taux|net a payer|reste a payer|a payer|acompte|"
    r"deja paye|paiement|reglement|remise totale|base|report)\b"
)
# Ce qui, sous un article, n'est pas la suite de sa désignation.
NOT_A_LABEL = re.compile(r"^(asin|ean|ref|tx tva|dont|ttc|ht|tva|code|sku|n° de serie)\b")
# Le HT et la TVA écrits sous un article (« Tx TVA : 20.0 Montant TVA : 3.63 € Montant HT : 18.17 € »).
DETAIL = re.compile(
    r"(?:tx|taux)\s*(?:de\s*)?tva\s*:?\s*(?P<rate>\d{1,2}(?:[.,]\d{1,2})?)\s*%?\s*"
    r"montant\s*tva\s*:?\s*(?P<tva>\d+[.,]\d{2})\s*€?\s*montant\s*ht\s*:?\s*(?P<ht>\d+[.,]\d{2})"
)
TOTAL_TTC = re.compile(
    r"\b(total ttc|total a payer|net a payer|montant ttc|facture total|total facture|montant total)\b"
)
TOLERANCE = 0.02  # écart accepté entre les articles et le total (arrondis des centimes)


def _plain(text):
    """Minuscules sans accents : « Numéro » et « NUMERO » se lisent pareil (la position des lettres est gardée)."""
    decomposed = unicodedata.normalize("NFD", str(text or ""))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _cents(value):
    return round(value + 0.0, 2)


def amount(text):
    """« 1 234,56 € » → 1234.56 ; « 16,65 » → 16.65 ; « 3.63 » → 3.63 ; None si ce n'est pas un montant."""
    cleaned = re.sub(r"[^\d,.\-]", "", str(text or ""))
    found = re.fullmatch(r"(-?)([\d.,]*?)[.,](\d{2})", cleaned)
    if not found:
        return None
    whole = re.sub(r"[.,]", "", found.group(2)) or "0"
    return float(f"{found.group(1)}{whole}.{found.group(3)}")


def _cells(line):
    """Une ligne de tableau en cases : séparées par au moins deux espaces (texte lu avec sa mise en page)."""
    return [cell.strip() for cell in re.split(r"\s{2,}", line.strip()) if cell.strip()]


def _date(match, pattern_index):
    """La date trouvée (datetime.date), ou None si elle n'existe pas (31/02, mois inconnu)."""
    try:
        if pattern_index == 1:
            year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        elif pattern_index == 2:
            month = MONTHS.get(match.group(2))
            if month is None:
                return None
            day, year = int(match.group(1)), int(match.group(3))
        else:
            day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
            if year < 100:
                year += 2000
        found = datetime.date(year, month, day)
    except ValueError:
        return None
    return found if 2000 <= found.year <= 2100 else None


def _first_date(text):
    """La première date d'un morceau de texte (déjà sans accents)."""
    candidates = []
    for index, pattern in enumerate(DATE_PATTERNS):
        for match in pattern.finditer(text):
            found = _date(match, index)
            if found:
                candidates.append((match.start(), found))
    return min(candidates)[1] if candidates else None


def _find_date(lines):
    """La date de la facture : celle qui suit l'étiquette la plus sûre, sur la ligne ou la suivante."""
    plain_lines = [_plain(line) for line in lines]
    for label in DATE_LABELS:
        pattern = re.compile(r"\b" + label + r"\b")
        for index, line in enumerate(plain_lines):
            match = pattern.search(line)
            if not match:
                continue
            after = line[match.end() :]
            found = _first_date(after) or (_first_date(plain_lines[index + 1]) if index + 1 < len(lines) else None)
            if found:
                return found
    return _first_date("\n".join(plain_lines))


def _find_number(text):
    """Le numéro de facture : ce qui suit « Facture n° », « Numéro de la facture »… (il contient un chiffre)."""
    for label in NUMBER_LABELS:
        for match in re.finditer(label + r"([A-Z0-9][A-Z0-9\-/_.]{2,40})", text, re.I):
            value = match.group(match.lastindex).strip("._-/")
            if re.search(r"\d", value) and len(value) >= 4:
                return value
    return ""


def _clean_name(name):
    """Un nom de vendeur présentable : sans forme juridique ni pays en fin, en capitales seulement au début
    des mots s'il était tout en capitales (« BRICO DU NORD FRANCE » → « Brico du Nord »)."""
    name = re.sub(r"\s+", " ", name).strip(" -–,.:")
    name = re.sub(r"\s*\b(" + LEGAL_FORMS + r")\s*$", "", name).strip(" -–,.")
    name = re.sub(r"^(" + LEGAL_FORMS + r")\s+", "", name).strip(" -–,.")
    name = re.sub(r"\s+(france|europe|fr)$", "", name, flags=re.I)
    if name.isupper():
        name = " ".join(word.capitalize() if len(word) > 2 else word.lower() for word in name.split())
        name = name[:1].upper() + name[1:]
    return name[:80]


def _find_vendor(lines):
    """Le vendeur : « Vendu par » (place de marché), sinon la ligne des mentions légales (« S.A. X - Capital… »,
    « X SAS au capital… »), sinon l'adresse du site, sinon la première ligne qui ressemble à un nom."""
    for index, line in enumerate(lines):
        match = re.search(r"\bvendu par\b\s*:?\s*(.*)$", line, re.I)
        if not match:
            continue
        rest = _cells(match.group(1))
        name = rest[0] if rest else next((ln.strip() for ln in lines[index + 1 : index + 3] if ln.strip()), "")
        name = _cells(name)[0] if _cells(name) else ""
        if re.search(r"[A-Za-z]{3}", name):
            return _clean_name(name)
    legal = re.compile(r"(?:^|\s)(?:" + LEGAL_FORMS + r")\s+([A-Z][\w&'. -]{2,60}?)\s*[-–,]\s*(?:au )?capital", re.I)
    legal_after = re.compile(r"([A-Z][\w&'. -]{2,60}?)\s+(?:" + LEGAL_FORMS + r")\b\s*[-–,]?\s*(?:au )?capital", re.I)
    for line in lines:
        match = legal.search(line) or legal_after.search(line)
        if match:
            return _clean_name(match.group(1))
    for line in lines:
        match = re.search(r"\bwww\.([a-z0-9-]{3,40})\.[a-z]{2,4}\b", line, re.I)
        if match:
            return _clean_name(match.group(1).replace("-", " ").upper())
    for line in lines:
        cells = _cells(line)
        if (
            cells
            and re.search(r"[A-Za-z]{3}", cells[0])
            and not re.search(r"factur|invoice|page|\d{2}/", _plain(cells[0]))
        ):
            return _clean_name(cells[0])
    return ""


def _rate_summary(lines):
    """Le récapitulatif par taux : {taux: (HT, TVA)} pour chaque « taux %  HT  TVA » qui se tient (la TVA vaut
    bien le taux du HT, à quelques centimes près : une ligne d'article ne passe pas ce contrôle)."""
    summary = {}
    for line in lines:
        rate_match = PERCENT.search(line)
        if not rate_match:
            continue
        rate = float(rate_match.group(1).replace(",", "."))
        values = [amount(found.group(0)) for found in AMOUNT.finditer(line[rate_match.end() :])]
        values = [value for value in values if value is not None]
        for ht, tva in zip(values, values[1:]):
            if ht > 0 and abs(ht * rate / 100 - tva) <= max(TOLERANCE, ht * 0.005):
                summary.setdefault(rate, (ht, tva))
                break
    if not summary:
        summary = _summary_from_totals(lines)
    return summary


def _summary_from_totals(lines):
    """Une facture à un seul taux écrite « Total HT 100,00 / TVA 20 % 20,00 » : {taux: (HT, TVA)} si ça se tient."""
    total_ht, vat = None, None
    for line in lines:
        plain = _plain(line)
        values = [amount(found.group(0)) for found in AMOUNT.finditer(line)]
        values = [value for value in values if value is not None]
        rate_match = PERCENT.search(line)
        if re.search(r"\b(total|montant) ht\b", plain) and values and total_ht is None:
            total_ht = values[-1]
        elif re.search(r"\btva\b", plain) and rate_match and values and vat is None:
            vat = (float(rate_match.group(1).replace(",", ".")), values[-1])
    if total_ht and vat and abs(total_ht * vat[0] / 100 - vat[1]) <= max(TOLERANCE, total_ht * 0.005):
        return {vat[0]: (total_ht, vat[1])}
    return {}


def _total_ttc(lines):
    """Le total TTC écrit sur la facture (None si on ne le trouve pas) : le plus grand des montants étiquetés
    « total TTC », « net à payer »… (une remise à 0,00 € ne gagne pas)."""
    values = []
    for line in lines:
        plain = _plain(line)
        if not (TOTAL_TTC.search(plain) or re.match(r"^\s*total\s*:?\s*[\d-]", plain)):
            continue
        amounts = [amount(found.group(0)) for found in AMOUNT.finditer(line)]
        amounts = [value for value in amounts if value is not None]
        if amounts:
            values.append(amounts[-1])
    return max(values) if values else None


def _header(lines):
    """La ligne d'en-tête du tableau des articles (« Désignation … Prix … ») : (son numéro, vrai si le montant
    de chaque ligne est TTC). None si la facture n'a pas de tableau reconnaissable."""
    for index, line in enumerate(lines):
        plain = _plain(line)
        if not re.search(r"\b(designation|description|libelle|article|produit)\b", plain):
            continue
        if not re.search(r"\b(prix|montant|total|p\.?u\.?|qte|quantite)\b", plain):
            continue
        block = " ".join(_plain(lines[i]) for i in range(index, min(index + 3, len(lines))))
        return index, "ttc" in block or not re.search(r"\bht\b", block)
    return None, True


def _tokens(line):
    """Les mots d'une ligne ; « 16,65 € » et « 20 % » deviennent un seul mot (« 16,65 », « 20% »)."""
    line = re.sub(r"(\d)\s*%", r"\1%", line)
    line = re.sub(r"(?i)\s*(€|eur\b)", " ", line)
    return [word.strip("[]|()") for word in line.split() if word.strip("[]|()")]


def _row(line):
    """Une ligne d'article, ou None : une désignation, puis des montants (et au plus une quantité, un taux).
    Lu mot à mot depuis la fin : ça marche avec la mise en page d'un PDF comme avec le texte d'une photo."""
    words = _tokens(line)
    amounts, qty, rate = [], None, None
    end = len(words)
    while end > 0:
        word = words[end - 1]
        if PERCENT.fullmatch(word):
            rate = float(word[:-1].replace(",", "."))
        elif amount(word) is not None and AMOUNT.fullmatch(word):
            amounts.insert(0, amount(word))
        elif re.fullmatch(r"\d{1,4}", word) and qty is None and amounts:
            qty = int(word)
        else:
            break
        end -= 1
    start = 0
    while start < end and re.fullmatch(r"[\d.\-/]+", words[start]):
        start += 1  # le numéro de ligne et la référence de l'article, avant la désignation
    label = " ".join(words[start:end])
    if not amounts or not re.search(r"[A-Za-zÀ-ÿ]{2}", label):
        return None
    if (
        NOT_AN_ITEM.match(_plain(label))
        or NOT_A_LABEL.match(_plain(label))
        or (start and _first_date(_plain(" ".join(words[:start]))))
    ):
        return None
    return {"label": label, "amounts": amounts, "qty": qty or 1, "rate": rate}


def _row_ht(row, totals_are_ttc):
    """Le HT de la ligne, retrouvé par le calcul : le prix unitaire HT × quantité × (1 + taux) retombe sur le
    total de la ligne (ou le total HT × (1 + taux)) ; sinon le total ramené au HT. None sans taux."""
    last, qty, rate = row["amounts"][-1], row["qty"], row["rate"]
    if rate is None:
        return None
    factor = 1 + rate / 100
    if not totals_are_ttc:
        return last
    for value in row["amounts"][:-1]:
        if abs(value * qty * factor - last) <= 0.02 * qty + 0.01:
            return _cents(value * qty)  # le prix unitaire HT
    for value in row["amounts"][:-1]:
        if abs(value * factor - last) <= 0.02:
            return value  # le total HT de la ligne
    return _cents(last / factor)


def _row_label(lines, start):
    """La suite de la désignation, sur les lignes juste en dessous (sans les codes produits ni les mentions)."""
    extra = []
    for line in lines[start : start + 3]:
        text = line.strip()
        if not text or AMOUNT.search(text) or NOT_A_LABEL.match(_plain(text).lstrip("| ")):
            break
        text = text.lstrip("| ").strip()
        if re.fullmatch(r"[A-Z0-9]{8,}", text):
            break  # un code produit seul
        if text.isupper() and len(text.split()) == 1 and not re.search(r"\d", text):
            break  # le rayon de l'article suivant (« JARDIN »)
        extra.append(text)
    return extra


def _detail_block(lines, start, stop):
    """Le HT et la TVA écrits sous l'article (entre sa ligne et la suivante), ou None."""
    block = re.sub(r"\s+", " ", _plain(" ".join(lines[start:stop])))
    match = DETAIL.search(block)
    if not match:
        return None
    return float(match["rate"].replace(",", ".")), amount(match["ht"]), amount(match["tva"])


def _items(lines, summary):
    """Les articles du tableau : [{label, qty, ht, rate, tva}] (tva None si la facture ne la donne pas)."""
    header_index, totals_are_ttc = _header(lines)
    if header_index is None:
        return []
    found = []
    for index in range(header_index + 1, len(lines)):
        if re.match(r"^\s*(sous[- ]?total|total|facture total)\b", _plain(lines[index])):
            break  # la fin du tableau
        row = _row(lines[index])
        if row:
            found.append((index, row))
    only_rate = next(iter(summary)) if len(summary) == 1 else None
    items = []
    for position, (index, row) in enumerate(found):
        stop = found[position + 1][0] if position + 1 < len(found) else min(index + 8, len(lines))
        detail = _detail_block(lines, index + 1, stop)
        if detail:
            rate, ht, tva = detail
        else:
            if row["rate"] is None and only_rate is not None:
                row["rate"] = only_rate  # un seul taux sur la facture : c'est celui de chaque article
            rate, ht, tva = row["rate"], _row_ht(row, totals_are_ttc), None
        if ht is None or ht == 0:
            continue  # sans taux (le récapitulatif prendra le relais), ou à 0 € (port offert)
        label = " ".join([row["label"], *_row_label(lines, index + 1)])
        items.append({"label": label, "qty": row["qty"], "ht": ht, "rate": rate, "tva": tva})
    return items


def _spread_vat(items, summary):
    """Les articles sans TVA écrite reçoivent la leur : prise dans le récapitulatif de leur taux quand leurs HT
    y retombent (la TVA de la facture, au centime), sinon calculée."""
    for rate in {item["rate"] for item in items if item["tva"] is None and item["rate"] is not None}:
        group = [item for item in items if item["rate"] == rate and item["tva"] is None]
        stated = summary.get(rate)
        group_ht = _cents(sum(item["ht"] for item in group))
        if stated and abs(stated[0] - group_ht) <= TOLERANCE and group_ht > 0:
            left = stated[1]
            for item in group[:-1]:
                item["tva"] = _cents(stated[1] * item["ht"] / group_ht)
                left -= item["tva"]
            group[-1]["tva"] = _cents(left)
        else:
            for item in group:
                item["tva"] = _cents(item["ht"] * rate / 100)


def merge_lines(lines):
    """Les mêmes articles (même désignation, même taux) en une ligne : quantités et montants additionnés."""
    merged = []
    for line in lines:
        twin = next(
            (m for m in merged if _plain(m["label"]) == _plain(line["label"]) and m["rate"] == line["rate"]), None
        )
        if twin is None:
            merged.append(dict(line))
            continue
        twin["qty"] = (twin.get("qty") or 1) + (line.get("qty") or 1)
        twin["ht"] = _cents(twin["ht"] + line["ht"])
        twin["tva"] = _cents(twin["tva"] + line["tva"])
    return merged


def line_sum(lines):
    return _cents(sum(line["ht"] or 0 for line in lines)), _cents(sum(line["tva"] or 0 for line in lines))


def _summary_lines(summary, total_ttc, labels):
    """Une ligne par taux de TVA (le récapitulatif de la facture), ou une seule ligne tirée du total TTC."""
    label = ", ".join(labels)[:200] if labels else "Achats"
    if summary:
        return [
            {"label": label, "qty": 1, "ht": ht, "rate": rate, "tva": tva}
            for rate, (ht, tva) in sorted(summary.items())
        ]
    if total_ttc:
        return [{"label": label, "qty": 1, "ht": total_ttc, "rate": 0.0, "tva": 0.0}]
    return []


def _loose_labels(lines, total_ttc):
    """Un ticket sans tableau (« VIS INOX 4X40   7,90 ») : les désignations des lignes au-dessus du total, si
    leurs prix retombent sur lui ; sinon rien (la ligne s'appellera « Achats »)."""
    rows = []
    for line in lines:
        if re.match(r"^\s*(sous[- ]?total|total)\b", _plain(line)):
            break
        row = _row(line)
        if row and len(row["amounts"]) == 1 and row["rate"] is None:
            rows.append(row)
    if total_ttc and rows and abs(sum(row["amounts"][-1] for row in rows) - total_ttc) <= TOLERANCE:
        return [row["label"].capitalize() if row["label"].isupper() else row["label"] for row in rows]
    return []


def parse(text):
    """Ce qu'on recopie d'une facture. Les champs introuvables restent vides : la fiche dit quoi compléter."""
    text = str(text or "").replace("\f", "\n")
    lines = text.split("\n")
    total_ttc = _total_ttc(lines)
    summary = _rate_summary(lines)
    items = _items(lines, summary)
    _spread_vat(items, summary)
    items = merge_lines([item for item in items if item["rate"] is not None])
    expected = total_ttc
    if expected is None and summary:
        expected = _cents(sum(ht + tva for ht, tva in summary.values()))
    ht, tva = line_sum(items)
    checked = bool(items) and expected is not None and abs(ht + tva - expected) <= TOLERANCE
    if items and not checked:
        # Les articles ne retombent pas sur le total : le récapitulatif par taux, plus sûr, les remplace.
        fallback = _summary_lines(summary, None, [item["label"] for item in items])
        fallback_ht, fallback_tva = line_sum(fallback)
        if fallback and expected is not None and abs(fallback_ht + fallback_tva - expected) <= TOLERANCE:
            items, checked = fallback, True
    if not items:
        items = _summary_lines(summary, total_ttc, _loose_labels(lines, total_ttc))
        ht, tva = line_sum(items)
        checked = bool(summary) and expected is not None and abs(ht + tva - expected) <= TOLERANCE
    ht, tva = line_sum(items)
    found_date = _find_date(lines)
    return {
        "vendor": _find_vendor(lines),
        "number": _find_number(text),
        "date": found_date.isoformat() if found_date else "",
        "lines": items,
        "total_ht": ht,
        "total_tva": tva,
        "total_ttc": expected if expected is not None else _cents(ht + tva),
        "checked": checked,
    }
