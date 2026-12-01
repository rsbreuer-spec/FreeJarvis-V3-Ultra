# Anwesenheit plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Presence: the browser (web/waechter.js) watches the webcam for motion, then recognises faces locally with face-api
(module gesicht). It only reports names here. This module decides whether to greet, builds the greeting and, if
enabled, loads the local AI when someone arrives and frees GPU/RAM after a long absence (plugin lokalki).

No images reach this module. (When the user asks the chat what the camera sees, the page sends one still from the
watcher to module sehen.) Recognition is comfort only and never unlocks anything.

The state of the camera is kept here, so that it survives restarts: "privat" (turned away, nothing is watched; also
what holds before anything was set) or "waechter". Only the user changes it: the header button, a sentence in the chat
of this PC ("Wächter an", "Privatmodus"), or the tool raumkamera of a Gemini Live call at this PC.
"""
import datetime
import os
import re
import threading
import time

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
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


MODI = ("privat", "waechter")
_WAECHTER = r"(?:(?:den|der) )?(?:raum ?)?waechter(?: ?modus)?"
_PRIVAT = r"(?:(?:den|der) )?privat ?modus"
_SCHALT = r"(?:schalte?|mache?|stelle?) "
_AUS = r"(?:aus|ausstellst|ausschaltest|ausmachst|abschaltest|ausstellen|ausschalten|ausmachen|abschalten)"
_AN = r"(?:an|ein|anstellst|einschaltest|anmachst|anschaltest|anstellen|einschalten|anmachen|anschalten)"
# "Ich möchte, dass du den Wächter ausstellst", "Kannst du den Wächter ausschalten"
_BITTE = r"(?:ich (?:moechte|will|haette gern|haette gerne)(?: dass)? du |kannst du |koenntest du |du sollst )"
_DEIN_WAECHTER = r"(?:(?:den|der|deinen|deine|dein) )?(?:raum ?)?waechter(?: ?modus)?"
# The whole sentence has to be the command, so that talking about the watcher switches nothing
BEFEHLE = tuple((modus, re.compile(r"^(?:%s)$" % "|".join(muster))) for modus, muster in (
    ("waechter", (
        _WAECHTER + r" (?:an|ein|starten|aktivieren|einschalten|anschalten)",
        _SCHALT + _WAECHTER + r" (?:an|ein)",
        r"(?:starte|aktiviere) " + _WAECHTER,
        _BITTE + _DEIN_WAECHTER + " " + _AN,
        _PRIVAT + r" (?:aus|beenden|ausschalten|deaktivieren)",
        _SCHALT + _PRIVAT + r" aus",
        r"(?:beende|deaktiviere) " + _PRIVAT)),
    ("privat", (
        _PRIVAT + r"(?: (?:an|ein|starten|aktivieren|einschalten|anschalten))?",
        _SCHALT + _PRIVAT + r" (?:an|ein)",
        r"(?:starte|aktiviere) " + _PRIVAT,
        r"(?:geh|gehe|wechsel|wechsle) (?:in den |in |auf |zum )?privat ?modus",
        _WAECHTER + r" (?:aus|stopp|stop|beenden|ausschalten|deaktivieren)",
        _SCHALT + _WAECHTER + r" aus",
        r"(?:beende|deaktiviere|stoppe) " + _WAECHTER,
        _BITTE + _DEIN_WAECHTER + " " + _AUS)),
))
_FUELL = re.compile(r"\b(?:bitte|mal|jetzt|wieder|doch|einfach)\b")
_VORNE = re.compile(r"^(?:(?:aehm|aeh|ahm|aem|oehm|oeh|hm|hmm|also|so|ok|okay|und|na) )+")      # "Ähm, stell den Wächter aus"


def sprachbefehl(text, name="Jarvis"):
    """"privat" or "waechter" if the sentence is that command, otherwise None."""
    u = str(text or "").lower()[:200]
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        u = u.replace(a, b)
    u = " ".join(re.sub(r"[^a-z0-9]+", " ", u).split())
    u = _VORNE.sub("", u)
    anrede = "|".join(sorted({"jarvis", re.sub(r"[^a-z0-9 ]", "", str(name or "jarvis").lower()) or "jarvis"}))
    u = re.sub(r"^(?:(?:hey|hallo|ok|okay) )?(?:(?:%s) )?" % anrede, "", u)
    u = re.sub(r" (?:%s)$" % anrede, "", u)
    u = _VORNE.sub("", u)
    u = " ".join(_FUELL.sub(" ", u).split())
    return next((modus for modus, muster in BEFEHLE if muster.match(u)), None)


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
        self.modus = d.get("modus") if d.get("modus") in MODI else "privat"
        self.nr = d.get("nr") if isinstance(d.get("nr"), int) else 0        # grows with every change by the user
        self.grund = str(d.get("grund") or "")

    def _speichern(self):
        dateien.json_schreiben(self.pfad, {"gesehen": self.gesehen, "modus": self.modus, "nr": self.nr,
                                           "grund": self.grund})

    def modus_setzen(self, modus, grund):
        """Stores what the user wants. Counted also if it is the state already: "Privatmodus" during a conversation
        takes the borrowed camera back."""
        if modus not in MODI:
            raise ValueError("Unbekannter Zustand")
        with self.sperre:
            self.modus, self.grund = modus, grund
            self.nr = max(self.nr + 1, int(time.time() * 1000))
            self._speichern()
        return self.modus_stand()

    def modus_stand(self):
        with self.sperre:
            return {"modus": self.modus, "nr": self.nr, "grund": self.grund}

    def umschalten(self, modus, grund):
        """The answer to a command by voice, chat or tool."""
        s = self.app.einstellungen.alle()
        if modus == "waechter" and not (s.get("anwesenheit_an") and s.get("gesicht_an")):
            return ("Der Raumwächter ist in den Einstellungen aus. Schalte dort „Raumwächter“ und unter Sehen "
                    "„Gesichtserkennung“ ein.")
        self.modus_setzen(modus, grund)
        return "Wächter ist an." if modus == "waechter" else "Privatmodus ist an."

    def befehl(self, text):
        """Called by the chat for a message typed or spoken at this PC. None: not a command for the camera."""
        modus = sprachbefehl(text, self.app.einstellungen.alle().get("name"))
        return self.umschalten(modus, "sprache") if modus else None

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


def _tool(ktx, args):
    an = ktx.app.dienste.get(NAME)
    if not an or not getattr(ktx, "nutzer_am_pc", False):
        raise WerkzeugFehler("Die Raumkamera schaltet nur der Nutzer selbst an diesem PC.")
    modus = str(args.get("modus") or "").strip().lower().replace("ä", "ae")
    if modus not in MODI:
        raise WerkzeugFehler("modus muss privat oder waechter sein.")
    if modus == "waechter" and ktx.fremd:
        raise WerkzeugFehler("Nach fremdem Text schaltet nur der Nutzer selbst den Wächter ein (Knopf im Kopf).")
    return an.umschalten(modus, "sprache")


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
        if an.modus != "waechter":
            return 409, {"ok": False, "fehler": "Privatmodus: Der Wächter schaut nicht."}
        name = a.daten.get("name")
        name = name if isinstance(name, str) and name.strip() else None
        return dict(an.gesehen_melden(name, unbekannt=a.daten.get("unbekannt") is True), ok=True)

    def bewegung(a):
        if app.einstellungen.wert("anwesenheit_an"):
            an.bewegung()
        return {"ok": True}

    def status(a):
        stand = dict(an.stand(), **an.modus_stand())
        if stand["modus"] != "waechter":
            stand["da"] = True        # nobody looks: the wake word "only while someone is there" must not go deaf
        return dict(stand, ok=True, **einstellungen())

    def modus_lesen(a):
        return dict(an.modus_stand(), ok=True)

    def modus_schreiben(a):
        if a.geraet:
            return 403, {"ok": False, "fehler": "Die Raumkamera schaltet nur dieser PC."}
        modus = a.daten.get("modus")
        if modus not in MODI:
            return 400, {"ok": False, "fehler": "modus muss privat oder waechter sein."}
        if modus == "waechter" and not app.einstellungen.wert("anwesenheit_an"):
            return 409, {"ok": False, "fehler": "Raumwächter ist aus."}
        return dict(an.modus_setzen(modus, "knopf"), ok=True)

    app.route("GET", "/api/plugin/anwesenheit/status", status)
    app.route("POST", "/api/plugin/anwesenheit/gesehen", gesehen)
    app.route("POST", "/api/plugin/anwesenheit/bewegung", bewegung)
    app.route("GET", "/api/plugin/anwesenheit/modus", modus_lesen)
    app.route("POST", "/api/plugin/anwesenheit/modus", modus_schreiben)
    if "raumkamera" not in REGISTER:
        registrieren(Werkzeug(
            "raumkamera", "Schaltet die Raumkamera um, nur wenn der Nutzer es gerade verlangt: modus=waechter "
            "(„Wächter an“: schaut in den Raum) oder modus=privat („Wächter aus“, „Privatmodus“: Kamera dreht sich "
            "weg).", {"modus": "privat oder waechter"}, _tool, "arbeit", pflicht=("modus",),
            verfuegbar=lambda k: bool(getattr(k, "nutzer_am_pc", False) and k.app.dienste.get(NAME))))

    def waechter():
        while True:
            time.sleep(30)
            try:
                if app.einstellungen.wert("anwesenheit_an"):
                    an.pruefen()
            except Exception:
                pass
    app.hintergrund.append(waechter)
