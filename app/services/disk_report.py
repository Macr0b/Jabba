"""Le bilan d'un disque USB sur 30 jours (écran Disques) : combien d'heures il dort chaque jour, combien de fois
on le réveille, qui le réveille le plus, et les habitudes à repérer (« Jellyfin le réveille chaque jour vers
04:30 ») avec ce qu'on peut y faire.

Les périodes de veille sont notées par services/disk_sleep.py (slept, woke) ; les réveils et leur auteur viennent
de sa liste « Qui réveille ce disque ? ». Rien n'est mesuré sur le disque lui-même.

Sommaire :
  DAYS, HABIT_DAYS, ADVICE
  slept(name, now)        : il vient de s'endormir (début d'une période de veille)
  woke(name, now)         : il vient de se réveiller (fin de la période en cours)
  summary(name, wakes, now) : {days: [{day, hours, wakes}], hours_per_day, wakes_per_day, top: [{who, count}],
                              habits: [{who, time, days, advice}], measured_days}
  interne : FILE, _lock, _periods, _save, _day_key, _hours_by_day, _wakes_by_day, _top, _habits, _span
"""

import collections
import os
import threading
import time

from services import json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "disques-veilles.json")
DAYS = 30
HABIT_DAYS = 3  # le même réveilleur à la même heure (à 20 minutes près), au moins 3 jours : une habitude
# Ce qu'on peut faire quand un outil réveille le disque chaque jour à la même heure.
ADVICE = {
    "Sauvegarde": "C'est la sauvegarde de la nuit : normal.",
    "Antivirus": "L'analyse des disques : choisis ses heures dans Réglages › Serveur › Heures de travail.",
    "Jellyfin": "Sa relecture des médiathèques : place-la dans tes heures de travail (Réglages › Serveur).",
    "Immich": "Ses analyses de photos : place-les dans tes heures de travail (Réglages › Serveur).",
    "Nextcloud": "Ses tâches de fond relisent le disque : s'il n'a pas besoin d'être dans Nextcloud, retire-le.",
}
_lock = threading.Lock()


def _periods(name):
    return json_files.load(FILE).get(name, [])


def _save(name, periods, now):
    oldest = now - (DAYS + 1) * 86400
    with _lock:
        data = json_files.load(FILE)
        data[name] = [period for period in periods if (period[1] or now) >= oldest][-2000:]
        json_files.save(FILE, data)


def slept(name, now=None):
    now = time.time() if now is None else now
    periods = _periods(name)
    if periods and periods[-1][1] is None:
        return  # déjà en veille (l'ordre a été redonné)
    _save(name, periods + [[int(now), None]], now)


def woke(name, now=None):
    now = time.time() if now is None else now
    periods = _periods(name)
    if periods and periods[-1][1] is None:
        periods[-1][1] = int(now)
        _save(name, periods, now)


def _day_key(moment):
    return time.strftime("%Y-%m-%d", time.localtime(moment))


def _hours_by_day(periods, now):
    """Les heures de veille de chaque jour (une période à cheval sur minuit compte pour les deux jours)."""
    hours = collections.Counter()
    for start, end in periods:
        end = end or now
        moment = start
        while moment < end:
            local = time.localtime(moment)
            midnight = time.mktime((local.tm_year, local.tm_mon, local.tm_mday + 1, 0, 0, 0, 0, 0, -1))
            stop = min(end, midnight)
            hours[_day_key(moment)] += (stop - moment) / 3600
            moment = stop
    return hours


def _wakes_by_day(wakes):
    return collections.Counter(_day_key(wake["t"]) for wake in wakes if wake.get("slept"))


def _top(wakes):
    counts = collections.Counter((wake.get("by") or ["inconnu"])[0] for wake in wakes if not wake.get("itself"))
    return [{"who": who, "count": count} for who, count in counts.most_common(3)]


def _habits(wakes):
    """Le même premier réveilleur, vers la même heure (tranches de 20 minutes), au moins HABIT_DAYS jours
    différents ; l'heure affichée est la moyenne des réveils de l'habitude."""
    seen = collections.defaultdict(lambda: {"days": set(), "minutes": []})
    for wake in wakes:
        who = (wake.get("by") or [None])[0]
        if not who:
            continue
        local = time.localtime(wake["t"])
        minutes = local.tm_hour * 60 + local.tm_min
        group = seen[(who, minutes // 20)]
        group["days"].add(_day_key(wake["t"]))
        group["minutes"].append(minutes)
    habits = []
    for (who, _), group in sorted(seen.items(), key=lambda item: -len(item[1]["days"])):
        if len(group["days"]) >= HABIT_DAYS and all(habit["who"] != who for habit in habits):
            minutes = round(sum(group["minutes"]) / len(group["minutes"]))
            habits.append(
                {
                    "who": who,
                    "time": f"{minutes // 60:02d}:{minutes % 60:02d}",
                    "days": len(group["days"]),
                    "advice": ADVICE.get(who, ""),
                }
            )
    return habits[:3]


def _span(wakes, now):
    """Le nombre de jours couverts par les réveils notés (au plus DAYS), pour une moyenne honnête."""
    return max(1, min(DAYS, round((now - min(wake["t"] for wake in wakes)) / 86400)))


def summary(name, wakes, now=None):
    now = time.time() if now is None else now
    oldest = now - DAYS * 86400
    recent = [wake for wake in wakes if wake["t"] >= oldest]
    periods = _periods(name)
    hours = _hours_by_day(periods, now)
    by_day = _wakes_by_day(recent)
    days = [_day_key(now - offset * 86400) for offset in range(DAYS - 1, -1, -1)]
    measured = [day for day in days if day in hours or (periods and day >= _day_key(periods[0][0]))]
    return {
        "days": [{"day": day, "hours": round(hours.get(day, 0), 1), "wakes": by_day.get(day, 0)} for day in days],
        "measured_days": len(measured),
        "hours_per_day": round(sum(hours.get(day, 0) for day in measured) / len(measured), 1) if measured else None,
        "wakes_per_day": round(sum(by_day.values()) / _span(recent, now), 1) if recent else 0,
        "top": _top(recent),
        "habits": _habits(recent),
    }
