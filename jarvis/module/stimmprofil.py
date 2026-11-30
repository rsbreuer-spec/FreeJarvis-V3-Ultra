# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul stimmprofil: "Nur auf meine Stimme reagieren" für das Weckwort. Standardmäßig an, wirkt erst mit Profil.

Das Profil entsteht im Browser (Einrichtung, plugins/geminilive/web/weckwort-lernen.js und weckwort-verifier.js):
Merkmalszahlen von „Hey Jarvis“, gesprochen vom Nutzer, mit denen jeder spätere Treffer verglichen wird. Hier wird das
Profil nur geprüft, gespeichert und zurückgegeben.

Datenschutz (Stimmmerkmale sind biometrische Daten):
- Ton kommt nie hier an. Gespeichert werden nur Zahlen in daten/stimmprofil.json.
- Lesen, Anlernen und Löschen nur am PC. Nie an eine KI, nie ins Internet.

Das ist KOMFORT, KEINE ANMELDUNG: Eine Aufnahme deiner Stimme oder eine sehr ähnliche Stimme kommt durch.
"""
import base64
import datetime
import math
import os
import secrets
import threading

from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "stimmprofil"
TITEL = "Stimmprofil"
OPTION = "weckwort_nur_meine_stimme"
OPTIONEN = [
    Option(OPTION, "bool", True, "geminilive", "Weckwort: Nur auf meine Stimme reagieren",
           "„Hey Jarvis“ zählt nur, wenn die Stimme zu deinem Stimmprofil passt. Wirkt, sobald du unter Einrichtung → "
           "„Weckwort: nur deine Stimme“ eingesprochen hast; ohne Profil reagiert Jarvis auf jede Stimme. Das ist "
           "Komfort, keine Anmeldung."),
]
MERKMALE = 96                       # numbers per embedding
LAENGE = 12 * MERKMALE              # bytes per stored example (weckwort-verifier.js)
MAX_VORLAGEN = 200


def _zahl(wert, grenze):
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert) and abs(wert) <= grenze


def modell_pruefen(d):
    """The model from the browser: only numbers of the expected shape get into the file. Raises ValueError."""
    if not isinstance(d, dict):
        raise ValueError("Kein Stimmprofil.")
    sauber = {}
    for feld in ("mitte", "streuung"):
        werte = d.get(feld)
        if not isinstance(werte, list) or len(werte) != MERKMALE or not all(_zahl(w, 1e9) for w in werte):
            raise ValueError("Das Stimmprofil braucht je %d Zahlen für „%s“." % (MERKMALE, feld))
        sauber[feld] = [float(w) for w in werte]
    if min(sauber["streuung"]) <= 0:
        raise ValueError("Ungültige Werte im Stimmprofil.")
    schwelle, vorlagen = d.get("schwelle"), d.get("vorlagen")
    if not _zahl(schwelle, 1) or not 0.3 <= schwelle <= 0.99:
        raise ValueError("Ungültige Schwelle im Stimmprofil.")
    try:
        if not isinstance(vorlagen, str) or len(vorlagen) > MAX_VORLAGEN * LAENGE * 2:
            raise ValueError
        anzahl, rest = divmod(len(base64.b64decode(vorlagen, validate=True)), LAENGE)
    except ValueError:                                  # includes binascii.Error
        raise ValueError("Die Beispiele im Stimmprofil sind unlesbar.")
    if rest or not 1 <= anzahl <= MAX_VORLAGEN:
        raise ValueError("Die Beispiele im Stimmprofil haben die falsche Größe.")
    sauber.update(schwelle=float(schwelle), vorlagen=vorlagen)
    for feld in ("aufnahmen", "reden_sekunden"):
        wert = d.get(feld)
        sauber[feld] = int(wert) if _zahl(wert, 10000) and wert >= 0 else 0
    return sauber


class Stimmprofil(object):
    def __init__(self, app):
        self.pfad = os.path.join(app.daten, "stimmprofil.json")
        self.sperre = threading.Lock()

    def laden(self):
        """The saved profile, or None (none yet, or the file is unusable)."""
        d = dateien.json_lesen(self.pfad, {}, protokoll.fehler)
        if not isinstance(d, dict) or not d:
            return None
        try:
            profil = modell_pruefen(d)
        except ValueError as e:
            protokoll.fehler("stimmprofil.json: %s" % e)
            return None
        profil.update(id=str(d.get("id") or "")[:32], erstellt=str(d.get("erstellt") or "")[:16])
        return profil

    def stand(self):
        p = self.laden()
        if not p:
            return {"vorhanden": False}
        return {"vorhanden": True, "id": p["id"], "erstellt": p["erstellt"], "aufnahmen": p["aufnahmen"],
                "reden_sekunden": p["reden_sekunden"], "schwelle": p["schwelle"]}

    def speichern(self, d):
        profil = modell_pruefen(d)
        profil.update(id=secrets.token_hex(8), erstellt=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        with self.sperre:
            dateien.json_schreiben(self.pfad, profil)

    def loeschen(self):
        with self.sperre:
            if not os.path.exists(self.pfad):
                return False
            os.remove(self.pfad)
            return True


def einrichten(app):
    sp = Stimmprofil(app)
    app.dienste["stimmprofil"] = sp

    def nur_am_pc(a):
        if a.heimnetz or a.geraet is not None:
            raise JarvisFehler(403, "Das Stimmprofil gibt es nur am PC.")

    def stand(a):
        nur_am_pc(a)
        return dict(sp.stand(), ok=True, an=bool(app.einstellungen.wert(OPTION)))

    def modell(a):
        nur_am_pc(a)
        p = sp.laden()
        if not p:
            raise JarvisFehler(404, "Noch kein Stimmprofil.")
        return dict({k: p[k] for k in ("id", "mitte", "streuung", "vorlagen", "schwelle")}, ok=True)

    def speichern(a):
        nur_am_pc(a)
        try:
            sp.speichern(a.daten)
        except ValueError as e:
            raise JarvisFehler(400, str(e))
        app.einstellungen.aendern({OPTION: True})       # who has just taught the voice wants it to count
        return dict(sp.stand(), ok=True, an=True)

    def loeschen(a):
        nur_am_pc(a)
        return {"ok": True, "geloescht": sp.loeschen()}

    app.route("GET", "/api/stimmprofil", stand)
    app.route("GET", "/api/stimmprofil/modell", modell)
    app.route("POST", "/api/stimmprofil", speichern)
    app.route("POST", "/api/stimmprofil/loeschen", loeschen)
