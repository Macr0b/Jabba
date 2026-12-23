"""Surveillance en fond : tourne toutes les 15 secondes, tant que l'appli tourne.

Chaque tour lance certaines vérifications ; les plus lourdes moins souvent.

Sommaire :
  watch_power : secteur coupé, batterie (du portable ou de l'onduleur) faible
  watch_space : disques presque pleins
  heartbeat.watch : signal de vie au service extérieur qui prévient si le serveur se tait (toutes les 5 minutes)
  heat_watch.watch : processeur trop chaud pendant 10 minutes, puis refroidi (chaque minute)
  disk_health.watch_disk_health : santé SMART des disques (une fois par jour)
  disk_maintenance.watch_fragmentation : fragmentation des disques à plateaux (une fois par mois, heures de travail)
  heavy_hours_jellyfin.watch : tâches lourdes de Jellyfin calées sur les heures de travail (chaque heure)
  antivirus.watch_deposits : nouveaux dépôts des invités analysés (chaque minute)
  antivirus_disks.watch : analyse des disques (en cours, du mois, nouveaux fichiers chaque heure)
  tool_energy.watch_immich : analyses d'Immich en pause hors des heures de travail (chaque minute)
  tool_energy.watch_jellyfin : puce graphique activée dans Jellyfin (chaque heure, jusqu'à ce que ce soit fait)
  disk_sleep.watch : disques USB choisis arrêtés après 20 minutes sans servir (chaque minute)
  bay_leds.watch : voyants des baies d'un NAS reconnu (série DX/DXP) (chaque minute)
  raid_watch.watch : miroirs de disques : alertes, vérification mensuelle dans les heures de travail (chaque minute)
  data_lock.watch  : disque de données chiffré : alerte « déverrouille » après un redémarrage (chaque minute)
  antivirus.install_by_default : antivirus installé de base, une fois, si la mémoire suffit
  workshop.watch_reminders : rappels d'entretien de la mémoire d'atelier arrivés à échéance
  workshop_stock.watch_stock / watch_warranty / watch_maintenance, workshop_loans.watch_loans :
                             articles sous leur seuil, garanties qui finissent, entretiens d'outils,
                             prêts qui traînent
  video_library.watch : vidéothèque relue chaque heure, fiches cherchées sur Wikipédia
  papers_mail.watch : la relève des courriels de Papiers (toutes les 10 minutes)
  papers.watch : les papiers posés dans « À classer » entrent (chaque minute)
  photos.arrivals : les photos arrivées dans « À ranger » (doublons exacts écartés, toutes les 2 minutes)
  photos_showcase.watch : Immich en vitrine du dossier Photos (corbeille, albums, rangement ; toutes les 2 minutes)
  photos.watch : index et relecture des photos aux heures de travail (chaque heure)
  photos_links.watch : les liens publics d'albums expirés sont rangés (chaque heure)
  page_watch.watch : la veille des pages (chaque page à son rythme, de 5 min à 1 jour)
  chores.watch : l'alerte du matin des Tâches (une fois par jour, après 8 h)
  nextcloud_disk_scan.quiet_mounts : les dossiers de Nextcloud sur un disque USB ne le réveillent plus (une fois par heure)
  price_watch.watch : prix et stock des liens fournisseurs, chaque lien une fois par jour (quelques-uns à la fois)
  server_screen.watch : l'écran du serveur s'éteint après 1 minute (au démarrage, puis chaque jour)
  power_saving.watch : économies d'énergie du système remises en place (au démarrage, puis chaque jour)
  dns_update.watch : l'entrée DNS du domaine suit l'adresse de la box (chaque heure, chez Cloudflare ou OVH)
  mass_deletion.watch_mass_deletion : beaucoup de fichiers supprimés d'un coup
  tool_updates.watch_tool_updates : nouvelle version d'un outil (une fois par jour)
  tool_auto_update.watch : les outils se mettent à jour tout seuls, un à la fois, aux heures de travail
  guest_network.watch_locks : alerte quand la page des invités se ferme après trop de codes faux
  app_update.watch_rollback : une mise à jour de Jabba qui ne démarrait pas a été défaite : l'alerte
  weekly_digest.watch : le résumé de la semaine, le lundi matin (s'il est coché dans Réglages › Alertes)
  cloud_quota.watch : comptes Nextcloud presque pleins ou pleins, prévenus (toutes les 10 minutes)
  public_mode.watch_inactive_accounts : comptes inactifs, en mode public (une fois par mois)
  watch_tools : outil en panne
  watch_system_updates : mises à jour du système, redémarrage en attente
  domain_access.watch_protection : Nextcloud ouvert sur Internet freine bien les essais en rafale (chaque heure)
  nextcloud_settings.keep_deleted_files : corbeille de Nextcloud gardée 30 jours au moins (chaque heure, sauf choix de l'admin)
  nextcloud_settings.start_empty : nouveaux comptes Nextcloud sans fichiers d'exemple, avec le « Lis-moi » (une fois)
  tool_addresses.watch : adresses à part qui manquent, créées si la clé Tailscale est là (chaque heure)
  SCHEDULE : ce qui tourne, et à quelle fréquence
  steps_for : ce qui tourne à un tour donné
  watch_forever : la boucle, un tour toutes les 15 secondes
  _watch_plugs : disques branchés cherchés quand Linux annonce un branchement (block_events), sinon toutes les 10 minutes
  interne : _follow_app_update, _watch_inactive_accounts
"""

import time

import config
from host import commands
from services import (
    antivirus,
    antivirus_disks,
    app_update,
    auto_disks,
    background_tasks,
    backup_drill,
    backups,
    bay_leds,
    block_events,
    chores,
    cloud_quota,
    data_lock,
    disk_browser,
    disk_health,
    disk_maintenance,
    disk_sleep,
    dns_update,
    domain_access,
    files_source,
    guest_network,
    heartbeat,
    heat_watch,
    heavy_hours_jellyfin,
    mass_deletion,
    measurements,
    nextcloud_accounts,
    nextcloud_disk_scan,
    nextcloud_my_folders,
    nextcloud_settings,
    notifications,
    page_watch,
    papers,
    papers_mail,
    photos,
    photos_links,
    photos_showcase,
    power,
    power_saving,
    price_watch,
    public_mode,
    raid_watch,
    restart_policy,
    server_screen,
    tool_addresses,
    tool_auto_update,
    tool_energy,
    tool_updates,
    tools,
    video_library,
    video_player,
    weekly_digest,
    workshop,
    workshop_loans,
    workshop_stock,
)
from version import VERSION

WATCH_STATE = {
    "full_disks": set(),
    "failures": {},
    "restart_reported": False,
    "update_reported": None,
    "last_purge": 0,
    "last_nc_link": 0,
}


def watch_power():
    on_mains, battery, state, source = power.read_power()
    previous_value = power.POWER_STATE["mains"]
    power.POWER_STATE.update(battery=battery, state=state, source=source)
    if on_mains is None:
        return
    power.POWER_STATE["mains"] = on_mains
    name = measurements.server_name()
    on_ups = source == "ups"
    if previous_value is True and not on_mains:
        where = "sur l'onduleur" if on_ups else "sur batterie"
        notifications.send(
            "power",
            "Coupure de courant",
            f"{name} tourne {where} ({battery} %). Il s'éteindra proprement avant qu'elle soit vide.",
            "/#/systeme",
            family="power",
        )
    elif previous_value is False and on_mains:
        if power.POWER_STATE["shutdown_planned"]:
            commands.run_action("cancel_battery_shutdown")
            power.POWER_STATE["shutdown_planned"] = False
        notifications.send(
            "power",
            "Courant revenu",
            f"{name} est de nouveau sur secteur ({battery} %).",
            "/#/systeme",
            family="power",
        )
    if (
        power.low_battery(on_mains, battery, state, source, config.BATTERY_THRESHOLD)
        and not power.POWER_STATE["shutdown_planned"]
    ):
        power.POWER_STATE["shutdown_planned"] = True
        after = (
            "Il se rallumera tout seul quand le courant reviendra."
            if on_ups
            else "Rallume-le avec son bouton quand le courant est revenu."
        )
        notifications.send(
            "power",
            "Batterie faible : arrêt dans 1 minute",
            f"{name} s'éteint proprement pour protéger les disques. {after}",
            "/#/systeme",
            family="power",
        )
        # Avec un onduleur, l'arrêt passe par NUT : l'onduleur coupe ensuite sa prise, puis la rallume au
        # retour du courant, ce qui rallume le serveur (BIOS : « After Power Loss → Power On »).
        commands.run_action("ups_shutdown" if on_ups else "battery_shutdown")


def watch_space():
    paths = {"/": "Disque système", "/srv/data": "Disque de données"}
    for name, path in files_source.known_disks().items():
        if files_source.is_mounted(path):
            paths[path] = name
    for path, usage_entry in measurements.disk_space(list(paths)).items():
        percent = 100 * usage_entry["used"] / max(1, usage_entry["total"])
        if percent >= 90 and path not in WATCH_STATE["full_disks"]:
            WATCH_STATE["full_disks"].add(path)
            notifications.send(
                "disk_full",
                f"{paths.get(path, path)} presque plein",
                f"Rempli à {round(percent)} %. Fais de la place, ou vide la corbeille.",
                "/#/disques",
                family="disk",
            )
        elif percent < 85:
            WATCH_STATE["full_disks"].discard(path)


def _watch_plugs():
    block_events.start()
    if block_events.due():
        auto_disks.scan_disks()


def watch_tools():
    running = {task.get("tool") for task in background_tasks.TASKS.values() if task["state"] == "running"}
    for tool in tools.list_tools():
        pid = tool["id"]
        problem = tool["state"] in ("down", "partial") and pid not in running
        failures = WATCH_STATE["failures"].get(pid, 0)
        if problem:
            WATCH_STATE["failures"][pid] = failures + 1
            if failures + 1 == 2:  # deux passages de suite (2 minutes) : ce n'est pas un simple redémarrage
                notifications.send(
                    "tool_down",
                    f"{tool['name']} en panne",
                    "Ouvre l'Établi et essaie « Redémarrer ».",
                    "/#/outils",
                    family="tool",
                )
        else:
            if failures >= 2 and tool["state"] == "active":
                notifications.send("tool_down", f"{tool['name']} est reparti", "", "/#/outils", family="tool")
            WATCH_STATE["failures"].pop(pid, None)


def watch_system_updates():
    if commands.run_action("restart_required")[0] == 0:
        if not WATCH_STATE["restart_reported"]:
            WATCH_STATE["restart_reported"] = True
            auto = restart_policy.current_mode()["mode"] == "auto"
            notifications.send(
                "updates", "Redémarrage en attente", restart_policy.message(auto), "/#/systeme", family="system"
            )
    else:
        WATCH_STATE["restart_reported"] = False
    if config.REPOSITORY:
        latest = app_update.latest_release(config.REPOSITORY)
        if (
            latest
            and app_update.is_newer(VERSION, latest["version"])
            and WATCH_STATE["update_reported"] != latest["version"]
        ):
            WATCH_STATE["update_reported"] = latest["version"]
            notifications.send(
                "updates",
                f"Appli Jabba {latest['version']} disponible",
                "Installe-la depuis l'écran Système.",
                "/#/systeme",
                family="app",
            )


def _follow_app_update():
    """La mise à jour de l'appli en cours : son résultat, signalé une fois."""
    current = app_update.CURRENT_UPDATE
    if current["unit"] and not current["reported"]:
        app_update.update_state()


def _watch_inactive_accounts():
    public_mode.watch_inactive_accounts(commands.occ, nextcloud_accounts.accounts)


# Ce qui tourne, et tous les combien de tours (un tour = 15 secondes) : 1 = à chaque tour,
# 4 = chaque minute, 8 = toutes les 2 minutes, 40 = toutes les 10 minutes, 240 = chaque heure.
SCHEDULE = {
    1: [_watch_plugs],
    4: [
        backups.watch_backups,
        video_player.clean_up,
        _follow_app_update,
        watch_power,
        watch_space,
        watch_tools,
        heat_watch.watch,
        heartbeat.watch,
        antivirus.watch_deposits,
        antivirus_disks.watch,
        disk_sleep.watch,
        raid_watch.watch,
        bay_leds.watch,
        data_lock.watch,
        tool_energy.watch_immich,
        tool_auto_update.watch,
        papers.watch,
        page_watch.watch,
        guest_network.sync_guest_tools,
        guest_network.apply_firewall,
        guest_network.watch_locks,
        app_update.watch_rollback,
    ],
    8: [nextcloud_accounts.watch_signups, photos.arrivals, photos_showcase.watch],
    40: [
        auto_disks.link_disks_to_nextcloud,
        nextcloud_disk_scan.quiet_mounts,
        disk_health.watch_disk_health,
        antivirus.install_by_default,
        workshop.watch_reminders,
        workshop_stock.watch_stock,
        workshop_stock.watch_warranty,
        workshop_stock.watch_maintenance,
        workshop_loans.watch_loans,
        price_watch.watch,
        papers_mail.watch,
        chores.watch,
        weekly_digest.watch,
        video_library.watch,
        dns_update.watch,
        disk_maintenance.watch_fragmentation,
        mass_deletion.watch_mass_deletion,
        tool_updates.watch_tool_updates,
        cloud_quota.watch,
        _watch_inactive_accounts,
    ],
    240: [
        watch_system_updates,
        tool_addresses.watch,
        heavy_hours_jellyfin.watch,
        tool_energy.watch_jellyfin,
        domain_access.watch_protection,
        nextcloud_settings.keep_deleted_files,
        nextcloud_settings.start_empty,
        nextcloud_my_folders.watch,
        backup_drill.watch,
        papers.purge_private_trash,
        photos.watch,
        photos_links.watch,
        server_screen.watch,
        power_saving.watch,
    ],
}


def steps_for(tick, now):
    """Ce qui tourne à ce tour-ci (le premier tour fait tout), plus la purge des corbeilles une fois par jour."""
    steps = [step for every, todo in SCHEDULE.items() if tick % every == 0 for step in todo]
    if now - WATCH_STATE["last_purge"] > 86400:
        WATCH_STATE["last_purge"] = now
        steps.append(disk_browser.purge_old_trash)
    return steps


def watch_forever():
    if config.DEMO:
        return
    tick = 0
    while True:
        for step in steps_for(tick, time.time()):
            try:
                step()
            except Exception as error:  # noqa: BLE001 — la surveillance ne s'arrête jamais
                print("surveillance:", step.__name__, error, flush=True)
        tick += 1
        time.sleep(15)
