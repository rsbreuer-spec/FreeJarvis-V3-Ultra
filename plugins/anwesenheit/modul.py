# Anwesenheit plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Presence: the browser (web/waechter.js) watches the webcam for motion, then recognises faces locally with face-api
(module gesicht). It only reports names here. This module decides whether to greet, builds the greeting and, if
enabled, loads the local AI when someone arrives and frees GPU/RAM after a long absence (plugin lokalki).

No images reach this module. (When the user asks the chat what the camera sees, the page sends one still from the
watcher to module sehen.) Recognition is comfort only and never unlocks anything.
"""
import datetime
import os
import threading
import time

from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option

NAME = "anwesenheit"
TITEL = "Anwesenheit"
G = "anwesenheit"
OPTIONEN = [
    Option("anwesenheit_an", "bool", False, G, "Raumwächter",
           "Die Jarvis-Seite beobachtet die Webcam auf Bewegung und erkennt angelernte Gesichter (lokal, nur "
           "Merkmalswerte). Braucht „Gesichtserkennung“ unter Sehen. Nur mit Einwilligung aller angelernten Personen."),
    Option("anwesenheit_pause_stunden", "float", 3.0, G, "Erneut begrüßen nach (Stunden)", minimum=0.1, maximum=48.0),
    Option("anwesenheit_weg_minuten", "int", 30, G, "Als abwesend gelten nach (Minuten)", minimum=2, maximum=600),
    Option("anwesenheit_briefing", "bool", True, G, "Kurzes Briefing in der Begrüßung", "Wetter und Kosten von heute."),
    Option("anwesenheit_ki_schalter", "bool", False, G, "Lokale KI automatisch laden/freigeben",
           "Beim Kommen lokale KI laden, nach der Abwesenheitszeit Grafikkarte freigeben (Plugin KI-Schalter)."),
    Option("anwesenheit_sekunden", "float", 1.0, G, "Prüfabstand (Sekunden)",
           "Wie oft die Kamera auf Bewegung geprüft wird. Höher = weniger Rechenlast.", minimum=0.5, maximum=10.0),
]
UNBEKANNT_PAUSE = 600
# The only thing Jarvis says to a face it does not know. Whatever is answered, nothing is stored: faces are only
# taught in the setup assistant, with the consent box.
FRAGE = "Hallo! Ich bin %s. Kennen wir uns schon?"


def tageszeit(stunde):
    if 5 <= stunde < 11:
        return "Guten Morgen"
    if 11 <= stunde < 18:
        return "Hallo"
    if 18 <= stunde < 23:
        return "Guten Abend"
    return "Na, noch wach"


class Anwesenheit(object):
    def __init__(self, app):
        self.app = app
        self.pfad = os.path.join(app.daten, "anwesenheit.json")
        self.sperre = threading.Lock()
        d = dateien.json_lesen(self.pfad, {})
        self.gesehen = d.get("gesehen") if isinstance(d.get("gesehen"), dict) else {}     # name -> unix time
        self.letzte_aktivitaet = 0.0
        self.unbekannt_zuletzt = 0.0
        self.da = False

    def _speichern(self):
        dateien.json_schreiben(self.pfad, {"gesehen": self.gesehen})

    def briefing(self):
        teile = []
        w = self.app.dienste.get("wetter")
        if w:
            try:
                from jarvis.module import wetter as wetter_mod
                r = w.jetzt()
                if not r.get("fehler"):
                    teile.append(wetter_mod.kurzsatz(r))
            except Exception:
                pass
        k = self.app.dienste.get("kosten")
        if k:
            try:
                eur = k.stand()["heute"]["eur"]
                if eur >= 0.01:
                    teile.append("Heute hast du %s Euro für Cloud-KI ausgegeben." % ("%.2f" % eur).replace(".", ","))
            except Exception:
                pass
        return " ".join(teile)

    def gesehen_melden(self, name, jetzt=None, unbekannt=False):
        """Called by the browser when a face was checked. Returns {"sagen": text or ""}. unbekannt: the browser searched
        for a while and only found a face that is clearly nobody known."""
        s = self.app.einstellungen.alle()
        jetzt = time.time() if jetzt is None else jetzt
        ankunft = False
        with self.sperre:
            if not self.da:
                ankunft, self.da = True, True
            self.letzte_aktivitaet = jetzt
            if not name:
                # Not while someone known was just there: a known face seen from the side is easily taken for a stranger
                bekannt = max((float(t or 0) for t in self.gesehen.values()), default=0.0)
                if not unbekannt or jetzt - max(self.unbekannt_zuletzt, bekannt) < UNBEKANNT_PAUSE:
                    return {"sagen": "", "ankunft": ankunft}
                self.unbekannt_zuletzt = jetzt
                return {"sagen": FRAGE % (s.get("name") or "Jarvis"), "ankunft": ankunft}
            zuletzt = float(self.gesehen.get(name) or 0)
            self.gesehen[name] = jetzt
            self._speichern()
        if jetzt - zuletzt < float(s.get("anwesenheit_pause_stunden") or 3) * 3600:
            return {"sagen": "", "ankunft": ankunft}
        text = "%s, %s." % (tageszeit(datetime.datetime.fromtimestamp(jetzt).hour), name)
        if s.get("anwesenheit_briefing"):
            b = self.briefing()
            if b:
                text += " " + b
        if s.get("anwesenheit_ki_schalter") and "lokalki" in self.app.dienste:
            threading.Thread(target=self._ki_laden, daemon=True).start()
        return {"sagen": text, "ankunft": ankunft}

    def _ki_laden(self):
        try:
            self.app.dienste["lokalki"]["laden"]()
        except Exception:
            pass

    def bewegung(self, jetzt=None):
        with self.sperre:
            self.letzte_aktivitaet = time.time() if jetzt is None else jetzt

    def pruefen(self, jetzt=None):
        """Marks the room as empty after the absence time; frees the GPU if enabled. Returns True when it switched."""
        s = self.app.einstellungen.alle()
        jetzt = time.time() if jetzt is None else jetzt
        with self.sperre:
            if not self.da or jetzt - self.letzte_aktivitaet < int(s.get("anwesenheit_weg_minuten") or 30) * 60:
                return False
            self.da = False
        if s.get("anwesenheit_ki_schalter") and "lokalki" in self.app.dienste:
            try:
                self.app.dienste["lokalki"]["freigeben"]()
            except Exception:
                pass
        return True

    def stand(self):
        with self.sperre:
            return {"da": self.da, "letzte_aktivitaet": self.letzte_aktivitaet,
                    "gesehen": {n: datetime.datetime.fromtimestamp(t).strftime("%d.%m. %H:%M") for n, t in self.gesehen.items()}}


def einrichten(app):
    an = Anwesenheit(app)
    app.dienste["anwesenheit"] = an

    def einstellungen():
        s = app.einstellungen.alle()
        return {"an": bool(s.get("anwesenheit_an")), "gesicht_an": bool(s.get("gesicht_an")),
                "sekunden": float(s.get("anwesenheit_sekunden") or 1.0)}

    def gesehen(a):
        if not app.einstellungen.wert("anwesenheit_an"):
            return 409, {"ok": False, "fehler": "Raumwächter ist aus."}
        name = a.daten.get("name")
        name = name if isinstance(name, str) and name.strip() else None
        return dict(an.gesehen_melden(name, unbekannt=a.daten.get("unbekannt") is True), ok=True)

    def bewegung(a):
        if app.einstellungen.wert("anwesenheit_an"):
            an.bewegung()
        return {"ok": True}

    def status(a):
        return dict(an.stand(), ok=True, **einstellungen())

    app.route("GET", "/api/plugin/anwesenheit/status", status)
    app.route("POST", "/api/plugin/anwesenheit/gesehen", gesehen)
    app.route("POST", "/api/plugin/anwesenheit/bewegung", bewegung)

    def waechter():
        while True:
            time.sleep(30)
            try:
                if app.einstellungen.wert("anwesenheit_an"):
                    an.pruefen()
            except Exception:
                pass
    app.hintergrund.append(waechter)
