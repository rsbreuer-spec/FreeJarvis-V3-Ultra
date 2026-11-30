# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul erweiterungen: Updates und Plugins verwalten (Einstellungen → Updates & Plugins).

Alles hier geht nur am PC selbst, nie über das Heimnetz. Ausnahme: die Listen der Plugin-Oberflächen und der
Plugin-Skripte der Zentrale (nur lesen), damit die Zentrale auch auf dem Handy vollständig ist.
Siehe jarvis/kern/plugins.py und jarvis/kern/update.py.
"""
from jarvis.kern import plugins as pl
from jarvis.kern import update as up
from jarvis.kern.http import JarvisFehler

NAME = "erweiterungen"
TITEL = "Updates & Plugins"
OPTIONEN = []


def einrichten(app):
    pg = app.plugins

    def nur_am_pc(a):
        if a.heimnetz or a.geraet is not None:
            raise JarvisFehler(403, "Updates und Plugins lassen sich nur am PC verwalten.")

    def liste(a):
        nur_am_pc(a)
        return {"ok": True, "plugins": pg.liste(), "bericht": pg.bericht, "ordner": pl.ordner(),
                "neustart": bool(getattr(app, "neustart_noetig", False)), "version": app.version,
                "neustart_moeglich": bool(getattr(app, "neustart", None))}

    def oberflaechen(a):
        return {"ok": True, "oberflaechen": [o for o in pg.oberflaechen() if pg.geladen.get(o["plugin"], {}).get("fehler", "") == ""
                                             and o["id"] in app.einstellungen.optionen["oberflaeche"].wahl]}

    def zentrale(a):
        return {"ok": True, "skripte": pg.zentrale_skripte()}

    def fehler(f):
        return 400, {"ok": False, "fehler": str(f)}

    def installieren(a):
        nur_am_pc(a)
        try:
            m = pg.installieren(pl.b64_lesen(a.daten.get("datei"), pl.MAX_ZIP))
        except pl.PluginFehler as e:
            return fehler(e)
        except OSError as e:
            return fehler("Der Plugin-Ordner ist nicht beschreibbar (%s)." % e.__class__.__name__)
        return {"ok": True, "plugin": m}

    def schalten(a):
        nur_am_pc(a)
        try:
            pg.schalten(str(a.daten.get("id") or ""), a.daten.get("an") is True, a.daten.get("bestaetigt") is True)
        except pl.PluginFehler as e:
            return fehler(e)
        app.neustart_noetig = True
        return {"ok": True, "neustart": True}

    def entfernen(a):
        nur_am_pc(a)
        try:
            pg.entfernen(str(a.daten.get("id") or ""))
        except pl.PluginFehler as e:
            return fehler(e)
        app.neustart_noetig = True
        return {"ok": True, "neustart": True}

    def update_pruefen(a):
        nur_am_pc(a)
        try:
            p = up.pruefen(pl.b64_lesen(a.daten.get("datei"), up.MAX_UPDATE), app.version)
        except (up.UpdateFehler, pl.PluginFehler) as e:
            return fehler(e)
        return {"ok": True, "version": p["version"], "dateien": p["dateien"], "sha256": p["sha256"], "gleich": p["gleich"],
                "jetzt": app.version}

    def update_installieren(a):
        nur_am_pc(a)
        if a.daten.get("bestaetigt") is not True:
            return fehler("Bitte bestätige das Update.")
        try:
            b = up.installieren(pl.b64_lesen(a.daten.get("datei"), up.MAX_UPDATE), app.version)
        except (up.UpdateFehler, pl.PluginFehler) as e:
            return fehler(e)
        except OSError as e:
            return fehler("Der Programmordner ist nicht beschreibbar (%s). Bei Docker: neues Paket entpacken und "
                          "„docker compose build“ ausführen." % e.__class__.__name__)
        app.neustart_noetig = True
        return {"ok": True, "version": b["version"], "sicherung": b["sicherung"], "neustart": True}

    def neustart(a):
        nur_am_pc(a)
        fn = getattr(app, "neustart", None)
        if not fn:
            return 409, {"ok": False, "fehler": "Neu starten geht hier nicht automatisch. Bitte Jarvis beenden und neu starten."}
        fn()
        return {"ok": True}

    app.route("GET", "/api/plugins", liste)
    app.route("GET", "/api/plugins/oberflaechen", oberflaechen)
    app.route("GET", "/api/plugins/zentrale", zentrale)
    app.route("POST", "/api/plugins/installieren", installieren, max_koerper=36_000_000)
    app.route("POST", "/api/plugins/schalten", schalten)
    app.route("POST", "/api/plugins/entfernen", entfernen)
    app.route("POST", "/api/update/pruefen", update_pruefen, max_koerper=110_000_000)
    app.route("POST", "/api/update/installieren", update_installieren, max_koerper=110_000_000)
    app.route("POST", "/api/system/neustart", neustart)
