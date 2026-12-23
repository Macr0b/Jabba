"""Les outils se mettent à jour tout seuls, aux heures de travail (réglage : services/tool_auto_settings.py).

Chaque jour, tool_updates.py repère les nouvelles versions. Pendant les heures de travail, Jabba met à jour un
outil à la fois, avec retour en arrière (host/scripts/tool_update.sh) : si la nouvelle version ne repart pas,
l'ancienne est remise. Une mise à jour réussie se note au journal, sans alerte ; une version remise en arrière ou
un outil qui ne repart plus déclenche une alerte. Une version qui n'a pas pris n'est pas retentée : seulement la
suivante (ou le bouton « Mettre à jour » de l'Établi). Pas pendant une sauvegarde (un outil qui redémarre en
pleine copie), ni pendant la mise à jour de Jabba lui-même : on attend la minute suivante.

Sommaire :
  RUNNING                : l'outil en cours de mise à jour (un seul à la fois)
  pending()              : les outils à mettre à jour maintenant, dans l'ordre
  watch(now)             : appelé chaque minute par watchers.py ; lance la mise à jour suivante
  finished(tool, published, code, output, auto) : la suite, selon ce que le script a écrit
  interne : _alert, _busy
"""

import config
from services import (
    activity_log,
    app_update,
    background_tasks,
    backups,
    heavy_hours,
    notifications,
    tool_auto_settings,
    tool_updates,
    tools,
)
from services.service_error import ServiceError

RUNNING = {"pid": None}


def pending():
    settings = tool_auto_settings.read()
    if not settings["enabled"]:
        return []
    found = []
    for pid, entry in tool_updates.summary().get("tools", {}).items():
        if not entry.get("ready") or pid in settings["off"] or pid in tools.BEHIND_THE_SCENES:
            continue  # à jour, ou publiée depuis moins de 3 jours (tool_updates.WAIT_SECONDS)
        if entry.get("published") and sorted(entry["published"]) == settings["failed"].get(pid):
            continue  # cette version (ses empreintes publiées) n'a pas pris : on attend la suivante
        found.append(pid)
    return found


def _alert(tool, title, text):
    notifications.send("updates", f"{tool['name']} : {title}", text, "/#/outils", family="tool")


def finished(tool, published, code, output, auto=True):
    """`published` : les empreintes de la version essayée ; `auto` : faux pour le bouton de l'Établi (le journal
    de la tâche suffit, et la mise à jour automatique en cours, s'il y en a une, garde sa place)."""
    pid = tool["id"]
    if RUNNING["pid"] == pid:
        RUNNING["pid"] = None
    result = (output or "").strip().splitlines()[-1:] or [""]
    if code == 0 and result[0] in ("updated", "unchanged"):
        tool_updates.forget(pid)
        tool_auto_settings.forget_failure(pid)
        if result[0] == "updated" and auto:
            activity_log.record("tool", f"{tool['name']} mis à jour tout seul")
        return
    if published:
        tool_auto_settings.remember_failure(pid, published)
    if code == 0 and result[0] == "rolled_back":
        _alert(
            tool,
            "mise à jour annulée",
            "La nouvelle version ne démarrait pas : Jabba a remis l'ancienne, rien n'est perdu. "
            "La version suivante sera essayée à son tour.",
        )
    elif code == 3:
        _alert(
            tool,
            "ne redémarre plus",
            "Ni la nouvelle version ni l'ancienne ne démarrent. Regarde ses journaux dans l'Établi (menu ••• › Journaux).",
        )
    # autre échec (téléchargement impossible…) : rien n'a changé, la version suivante sera essayée


def _busy():
    """Une sauvegarde ou la mise à jour de Jabba tourne : un outil ne redémarre pas pendant ce temps."""
    if app_update.CURRENT_UPDATE["unit"] and not app_update.CURRENT_UPDATE["reported"]:
        return True
    settings = backups.read()
    return bool(settings.get("unit")) and backups.is_running(settings)


def watch(now=None):
    if config.DEMO or RUNNING["pid"] or not heavy_hours.is_now(now):
        return
    waiting = pending()
    if not waiting or _busy():
        return
    tool = None
    for pid in waiting:  # un outil désinstallé depuis la vérification du jour est passé
        try:
            tool = tools.find_tool(pid)
            break
        except ServiceError:
            continue
    if not tool:
        return
    published = tool_updates.summary()["tools"][tool["id"]].get("published", [])
    RUNNING["pid"] = tool["id"]
    args = {"folder": tool["folder"], "gesture": "update", "address": ""}
    background_tasks.start_task(
        f"Mise à jour automatique de {tool['name']}",
        "tool",
        args,
        None,
        tool["id"],
        after=lambda code, output: finished(tool, published, code, output),
    )
