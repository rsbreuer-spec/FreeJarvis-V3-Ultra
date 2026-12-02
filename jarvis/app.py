# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Die App: hält Einstellungen und Routen zusammen und lädt die Module.

Ein Modul ist eine Python-Datei in jarvis/module/ mit
    NAME = "kurzname"
    TITEL = "Anzeigename"
    OPTIONEN = [Option(...), ...]          # eigene Einstellungen (optional)
    def einrichten(app): ...               # Routen anmelden: app.route("GET", "/api/...", funktion)
Vorlage: jarvis/module/_vorlage.py

Plugins (Ordner plugins/, siehe jarvis/kern/plugins.py und docs/PLUGINS.md) bringen eigene Module und Oberflächen mit.
Aktive Plugin-Module werden nach den eingebauten geladen. Ein fehlerhaftes Plugin wird übersprungen.
"""
import importlib

from . import VERSION
import os

from .kern import optionen, pfade, protokoll
from .kern.geraete import Geraete
from .kern.freigaben import Freigaben
from .kern.einstellungen import Speicher
from .kern.http import Server
from .kern.plugins import Plugins

# Reihenfolge zählt: chat nutzt die Dienste der Module davor (kosten, gedaechtnis, wetter, befehle, bots).
STANDARD_MODULE = ("system", "geraete", "ki", "kosten", "kette", "gedaechtnis", "wetter", "welt", "homeassistant", "befehle", "websuche",
                   "mail",
                   "pc", "stimme", "hoeren", "sehen", "gesicht", "gesten", "fenster", "bilder", "bots", "missionen", "faehigkeiten",
                   "twitch", "workflows", "fragerunde", "chat", "zeitplaene", "datenschutz", "erweiterungen", "einrichtung",
                   "netzwerk", "stimmprofil")


class App(object):
    def __init__(self, daten_ordner=None, module=STANDARD_MODULE, plugins=None):
        self.version = VERSION
        self.daten = pfade.daten_ordner(daten_ordner)
        self.routen = {}
        self.grenzen = {}          # eigene Höchstgröße des Anfrage-Inhalts je Route (Standard 1 MB)
        self.module = []
        self.dienste = {}          # Module stellen sich gegenseitig Dienste bereit, z. B. dienste["kosten"]
        self.freigaben = Freigaben()   # Klick-Freigaben durch den Menschen (PC, Agenten …)
        self.hintergrund = []          # Funktionen, die nach dem Start in eigenen Threads laufen (z. B. Zeitpläne)
        self.geraete = Geraete(os.path.join(self.daten, "geraete.json"))   # gekoppelte Handys/PCs (Heimnetz)
        self.bei_aenderung = []        # Funktionen(geänderte Schlüssel), nach jeder gespeicherten Einstellungsänderung
        self.heimnetz = None           # Infos zum HTTPS-Zugang, wenn er läuft (siehe module/geraete.heimnetz_starten)
        self.neustart = None            # wird vom Start (__main__) gesetzt: Jarvis neu starten
        self.neustart_noetig = False
        self.plugins = Plugins(self.daten, VERSION)
        geladen = [importlib.import_module("jarvis.module." + m) for m in module]
        # Plugins nur beim echten Start (Standard) oder wenn ausdrücklich gewünscht (Tests)
        plugin_module = self.plugins.module_laden() if (plugins if plugins is not None else module == STANDARD_MODULE) else []
        alle_optionen = list(optionen.KERN)
        for m in geladen:
            alle_optionen.extend(getattr(m, "OPTIONEN", []))
        for p, m in plugin_module:
            for o in getattr(m, "OPTIONEN", []):
                if any(x.schluessel == o.schluessel for x in alle_optionen):
                    self.plugins.bericht.append("Plugin %s: Einstellung %s gibt es schon, übersprungen." % (p["id"], o.schluessel))
                    continue
                alle_optionen.append(o)
        # Oberflächen aus Plugins werden wählbar
        ober = next(o for o in alle_optionen if o.schluessel == "oberflaeche")
        ober.wahl = list(optionen.OBERFLAECHEN) + [o["id"] for o in self.plugins.oberflaechen()]
        self.einstellungen = Speicher(alle_optionen, self.daten, melden=protokoll.fehler)
        protokoll.einrichten(self.daten, self.einstellungen.geheime_werte)
        for m in geladen:
            m.einrichten(self)
            self.module.append({"name": m.NAME, "titel": getattr(m, "TITEL", m.NAME)})
        for p, m in plugin_module:
            try:
                m.einrichten(self)
                self.module.append({"name": "plugin:" + p["id"], "titel": p["name"] + " (Plugin)"})
            except Exception as e:
                self.plugins.geladen[p["id"]] = {"modul": None, "fehler": "Fehler beim Einrichten: %s" % str(e)[:200]}
                self.plugins.bericht.append("Plugin %s: Fehler beim Einrichten: %s" % (p["id"], e))
                protokoll.fehler("Plugin %s: Fehler beim Einrichten: %s" % (p["id"], e))

    def route(self, methode, pfad, funktion, max_koerper=None):
        if methode not in ("GET", "POST"):
            raise ValueError("Nur GET und POST")
        if not pfad.startswith("/api/"):
            raise ValueError("Routen beginnen mit /api/")
        if (methode, pfad) in self.routen:
            raise ValueError("Route doppelt: %s %s" % (methode, pfad))
        self.routen[(methode, pfad)] = funktion
        if max_koerper:
            self.grenzen[(methode, pfad)] = int(max_koerper)

    def hintergrund_starten(self):
        """Startet die Hintergrund-Aufgaben der Module. Nur der echte Start ruft das auf, Tests nicht."""
        import threading
        for fn in self.hintergrund:
            threading.Thread(target=fn, daemon=True, name="jarvis-" + getattr(fn, "__name__", "hintergrund")).start()

    def server(self, port=5050, versuche=10, host="127.0.0.1"):
        """Startet auf dem ersten freien Port ab `port` (0 = beliebiger freier Port, für Tests)."""
        letzter = None
        for p in ([0] if port == 0 else range(port, port + versuche)):
            try:
                return Server((host, p), self)
            except OSError as e:
                letzter = e
        raise OSError("Kein freier Port zwischen %d und %d. Läuft Jarvis schon? (%s)"
                      % (port, port + versuche - 1, letzter))
