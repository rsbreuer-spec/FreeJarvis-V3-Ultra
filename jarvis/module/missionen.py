# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul missionen: Aufträge, die Jarvis als Agent Schritt für Schritt mit Werkzeugen abarbeitet.

Starten: im Chat „Mission: Recherchiere … und schreib einen Bericht“ (auch „Auftrag: …“) oder POST /api/missionen.
Jede Mission bekommt einen eigenen Arbeitsordner unter daten/arbeit/ (Datum_Titel). Dort darf der Agent frei
schreiben – nirgends sonst. Jeder Schritt wird gespeichert (daten/missionen/<id>.json) und ist später im
Workflow-Studio sichtbar.

Datenschutz wie im Chat: Strikt lokal und Privat-Weiche gelten für den Auftrag. Eine Cloud-Mission bekommt kein
Gedächtnis (außer freigegeben), keine Dateiinhalte vom PC (außer freigegeben) und gibt lokal nichts an Cloud-Bots.
"""
import datetime
import os
import re
import threading
import uuid

from jarvis.agenten import schleife
from jarvis.ki import anbieter, weiche
from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import Abgebrochen, JarvisFehler

NAME = "missionen"
TITEL = "Missionen"
G = "agenten"
OPTIONEN = [
    Option("agent_max_schritte", "int", 12, G, "Wie viele Arbeitsschritte höchstens",
           "Ein Schritt ist einmal überlegen und etwas tun, z. B. im Web suchen oder eine Datei schreiben. Mehr Schritte "
           "schaffen größere Aufgaben, dauern aber länger. 12 reicht für die meisten Aufträge.",
           minimum=1, maximum=30, regler=(1, "Schritte")),
    Option("agent_max_minuten", "int", 20, G, "Wie lange höchstens",
           "Danach hört Jarvis auf, auch wenn der Auftrag nicht fertig ist. Eine lokale KI wie Bonsai braucht je "
           "Schritt oft eine Minute oder länger, dafür kostet sie nichts. 20 Minuten sind ein guter Wert.",
           minimum=1, maximum=120, regler=(1, "min")),
    Option("agent_modus", "wahl", "auto", G, "Wie die KI Werkzeuge bedient",
           "Technische Einstellung, „automatisch“ passt fast immer. Nur ändern, wenn ein Modell in Missionen nichts tut: "
           "„nur Textbefehle“ funktioniert mit jedem Modell.", wahl=["auto", "nativ", "steuerzeilen"],
           namen={"auto": "automatisch", "nativ": "nur direkte Aufrufe", "steuerzeilen": "nur Textbefehle"}),
    Option("agent_max_eur", "float", 0.5, G, "Kostengrenze je Mission (nur Cloud-KI)",
           "Gilt, wenn eine KI aus dem Internet die Mission bearbeitet: Ist der Betrag erreicht, hört Jarvis auf. Die "
           "lokale KI kostet nichts. 0 = keine eigene Grenze, dann zählt nur das Monatslimit unter „Kosten“.",
           minimum=0.0, maximum=20.0, regler=(0.1, "€")),
]
ID_RE = re.compile(r"^[0-9a-f]{32}$")
START_RE = re.compile(r"^\s*(?:mission|auftrag)\s*:\s*(.+)$", re.I | re.S)


def _slug(text):
    t = re.sub(r"[^a-z0-9äöüß]+", "-", text.lower()).strip("-")
    return (t[:40].rstrip("-") or "mission").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


class Missionen(object):
    def __init__(self, app):
        self.app = app
        self.ordner = os.path.join(app.daten, "missionen")
        self.arbeit = os.path.join(app.daten, "arbeit")
        self.laufend = {}
        self.sperre = threading.Lock()

    def _pfad(self, mid):
        if not ID_RE.match(mid or ""):
            raise JarvisFehler(400, "Ungültige Missions-Kennung.")
        return os.path.join(self.ordner, mid + ".json")

    def laden(self, mid):
        d = dateien.json_lesen(self._pfad(mid), None, protokoll.fehler)
        return d if isinstance(d, dict) else None

    def liste(self):
        out = []
        if os.path.isdir(self.ordner):
            for n in os.listdir(self.ordner):
                if n.endswith(".json") and ID_RE.match(n[:-5]):
                    d = self.laden(n[:-5])
                    if d:
                        out.append({k: d.get(k) for k in ("id", "auftrag", "start", "status", "cloud", "ordner")})
        with self.sperre:
            for mid in self.laufend:
                for e in out:
                    if e["id"] == mid:
                        e["status"] = "laeuft"
        return sorted(out, key=lambda e: e.get("start") or "", reverse=True)

    def stoppen(self, mid):
        with self.sperre:
            ev = self.laufend.get(mid)
        if ev:
            ev.set()
        return bool(ev)

    def fuehren(self, auftrag, senden, erzwingen=False, bot=None):
        """Führt eine Mission aus und streamt die Schritte. Gibt (status, zusammenfassung, cloud) zurück.
        bot: Ein Bot arbeitet die Mission mit SEINER KI und NUR seinen freigegebenen Werkzeugen ab."""
        s = self.app.einstellungen.alle()
        team = self.app.dienste.get("bots")
        if bot is not None and team:
            s = team.einstellungen_fuer(s, bot)
        s = dict(s, _auftrag=True)                        # local models may think during missions (setting "denken")
        a, modell, gruende, fehler = weiche.ziel(s, auftrag, erzwingen)
        if fehler:
            senden({"t": "fehler", "text": fehler})
            return "fehler", fehler, False
        cloud = anbieter.ist_cloud(s, a)
        mid = uuid.uuid4().hex
        jetzt = datetime.datetime.now()
        ordnername = "%s_%s" % (jetzt.strftime("%Y-%m-%d_%H%M"), _slug(auftrag))
        ktx = schleife.Kontext(self.app, s, senden, cloud, os.path.join(self.arbeit, ordnername), privat=bool(gruende))
        grenzen = {"schritte": s["agent_max_schritte"], "minuten": s["agent_max_minuten"], "modus": s["agent_modus"]}
        eur = s["agent_max_eur"]
        if bot is not None:
            grenzen["werkzeuge"] = sorted(team.werkzeuge_fuer(bot))
            grenzen["rolle"] = "Du arbeitest als Bot %s. Rolle: %s. %s" % (bot["name"], bot.get("rolle") or "Helfer",
                                                                             bot.get("auftrag") or "")
            if bot.get("max_eur"):
                eur = min(eur or bot["max_eur"], bot["max_eur"])
        kosten = self.app.dienste.get("kosten")
        grenzen.update(eur=eur, usd=kosten.usd_von(eur) if kosten else eur)
        stopp = threading.Event()
        schritte = []
        akte = {"id": mid, "bot": bot["name"] if bot else "", "auftrag": auftrag[:2000], "start": jetzt.isoformat(timespec="seconds"), "status": "laeuft",
                "anbieter": a, "modell": modell, "cloud": cloud, "privat": bool(gruende), "ordner": ordnername,
                "schritte": schritte}
        with self.sperre:
            self.laufend[mid] = stopp
        if gruende:
            senden({"t": "privat", "weiter": "lokal", "gruende": gruende, "modell": modell})
        senden({"t": "mission", "phase": "start", "id": mid, "auftrag": auftrag[:200], "anbieter": a, "modell": modell,
                "bot": bot["name"] if bot else "",
                "cloud": cloud, "ordner": ordnername, "werkzeuge": [w.name for w in schleife.verfuegbar(ktx, grenzen.get("werkzeuge"))],
                "grenzen": grenzen})
        status, zusammenfassung = "fehler", "Abgebrochen."
        try:
            status, zusammenfassung = schleife.ausfuehren(self.app, s, a, modell, auftrag, senden, ktx, grenzen, stopp, schritte)
        except Abgebrochen:
            status, zusammenfassung = "gestoppt", "Verbindung zum Browser getrennt."
            raise
        finally:
            with self.sperre:
                self.laufend.pop(mid, None)
            akte.update(status=status, zusammenfassung=zusammenfassung, ende=datetime.datetime.now().isoformat(timespec="seconds"),
                        dateien=sorted(ktx.dateien))
            try:
                os.makedirs(self.ordner, exist_ok=True)
                dateien.json_schreiben(self._pfad(mid), akte)
            except OSError as e:
                protokoll.fehler("Mission konnte nicht gespeichert werden: %s" % e)
        senden({"t": "mission", "phase": "ende", "id": mid, "status": status, "zusammenfassung": zusammenfassung,
                "dateien": sorted(ktx.dateien), "ordner": ordnername})
        return status, zusammenfassung, cloud


def einrichten(app):
    m = Missionen(app)
    app.dienste["missionen"] = m

    def starten(a):
        auftrag = a.daten.get("auftrag")
        if not isinstance(auftrag, str) or not auftrag.strip() or len(auftrag) > 4000:
            raise JarvisFehler(400, "Auftrag fehlt oder ist zu lang (höchstens 4000 Zeichen).")
        senden = a.strom()
        try:
            m.fuehren(auftrag.strip(), senden, a.daten.get("erzwingen_cloud") is True)
        except Abgebrochen:
            pass
        return None

    def stopp(a):
        mid = a.daten.get("id")
        if not isinstance(mid, str) or not ID_RE.match(mid):
            raise JarvisFehler(400, "Ungültige Missions-Kennung.")
        return {"ok": m.stoppen(mid)}

    def details(a):
        d = m.laden(a.query.get("id") or "")
        if d is None:
            raise JarvisFehler(404, "Mission nicht gefunden.")
        return {"ok": True, "mission": d}

    app.route("POST", "/api/missionen", starten)
    app.route("POST", "/api/missionen/stopp", stopp)
    app.route("GET", "/api/missionen", lambda a: {"ok": True, "missionen": m.liste()})
    app.route("GET", "/api/missionen/details", details)
