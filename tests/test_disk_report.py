"""Le bilan d'un disque sur 30 jours : heures de veille par jour, réveils, qui réveille le plus, habitudes."""

import time

import pytest

from services import disk_report


@pytest.fixture(autouse=True)
def fichier(tmp_path, monkeypatch):
    monkeypatch.setattr(disk_report, "FILE", str(tmp_path / "veilles.json"))


def moment(day, hour, minute=0):
    """Un instant en heure locale, le « day » décembre 2026."""
    return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))


def test_sleep_periods_split_at_midnight():
    disk_report.slept("R2-D2", moment(14, 22))
    disk_report.slept("R2-D2", moment(14, 23))  # déjà en veille : rien ne change
    disk_report.woke("R2-D2", moment(15, 4))
    report = disk_report.summary("R2-D2", [], now=moment(15, 12))
    days = {entry["day"]: entry["hours"] for entry in report["days"]}
    assert days["2026-12-14"] == 2.0 and days["2026-12-15"] == 4.0
    assert report["measured_days"] == 2 and report["hours_per_day"] == 3.0


def test_a_period_still_open_counts_until_now():
    disk_report.slept("R2-D2", moment(15, 8))
    report = disk_report.summary("R2-D2", [], now=moment(15, 11))
    assert report["days"][-1] == {"day": "2026-12-15", "hours": 3.0, "wakes": 0}


def test_wakes_top_and_habits_with_advice():
    wakes = [{"t": moment(day, 4, 31), "slept": True, "by": ["Sauvegarde"]} for day in (10, 11, 12, 13)]
    wakes += [{"t": moment(day, 2, 5 + day), "slept": True, "by": ["Jellyfin"]} for day in (11, 12, 14)]
    wakes += [{"t": moment(15, 9), "slept": True, "by": []}, {"t": moment(15, 10), "slept": True, "itself": True}]
    report = disk_report.summary("R2-D2", wakes, now=moment(15, 12))
    assert report["top"][:2] == [{"who": "Sauvegarde", "count": 4}, {"who": "Jellyfin", "count": 3}]
    assert {"who": "inconnu", "count": 1} in report["top"]
    habits = {habit["who"]: habit for habit in report["habits"]}
    assert habits["Sauvegarde"]["time"] == "04:31" and habits["Sauvegarde"]["advice"].startswith("C'est la sauvegarde")
    assert habits["Jellyfin"]["days"] == 3 and "heures de travail" in habits["Jellyfin"]["advice"]
    assert report["wakes_per_day"] == round(9 / 5, 1)  # 9 réveils sur les 5 jours couverts


def test_old_periods_are_dropped():
    disk_report.slept("R2-D2", moment(1, 1))
    disk_report.woke("R2-D2", moment(1, 2))
    disk_report.slept("R2-D2", moment(15, 1))
    stored = disk_report._periods("R2-D2")
    assert len(stored) == 2  # le 1er décembre est encore dans les 31 jours
    disk_report.woke("R2-D2", moment(31, 1) + 86400 * 20)
    assert len(disk_report._periods("R2-D2")) == 1
