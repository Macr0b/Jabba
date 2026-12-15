"""Frais kilométriques (onglet de Papiers) : les trajets du mois, au barème officiel ou à un prix au km.

- Le calcul, au choix dans les réglages : le barème kilométrique officiel des voitures (selon la puissance
  fiscale ; +20 % pour une voiture électrique), ou un prix au km fixe. Le barème donne une somme pour
  l'année entière ; un trajet vaut ce qu'il ajoute à l'année (les kilomètres déjà comptés cette année
  dans les fiches précédentes font passer d'une tranche à l'autre, comme le veut le barème).
  BAREME est mis à jour chaque année par une version de Jabba (vérifié sur service-public.gouv.fr :
  barème 2026, non revalorisé depuis 2023).
- Les trajets : départ et arrivée tapés, la distance calculée sur les routes par OpenStreetMap (gratuit,
  sans compte : Nominatim pour trouver les lieux, OSRM pour l'itinéraire) ; ou la distance tapée. Case
  « aller-retour ». Chaque trajet calculé devient un trajet habituel, réutilisable d'un toucher.

Sommaire :
  BAREME, BAREME_ELECTRIC, SCALE_YEAR : le barème des voitures (thermiques ; 100 % électriques) (par puissance : jusqu'à 5 000 km, jusqu'à 20 000, au-delà)
  yearly(power, km, electric)  : la somme du barème pour `km` dans l'année
  summary(account)             : les trajets du brouillon, leurs totaux, les kilomètres de l'année
  add_trip(login, values)      : un trajet (distance donnée, ou calculée) ; ValueError si introuvable
  remove_trip(login, id)       : le retire du brouillon
  route_km(start, end)         : la distance par la route, en km (ValueError si introuvable)
  sheet(account, base)         : la fiche des frais kilométriques (pour expense_pdf)
  interne : _amounts, _year_km, _scale_label, _geocode, _place_key
"""

import datetime
import threading
import time

import httpx

from services import expenses, workshop

SCALE_YEAR = 2026
# Barème 2026 des voitures thermiques et hybrides : (a, b) pour chaque tranche, somme = d × a + b.
BAREME = {
    3: ((0.529, 0), (0.316, 1065), (0.370, 0)),
    4: ((0.606, 0), (0.340, 1330), (0.407, 0)),
    5: ((0.636, 0), (0.357, 1395), (0.427, 0)),
    6: ((0.665, 0), (0.374, 1457), (0.447, 0)),
    7: ((0.697, 0), (0.394, 1515), (0.470, 0)),
}
LIMITS = (5000, 20000)
ELECTRIC = 1.2  # +20 % pour une voiture électrique
# Le barème publié des voitures 100 % électriques : celui d'au-dessus +20 %, arrondi comme l'administration
# (taux à 3 décimales, somme fixe à l'euro ; 5 CV : 0,763 / 0,428 + 1 674 / 0,512).
BAREME_ELECTRIC = {
    power: tuple((round(rate * ELECTRIC, 3), round(fixed * ELECTRIC)) for rate, fixed in tranches)
    for power, tranches in BAREME.items()
}
USER_AGENT = "Jabba/1.0 (serveur maison ; frais kilometriques)"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OSRM = "https://router.project-osrm.org/route/v1/driving/{};{}"
_lock = threading.Lock()
_last_call = {"t": 0.0}


def yearly(power, km, electric=False):
    a_b = (BAREME_ELECTRIC if electric else BAREME)[max(3, min(int(power), 7))]
    tranche = a_b[0] if km <= LIMITS[0] else a_b[1] if km <= LIMITS[1] else a_b[2]
    return km * tranche[0] + tranche[1]


def _scale_label(settings):
    if settings["mode"] == "fixed":
        return f"{settings['per_km']:.3f} € par km".replace(".", ",")
    power = max(3, min(int(settings["power"]), 7))
    label = f"{power} CV" if 3 < power < 7 else ("3 CV et moins" if power == 3 else "7 CV et plus")
    return f"Barème kilométrique officiel {SCALE_YEAR}, {label}" + (
        ", électrique (+20 %)" if settings["electric"] else ""
    )


def _year_km(account, year):
    """Les kilomètres déjà comptés cette année dans les fiches générées."""
    return sum(entry.get("km", 0) for entry in account["history"] if entry.get("year") == year)


def _amounts(account, trips):
    """Le montant de chaque trajet : ce qu'il ajoute à l'année (barème), ou km × prix fixe."""
    settings = account["settings"]
    if settings["mode"] == "fixed":
        return [round(trip["km"] * settings["per_km"], 2) for trip in trips]
    done = _year_km(account, datetime.date.today().year)
    found = []
    for trip in trips:
        before = yearly(settings["power"], done, settings["electric"])
        done += trip["km"]
        found.append(round(yearly(settings["power"], done, settings["electric"]) - before, 2))
    return found


def summary(account):
    trips = account["draft"].get("trips") or []
    amounts = _amounts(account, trips)
    listed = [{**trip, "amount": amount} for trip, amount in zip(trips, amounts)]
    return {
        "trips": listed,
        "km": round(sum(trip["km"] for trip in trips), 1),
        "total": round(sum(amounts), 2),
        "year_km": _year_km(account, datetime.date.today().year),
        "scale": _scale_label(account["settings"]),
    }


def _place_key(start, end):
    return f"{start.strip().lower()}→{end.strip().lower()}"


def _geocode(client, place):
    wait = 1.1 - (time.time() - _last_call["t"])  # Nominatim : une demande par seconde au plus
    if wait > 0:
        time.sleep(wait)
    _last_call["t"] = time.time()
    response = client.get(NOMINATIM, params={"q": place, "format": "json", "limit": 1, "countrycodes": "fr"})
    response.raise_for_status()
    found = response.json()
    if not found:
        raise ValueError(f"Lieu introuvable : « {place} ».")
    return f"{float(found[0]['lon']):.6f},{float(found[0]['lat']):.6f}"


def route_km(start, end):
    """La distance par la route (OpenStreetMap), arrondie au km."""
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}) as client:
            with _lock:
                origin, target = _geocode(client, start), _geocode(client, end)
            response = client.get(OSRM.format(origin, target), params={"overview": "false"})
            response.raise_for_status()
            routes = response.json().get("routes") or []
    except httpx.HTTPError:
        raise ValueError("OpenStreetMap ne répond pas : tape la distance à la main.") from None
    if not routes:
        raise ValueError("Pas d'itinéraire trouvé : tape la distance à la main.")
    return round(routes[0]["distance"] / 1000)


def add_trip(login, values):
    start, end = (str(values.get(key) or "").strip()[:120] for key in ("start", "end"))
    if not start or not end:
        raise ValueError("Départ et arrivée, s'il te plaît.")
    try:
        km = float(values.get("km") or 0)
    except (TypeError, ValueError):
        raise ValueError("Distance illisible.") from None
    computed = False
    if km <= 0:
        km, computed = float(route_km(start, end)), True
    if not 0 < km <= 3000:
        raise ValueError("Distance hors limites (3 000 km au plus pour un trajet).")
    round_trip = bool(values.get("round_trip"))
    trip = {
        "id": workshop._new_id(),
        "date": workshop._date(values.get("date")),
        "start": start,
        "end": end,
        "reason": str(values.get("reason") or "").strip()[:160],
        "round_trip": round_trip,
        "km": round(km * (2 if round_trip else 1), 1),
    }
    with expenses._lock:
        data = expenses._read()
        account = expenses._account(data, login)
        account["draft"].setdefault("trips", []).append(trip)
        places = [place for place in account.get("places", []) if place["key"] != _place_key(start, end)]
        if computed or values.get("remember"):
            places.insert(0, {"key": _place_key(start, end), "start": start, "end": end, "km": km})
        account["places"] = places[:40]
        expenses._write(data)
    return expenses.state(login)


def remove_trip(login, trip_id):
    with expenses._lock:
        data = expenses._read()
        draft = expenses._account(data, login)["draft"]
        workshop._find(draft.setdefault("trips", []), trip_id, "trajet")
        draft["trips"] = [trip for trip in draft["trips"] if trip["id"] != trip_id]
        expenses._write(data)
    return expenses.state(login)


def sheet(account, base):
    """La fiche des kilomètres : l'en-tête commun, le véhicule, le barème, et les trajets avec leur montant."""
    settings = account["settings"]
    found = summary(account)
    vehicle = " · ".join(
        part
        for part in (
            settings["vehicle"],
            f"{settings['power']} CV" if settings["mode"] == "scale" else "",
            settings["plate"],
        )
        if part
    )
    return {**base, "vehicle": vehicle, "scale": found["scale"], "trips": found["trips"]}
