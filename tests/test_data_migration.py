"""Les données d'avant la 0.17 passent en anglais au démarrage, une seule fois, avec une copie avant."""

import json
import os

import data_migration


def write(path, data, lines=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as file:
        if lines:
            file.write("".join(json.dumps(line) + "\n" for line in data))
        else:
            json.dump(data, file)


def read(path):
    with open(path) as file:
        return json.load(file)


def test_keys_renamed_at_every_depth():
    old = {"comptes": [{"identifiant": "rob", "nom": "Rob", "rang": "super", "cree": 1}], "demandes": []}
    assert data_migration.convert(old) == {
        "accounts": [{"username": "rob", "name": "Rob", "rank": "super", "created": 1}],
        "requests": [],
    }


def test_known_values_renamed_others_kept():
    """0.18 : familles, états, modes et étapes passent en anglais ; un texte libre ne bouge jamais."""
    old = {"etat": "actif", "famille": "disque", "texte": "nom", "mode": "depot", "step": "menage"}
    assert data_migration.convert(old) == {
        "state": "active",
        "family": "disk",
        "text": "nom",
        "mode": "drop",
        "step": "cleanup",
    }
    assert data_migration.convert({"disks": {"U2": {"state": "a_surveiller"}}}) == {"disks": {"U2": {"state": "watch"}}}
    assert data_migration.convert({"name": "fini", "title": "erreur"}) == {"name": "fini", "title": "erreur"}


def test_new_name_wins_when_both_are_there():
    assert data_migration.convert({"etat": "ancien", "state": "neuf"}) == {"state": "neuf"}


def test_names_of_choices_renamed_inside_kept():
    """Types d'alertes et sources des sauvegardes : des noms de choix (0.18 : en anglais), leur contenu tel quel."""
    old = {
        "types": {"comptes": True, "atelier": False, "inconnu": True},
        "sources": {"fichiers": True, "systeme": False},
    }
    assert data_migration.convert(old) == {
        "types": {"accounts": True, "workshop": False, "inconnu": True},
        "sources": {"files": True, "system": False},
    }


def test_files_keyed_by_names(tmp_path):
    """Écrans, comptes, outils : le premier niveau, ce sont des noms ; on convertit seulement ce qu'il y a dessous."""
    write(tmp_path / "rangement.json", {"etabli": {"ordre": ["a"], "masques": []}, "systeme": {"ordre": []}})
    data_migration.run(str(tmp_path))
    assert read(tmp_path / "rangement.json") == {
        "workbench": {"order": ["a"], "hidden_items": []},  # 0.18 : les écrans aussi
        "systeme": {"order": []},
    }


def test_run_converts_once_and_keeps_a_copy(tmp_path):
    write(tmp_path / "atelier.json", {"machines": [{"nom": "Laser", "modele": "Speedy 360"}]})
    write(tmp_path / "porte-wifi" / "journal.jsonl", [{"t": 1, "famille": "invite", "texte": "entré"}], lines=True)
    write(tmp_path / "vignettes" / "x.json", {"nom": "pas touché"})
    os.chmod(tmp_path / "atelier.json", 0o600)
    assert sorted(data_migration.run(str(tmp_path))) == ["atelier.json", "porte-wifi/journal.jsonl"]
    assert read(tmp_path / "atelier.json") == {"machines": [{"name": "Laser", "model": "Speedy 360"}]}
    assert oct(os.stat(tmp_path / "atelier.json").st_mode & 0o777) == "0o600"
    log = (tmp_path / "porte-wifi" / "journal.jsonl").read_text().splitlines()
    assert [json.loads(line) for line in log] == [{"t": 1, "family": "guest", "text": "entré"}]
    copy = tmp_path / data_migration.COPY_FOLDER
    assert read(copy / "atelier.json") == {"machines": [{"nom": "Laser", "modele": "Speedy 360"}]}
    assert (copy / "porte-wifi" / "journal.jsonl").exists()
    assert read(tmp_path / "vignettes" / "x.json") == {"nom": "pas touché"}
    assert data_migration.run(str(tmp_path)) == []  # la deuxième fois : rien à faire


def test_unreadable_file_left_alone(tmp_path):
    (tmp_path / "abime.json").write_text("{pas du json")
    assert data_migration.run(str(tmp_path)) == []
    assert (tmp_path / "abime.json").read_text() == "{pas du json"


def test_every_renamed_key_is_unique_and_final():
    """Aucune nouvelle clé n'est elle-même renommée : convertir deux fois ne change plus rien."""
    renamed = data_migration.RENAMED_KEYS
    assert not set(renamed.values()) & set(renamed)


def test_every_renamed_value_and_name_is_final():
    """Pareil pour les valeurs et les noms de choix : une nouvelle valeur n'est jamais une ancienne."""
    for names in [*data_migration.RENAMED_VALUES.values(), *data_migration.RENAMED_NAMES.values()]:
        assert not set(names.values()) & set(names)


def test_already_copied_in_0_17_copied_again_in_0_18(tmp_path):
    """La copie de 0.17 reste ; une conversion de 0.18 garde sa propre copie d'avant."""
    write(tmp_path / "copie-avant-0.17" / "notifs.json", {"types": {"comptes": True}})
    write(tmp_path / "notifs.json", {"types": {"comptes": True}})
    assert data_migration.run(str(tmp_path)) == ["notifs.json"]
    assert read(tmp_path / "notifs.json") == {"types": {"accounts": True}}
    assert read(tmp_path / data_migration.COPY_FOLDER / "notifs.json") == {"types": {"comptes": True}}
    assert read(tmp_path / "copie-avant-0.17" / "notifs.json") == {"types": {"comptes": True}}
