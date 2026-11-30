# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul gesicht: Jarvis erkennt, wer vor der Kamera sitzt – für die Begrüßung und den Ton. Standardmäßig AUS.

WICHTIG: Das ist KOMFORT, KEINE ANMELDUNG. Ein Foto des Gesichts genügt, um die Erkennung zu täuschen. Deshalb
schaltet sie in Jarvis nichts frei: keine Freigabe, keine Einstellung, keinen Zugriff. (Der Max-Klon hat das
Gesicht als Teil der Erschaffer-Prüfung benutzt; das wird bewusst nicht übernommen.)

Datenschutz (Gesichtsdaten sind biometrische Daten):
- Die Erkennung läuft im Browser (face-api.js, MIT-Lizenz, liegt in web/vendor/faceapi). Kein Foto verlässt den PC
  und kein Foto wird gespeichert.
- Gespeichert werden nur Merkmalswerte (128 Zahlen je Aufnahme) in daten/gesichter.json, nur auf diesem PC. Zu jeder
  Aufnahme kann der Winkel stehen (frontal, links, rechts), damit auch ein seitlich gesehenes Gesicht erkannt wird.
- Anlernen nur mit Name und ausdrücklich per Knopf. Löschen jederzeit (einzeln oder alles).
- Nie an eine KI, nie ins Internet.
"""
import datetime
import math
import os
import re
import threading

from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "gesicht"
TITEL = "Gesicht"
OPTIONEN = [
    Option("gesicht_an", "bool", False, "sehen", "Gesichtserkennung (Komfort)",
           "Jarvis erkennt angelernte Personen für die Begrüßung. Schaltet nichts frei. Nur Merkmalswerte werden "
           "gespeichert, keine Fotos, nur auf diesem PC."),
]
LAENGE = 128
MAX_PERSONEN = 10
MAX_AUFNAHMEN = 10        # captures without an angle (chat page, data from before the angles)
WINKEL = ("frontal", "links", "rechts")       # "links"/"rechts": head turned half to the person's own left/right
MAX_JE_WINKEL = 6
SCHWELLE = 0.5            # strenger als der übliche Wert 0.6: lieber „unbekannt“ als falsch erkannt
FREMD = 0.6               # only beyond this distance a face is clearly nobody known; in between it is "not sure"
NAME_RE = re.compile(r"^[\wäöüÄÖÜß .\-]{1,40}$")


def deskriptor_pruefen(d):
    if not isinstance(d, list) or len(d) != LAENGE:
        raise JarvisFehler(400, "Merkmalswerte müssen eine Liste mit 128 Zahlen sein.")
    out = []
    for v in d:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 2:
            raise JarvisFehler(400, "Ungültige Merkmalswerte.")
        out.append(round(float(v), 6))
    return out


def abstand(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def winkel_liste(p):
    """One angle ("" = unknown) per capture of a person. Older data has no "winkel" entry at all."""
    w = p.get("winkel")
    w = w if isinstance(w, list) else []
    return [w[i] if i < len(w) and w[i] in WINKEL else "" for i in range(len(p["aufnahmen"]))]


class Gesicht(object):
    def __init__(self, app):
        self.app = app
        self.pfad = os.path.join(app.daten, "gesichter.json")
        self.sperre = threading.Lock()

    def _laden(self):
        d = dateien.json_lesen(self.pfad, {}, protokoll.fehler)
        personen = d.get("personen") if isinstance(d, dict) else None
        return [p for p in personen or [] if isinstance(p, dict) and isinstance(p.get("name"), str)
                and isinstance(p.get("aufnahmen"), list)]

    def _an(self):
        if not self.app.einstellungen.wert("gesicht_an"):
            raise JarvisFehler(409, "Gesichtserkennung ist ausgeschaltet.")

    def liste(self):
        return [{"name": p["name"], "aufnahmen": len(p["aufnahmen"]), "erstellt": p.get("erstellt", ""),
                 "winkel": {w: winkel_liste(p).count(w) for w in WINKEL}} for p in self._laden()]

    def anlernen(self, name, d, winkel=""):
        self._an()
        name = re.sub(r"\s+", " ", str(name or "")).strip()
        if not NAME_RE.match(name):
            raise JarvisFehler(400, "Bitte einen Namen (Buchstaben, Ziffern, Leerzeichen).")
        d = deskriptor_pruefen(d)
        winkel = winkel or ""
        if winkel and winkel not in WINKEL:
            raise JarvisFehler(400, "Unbekannter Winkel (frontal, links oder rechts).")
        with self.sperre:
            personen = self._laden()
            p = next((x for x in personen if x["name"].lower() == name.lower()), None)
            if p is None:
                if len(personen) >= MAX_PERSONEN:
                    raise JarvisFehler(400, "Höchstens %d Personen." % MAX_PERSONEN)
                p = {"name": name, "aufnahmen": [], "erstellt": datetime.date.today().isoformat()}
                personen.append(p)
            paare = list(zip(p["aufnahmen"], winkel_liste(p))) + [(d, winkel)]
            # full: only the oldest capture of the same angle goes, so a new angle never pushes out another one
            gleiche = [i for i, (_, w) in enumerate(paare) if w == winkel]
            weg = set(gleiche[:-(MAX_JE_WINKEL if winkel else MAX_AUFNAHMEN)])
            paare = [x for i, x in enumerate(paare) if i not in weg]
            p["aufnahmen"], p["winkel"] = [a for a, _ in paare], [w for _, w in paare]
            dateien.json_schreiben(self.pfad, {"personen": personen})
            return {"name": p["name"], "aufnahmen": len(paare), "winkel": winkel,
                    "im_winkel": p["winkel"].count(winkel)}

    def erkennen(self, d):
        self._an()
        d = deskriptor_pruefen(d)
        bester, wert, winkel = None, None, ""
        for p in self._laden():
            for a, w in zip(p["aufnahmen"], winkel_liste(p)):
                if isinstance(a, list) and len(a) == LAENGE:
                    x = abstand(d, a)
                    if wert is None or x < wert:
                        bester, wert, winkel = p["name"], x, w
        name = bester if wert is not None and wert <= SCHWELLE else None
        # "winkel": angle of the closest capture, also without a match (diagnostic log of the room watcher)
        return {"name": name, "abstand": round(wert, 3) if wert is not None else None, "winkel": winkel,
                "fremd": wert is None or wert > FREMD}

    def loeschen(self, name=None):
        with self.sperre:
            personen = self._laden()
            bleibt = [] if name is None else [p for p in personen if p["name"].lower() != str(name).lower()]
            dateien.json_schreiben(self.pfad, {"personen": bleibt})
            return len(personen) - len(bleibt)


def einrichten(app):
    ge = Gesicht(app)
    app.dienste["gesicht"] = ge

    def loeschen(a):
        if a.daten.get("alle") is True:
            return {"ok": True, "geloescht": ge.loeschen()}
        name = a.daten.get("name")
        if not isinstance(name, str):
            raise JarvisFehler(400, "Name fehlt.")
        return {"ok": True, "geloescht": ge.loeschen(name)}

    app.route("GET", "/api/gesicht", lambda a: {"ok": True, "an": app.einstellungen.wert("gesicht_an"),
                                                "winkel_moeglich": list(WINKEL), "personen": ge.liste()})
    app.route("POST", "/api/gesicht/anlernen", lambda a: dict(
        ge.anlernen(a.daten.get("name"), a.daten.get("deskriptor"), a.daten.get("winkel")), ok=True))
    app.route("POST", "/api/gesicht/erkennen", lambda a: dict(ge.erkennen(a.daten.get("deskriptor")), ok=True))
    app.route("POST", "/api/gesicht/loeschen", loeschen)
