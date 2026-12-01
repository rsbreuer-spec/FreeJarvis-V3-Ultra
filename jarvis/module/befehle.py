# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul befehle: Was Jarvis ohne KI erkennt und erledigt. Funktioniert mit jedem Modell und kostet keine Token.

- Timer und Erinnerungen („Erinnere mich in 10 Minuten an den Tee“)
- Webseiten öffnen („Öffne YouTube“, „Öffne heise.de“)
- Wetter (auch „Wetter in München“, „Regnet es am Samstag?“, „Stell den Wetter-Ort auf Ulm“), Systemwerte,
  Weck-Briefing („Guten Morgen“, „Lagebericht“)
- eigene Routinen: Satz -> Aktion (Webseite, Timer, Briefing, fester Text)

Ausgeführt wird im Browser (Timer läuft dort, Webseite öffnet sich dort). Der Server liefert Aktionen und echte Daten.
Die KI bekommt die Daten als Kontext und formuliert nur. Im Sparmodus antwortet Jarvis bei reinen Befehlen selbst.

Wichtig (aus Prüfbericht 2.1, F-09): Verneinte Sätze („Kinoabend bitte nicht starten“), Erklärfragen und echte Fragen
lösen keine Routine aus. Höfliche Bitten („Kannst du … starten?“) schon.
"""
import datetime
import re

from jarvis.kern import systemwerte
from jarvis.kern.einstellungen import Option, UngueltigerWert, url_pruefen

NAME = "befehle"
TITEL = "Befehle & Routinen"

ROUTINE_AKTIONEN = ["briefing", "webseite", "timer", "sagen", "homeassistant", "webhook"]
OPTIONEN = [
    Option("links", "objekte", [], "befehle", "Eigene Links",
           "Webseiten, die Jarvis auf Zuruf öffnet: „Öffne Name“ oder ein Stichwort. Nur https.",
           max_eintraege=60, felder=[
               Option("name", "text", "", titel="Name", max_laenge=40),
               Option("url", "url", "", titel="Adresse", max_laenge=1500),
               Option("stichwoerter", "text", "", titel="Stichwörter (mit Komma)", max_laenge=300),
               Option("info", "text", "", titel="Beschreibung", max_laenge=140),
           ]),
    Option("routinen", "objekte", [
        {"satz": "guten morgen", "aktion": "briefing", "wert": ""},
        {"satz": "öffne youtube", "aktion": "webseite", "wert": "https://www.youtube.com"},
        {"satz": "pause machen", "aktion": "timer", "wert": "15"},
    ], "befehle", "Eigene Routinen",
        "Sagst du den Satz, führt Jarvis die Aktion aus. Timer: Wert in Minuten. Webseite: Adresse. Sagen: fester Text. "
        "homeassistant: Dienst und Gerät, z. B. light.turn_on light.flur. webhook: Adresse, optional JSON dahinter.",
        max_eintraege=50, felder=[
            Option("satz", "text", "", titel="Satz", max_laenge=80),
            Option("aktion", "wahl", "sagen", titel="Aktion", wahl=ROUTINE_AKTIONEN),
            Option("wert", "text", "", titel="Wert", max_laenge=500),
        ]),
]

SEITEN = {"youtube": "https://www.youtube.com", "google": "https://www.google.com", "twitch": "https://www.twitch.tv",
          "github": "https://github.com", "wikipedia": "https://de.wikipedia.org", "gmail": "https://mail.google.com",
          "netflix": "https://www.netflix.com", "spotify": "https://open.spotify.com", "amazon": "https://www.amazon.de",
          "reddit": "https://www.reddit.com", "maps": "https://maps.google.com", "google maps": "https://maps.google.com",
          "wetter": "https://www.wetteronline.de", "nachrichten": "https://www.tagesschau.de",
          "tagesschau": "https://www.tagesschau.de"}
ZAHL = {"ein": 1, "eine": 1, "einer": 1, "einem": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5, "sechs": 6,
        "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "fünfzehn": 15, "zwanzig": 20,
        "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60, "halbe": 0.5}
BRIEF_RE = re.compile(r"\b(bist du da|bist du wach|wach auf|aufwachen|briefing|lagebericht|status ?bericht|status bitte|"
                      r"guten morgen|moin|melde dich)\b")
WETTER_RE = re.compile(r"wetter|\bregne(?:t|n)?\b|\bregnerisch|\bregen\b|regenwahrscheinlich|niederschlag|"
                       r"\bschauer\b|gewitter|schnee|\bschnei(?:t|en)\b|\bfrost\b|glatteis|grad (draußen|draussen)|wie ?viele? grad|temperatur|"
                       r"draußen|draussen|regenschirm|\bschirm\b|\bjacke\b|sonnig|sonne scheint|scheint die sonne|"
                       r"\bwindig\b|\bstürmisch\b|wie (?:warm|kalt|heiß) (?:wird|ist|bleibt|soll)|"
                       r"\bwird es (?:[\w]+ ){0,4}(?:warm|kalt|heiß|nass|trocken)\b")
# "Das kriegt man doch bei Wetter.com": a web address with "wetter" in it is no weather question
ADRESSE_RE = re.compile(r"(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:de|com|org|net|info|at|ch|eu|io)\b\S*")
# a follow-up without a weather word, right after one ("Und in Sausol, wie ist es da?", "Und morgen?")
FOLGE_DA_RE = re.compile(r"\bwie\s+(?:ist|sieht|schaut|wird|wäre)\s+es\s+(?:denn\s+|dann\s+|jetzt\s+)?(?:da|dort)\b")
FOLGE_ORT_RE = re.compile(r"^\s*(?:und|aber)\s+(?:wie\s+(?:ist|sieht|schaut)\s+es\s+)?(?:denn\s+)?(?:in|auf|bei)\s+")
FOLGE_TAG_RE = re.compile(r"^\s*und\s+(?:(?:für\s+)?morgen|übermorgen|(?:am|für)\s+\w+|die\s+nächsten\s+tage)\s*[?.!]*\s*$")
FOLGE_MINUTEN = 15        # how long a place named in the conversation counts for questions without one
# the sentence refers to the turn before ("Und in Rom?", "Wie ist es dann so?", "Und warum nicht?"): the AI answers
RUECKBEZUG_RE = re.compile(r"^\s*(?:und|aber|also|dann|ok|okay|achso|ach so)\b|"
                           r"\b(?:dann|da|dort|dahin|warum|wieso|weshalb|trotzdem|stattdessen|genauso)\b")
SYS_RE = re.compile(r"\b(system|cpu|prozessor|arbeitsspeicher|ram|festplatte|auslastung|speicherplatz|rechner)\b")
TIMER_RE = re.compile(r"(?:in|nach|für|auf)\s+(\d+(?:[.,]\d+)?|" + "|".join(ZAHL) + r")\s*(sekunden?|sek|minuten?|min|stunden?|std)\b")
OEFFNEN_RE = re.compile(r"\b(öffne|oeffne|öffnen|mach .* auf|geh auf|gehe auf|zeig mir die seite|ruf .* auf|starte)\b")
VERNEINT_RE = re.compile(r"\b(nicht|nichts|kein|keine|keinen|keinem|keiner|nie|niemals)\b")
FRAGE_RE = re.compile(r"^\s*(?:und\s+|aber\s+)?(?:was|wie|warum|wieso|weshalb|wann|wer|wo|welche\w*|ist|sind|läuft|laeuft|"
                      r"hast|hat|gibt|erklär\w*|erklaer\w*|beschreib\w*)\b")
HOEFLICH_RE = re.compile(r"^\s*(?:bitte\s+)?(?:kannst|könntest|koenntest|würdest|wuerdest|magst|kann ich)\b")


PERSONA_RE = re.compile(r"^\s*(?:persönlichkeit|persoenlichkeit|persona|profil)\s*:\s*(.+)$", re.I)

# "Switch the model" sentences, matched against the whole sentence. True: clearly a switch, so an unknown name gets an
# answer; False ("nimm …"): everyday wording, only acted on when the name is a favourite.
_ZWISCHEN = r" (?:(?:mal|bitte|jetzt|wieder) )*"
_WECHSEL = r"(?:wechsel|wechsle|wechsele)"
WECHSEL_RES = tuple((re.compile(r"^(?:%s)$" % muster), stark) for muster, stark in (
    (r"(?:schalt|schalte|" + _WECHSEL[3:] + _ZWISCHEN + r"um (?:auf|zu) (.+)", True),
    (r"(?:schalt|schalte)" + _ZWISCHEN + r"(?:auf|zu) (.+?) um", True),
    (_WECHSEL + _ZWISCHEN + r"(?:auf|zu) (.+)", True),
    (r"(?:auf|zu) (.+?) (?:umschalten|wechseln)", True),
    (r"(?:schalt|schalte)" + _ZWISCHEN + r"auf (.+)", False),
    (r"(?:nimm|nutze|nutz|benutze|benutz)" + _ZWISCHEN + r"(.+)", False),
    (r"(lokal|cloud)", True),
))


def wechsel_erkennen(text, name="Jarvis"):
    """(target, clear wording) if the sentence asks for another model, otherwise None."""
    u = " ".join((text or "").lower().split()).strip(" .!?")
    anrede = "|".join(re.escape(n) for n in {"jarvis", (name or "jarvis").lower()})
    u = re.sub(r"^(?:(?:hey|hallo|ok|okay)[ ,]+)?(?:(?:%s)\b[ ,:!.]*)?" % anrede, "", u)
    u = re.sub(r"^(?:bitte |jetzt )*(?:(?:kannst|könntest|koenntest|würdest|wuerdest|magst) du )?(?:bitte |mal |jetzt )*",
               "", u)
    u = re.sub(r"(?:[ ,]+bitte)+$", "", u)
    if VERNEINT_RE.search(u):
        return None
    for muster, stark in WECHSEL_RES:
        m = muster.match(u)
        if m:
            ziel = m.group(1).strip(" ,")
            return ziel, stark or bool(re.match(r"(?:das |die )?(?:modell|ki) ", ziel))
    return None


def _norm(t):
    return re.sub(r"[^a-z0-9äöüß ]", "", (t or "").lower()).strip()


def kein_befehl(u, satz=""):
    """True, wenn der Satz zwar die Routine nennt, aber nichts ausgelöst werden soll."""
    n, sn = _norm(u), _norm(satz)
    if VERNEINT_RE.search(n) and not VERNEINT_RE.search(sn):
        return True
    if sn and FRAGE_RE.search(sn):
        return False
    if FRAGE_RE.search(n):
        return True
    return u.rstrip().endswith("?") and not HOEFLICH_RE.search(n)


def dauer_text(sek):
    if sek >= 60:
        m = sek / 60
        return ("%g Minute" if m == 1 else "%g Minuten") % m
    return "%d Sekunde%s" % (sek, "" if sek == 1 else "n")


def timer_erkennen(u):
    if not re.search(r"erinner|timer|wecker|weck mich|stopp?uhr|countdown|sag mir bescheid|sag bescheid", u):
        return None
    m = TIMER_RE.search(u)
    if not m:
        return None
    roh = m.group(1).replace(",", ".")
    n = ZAHL.get(roh)
    if n is None:
        try:
            n = float(roh)
        except ValueError:
            return None
    einheit = m.group(2)
    sek = n * (3600 if einheit.startswith(("stunde", "std")) else 60 if einheit.startswith("min") else 1)
    if not 1 <= sek <= 86400:
        return None
    rest = u[m.end():].strip()
    rest = re.sub(r"^(an|daran|dass|das|zu|ans|mich|bitte)\s+", "", rest)
    rest = re.sub(r"^(dass|das|an)\s+", "", rest).strip(" .!?")
    rest = re.split(r"\s+(?:und|dann)\s+(?:öffne|oeffne|mach|zeig|stell|sag|wechsel|merk|starte|such)\b", rest)[0].strip(" ,.")
    if not rest:
        vorn = re.sub(r".*?(erinner\w*\s+(mich\s+)?(an|daran)?)", "", u[:m.start()]).strip(" ,.")
        rest = vorn if vorn and len(vorn) < 80 and not re.search(r"timer|weck|stell|countdown|stopp", vorn) else ""
    return {"sek": int(sek), "text": rest[:120] or "Timer abgelaufen"}


def sichere_url(w):
    w = (w or "").strip()
    if not w:
        return None
    if not re.match(r"^https?://", w, re.I):
        w = "https://" + w
    try:
        url_pruefen(w)
    except UngueltigerWert:
        return None
    return w


def webseite_erkennen(u, links=()):
    if not OEFFNEN_RE.search(u):
        return None
    n = _norm(u)
    for l in sorted(links or [], key=lambda x: -len(x.get("name") or "")):
        url = l.get("url") or ""
        if not url.startswith("https://"):
            continue
        schluessel = [_norm(l.get("name"))] + [_norm(k) for k in (l.get("stichwoerter") or "").split(",")]
        if any(k and len(k) >= 3 and re.search(r"(?<![a-z0-9äöüß])" + re.escape(k) + r"(?![a-z0-9äöüß])", n) for k in schluessel):
            return {"url": url, "name": l.get("name") or url}
    m = re.search(r"(https?://\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:de|com|org|net|io|tv|eu|info|at|ch)\b\S*)", u)
    if m:
        url = sichere_url(m.group(1).rstrip(".,!?"))
        if url:
            return {"url": url, "name": m.group(1).rstrip(".,!?")}
    for name in sorted(SEITEN, key=len, reverse=True):
        if re.search(r"\b" + re.escape(name) + r"\b", u):
            return {"url": SEITEN[name], "name": name.title()}
    return None


class Ergebnis(object):
    """aktionen: Ereignisse für den Browser. kontext: echte Daten für die KI. direkt: feste Antwort ohne KI.
    kurz: fertige Bestätigungen. Nur wenn JEDER Kontext eine Bestätigung hat, ist die KI-Rückfrage verzichtbar."""

    def __init__(self):
        self.aktionen, self.kontext, self.direkt, self._kurz = [], [], None, []
        self.fremd = False        # True: im Kontext steht fremder Text (Schlagzeilen, Videotitel)
        self.wetter_ort = ""      # the place this weather answer was for ("Sorso, Sardinien"), for follow-ups
        self.aus_gespraech = False  # the weather place came from the conversation, not from the sentence

    def hinzu(self, aktion=None, kontext=None, kurz=None):
        if aktion:
            self.aktionen.append(dict(aktion, t="aktion"))
        if kontext:
            self.kontext.append(kontext)
            self._kurz.append(kurz)

    @property
    def kurz(self):
        return " ".join(self._kurz) if self._kurz and all(self._kurz) else ""

    def leer(self):
        return not (self.aktionen or self.kontext or self.direkt)


class Befehle(object):
    def __init__(self, app):
        self.app = app

    def erkennen(self, text, s, ohne_webseite=False, vorher=()):
        """vorher: the messages of the conversation so far. A weather question without a place then means the place
        that was just talked about."""
        u = text.lower()
        e = Ergebnis()
        pm = PERSONA_RE.match(text)
        if pm:
            name = pm.group(1).strip(" .!?")
            profile = s.get("persona_profile") or []
            treffer = next((p for p in profile if p.get("name", "").lower() == name.lower()), None)
            if name.lower() in ("standard", "normal", "aus"):
                self.app.einstellungen.aendern({"persona_aktiv": ""})
                e.direkt = "Zurück zur normalen Persönlichkeit."
            elif treffer:
                self.app.einstellungen.aendern({"persona_aktiv": treffer["name"]})
                e.direkt = "Persönlichkeit gewechselt: %s." % treffer["name"]
            else:
                e.direkt = "Das Profil kenne ich nicht. Vorhanden: %s." % (", ".join(p["name"] for p in profile) or "keine")
            e.hinzu({"typ": "persona", "aktiv": self.app.einstellungen.wert("persona_aktiv")})
            return e
        wetter = self.app.dienste.get("wetter")
        if wetter:
            from jarvis.module.wetter import ort_befehl
            neuer_ort = ort_befehl(text)
            if neuer_ort:
                e.direkt = wetter.ort_setzen(neuer_ort)
                e.hinzu({"typ": "wetter_ort", "ort": self.app.einstellungen.wert("ort")})
                return e
        wahl = self.app.dienste.get("modellwahl")
        wm = wahl and wechsel_erkennen(text, s.get("name"))
        if wm:
            antwort = wahl.sprachbefehl(*wm)
            if antwort is not None:
                e.direkt = antwort
                e.hinzu({"typ": "modell_gewechselt"})        # the Zentrale updates its model list
                return e
        briefing = bool(BRIEF_RE.search(u))
        for r in s.get("routinen") or []:
            satz = _norm(r.get("satz"))
            if not satz or satz not in _norm(u) or kein_befehl(u, r.get("satz", "")):
                continue
            a, w = r.get("aktion"), (r.get("wert") or "").strip()
            e.hinzu({"typ": "routine", "satz": r["satz"]})
            if a == "briefing":
                briefing = True
            elif a == "webseite":
                url = sichere_url(w)
                if url:
                    e.hinzu({"typ": "webseite", "url": url, "name": r["satz"]},
                            "Die Webseite %s wird gerade geöffnet (Routine '%s'). Bestätige in einem kurzen Satz." % (url, r["satz"]),
                            "Ich öffne die Seite.")
            elif a == "sagen" and w:
                e.direkt = w
            elif a in ("homeassistant", "webhook") and w:
                ha = self.app.dienste.get("homeassistant")
                if ha:
                    ok, info = (ha.routine if a == "homeassistant" else ha.webhook)(s, w)
                    e.hinzu({"typ": "ha", "ok": ok, "text": r["satz"], "info": info},
                            "Routine '%s': %s. Sag das dem Nutzer in einem kurzen Satz, erfinde nichts dazu." % (r["satz"], info),
                            ("Erledigt: " if ok else "Das hat nicht geklappt: ") + info + ".")
            elif a == "timer":
                try:
                    sek = int(float(w.replace(",", ".")) * 60)
                except ValueError:
                    sek = 0
                if 1 <= sek <= 86400:
                    e.hinzu({"typ": "timer", "sek": sek, "text": r["satz"]},
                            "Ein Timer über %s läuft jetzt (Routine '%s'). Bestätige kurz." % (dauer_text(sek), r["satz"]),
                            "Timer läuft: %s." % dauer_text(sek))

        t = timer_erkennen(u)
        if t and not any(a.get("typ") == "timer" for a in e.aktionen):
            e.hinzu(dict(t, typ="timer"), "Ein Timer läuft jetzt: %s, Erinnerungstext: '%s'. Bestätige kurz."
                    % (dauer_text(t["sek"]), t["text"]), "Timer läuft: %s." % dauer_text(t["sek"]))

        w = None if ohne_webseite else webseite_erkennen(u, s.get("links"))
        if w and not any(a.get("typ") == "webseite" for a in e.aktionen):
            e.hinzu(dict(w, typ="webseite"), "Die Webseite %s wird gerade geöffnet. Bestätige in einem kurzen Satz." % w["name"],
                    "Ich öffne %s." % w["name"])

        waechter = self.app.dienste.get("systemwaechter")           # plugin: „Warum ruckelt YouTube?“
        bericht = waechter.zur_frage(text, s) if waechter and not e.aktionen else ""
        if bericht:
            e.hinzu(kontext=bericht)
            return e

        leitstand = self.app.dienste.get("leitstand")             # plugin: „Was machen die Agenten?“
        bericht = leitstand.zur_frage(text, s) if leitstand and not e.aktionen else ""
        if bericht:
            e.hinzu(kontext=bericht)
            e.fremd = True                                         # the reports were written by the tools
            return e

        welt = self.app.dienste.get("welt")
        if welt and not w and not briefing and not e.aktionen and welt.erkennen(text, s, e):
            e.fremd = any(a.get("typ") in ("nachrichten", "videos") for a in e.aktionen)
            return e

        if briefing:
            sw = systemwerte.messen(self.app.daten)
            ww = wetter.jetzt() if wetter else {"fehler": "Wetter-Modul aus", "ort": ""}
            from jarvis.module.wetter import satz as wetter_satz
            e.hinzu({"typ": "briefing", "system": sw, "wetter": ww},
                    "WECK-BRIEFING. Nutze nur diese echten Daten:\n" + systemwerte.satz(sw) + "\n" + wetter_satz(ww) +
                    "\nAblauf, locker gesprochen, ohne Aufzählungszeichen: 1) Sag, dass du da bist. Ist 'Auffällig' = nichts, "
                    "sag 'dein System läuft sauber', sonst nenne das Auffällige. Nenne zwei der Werte. 2) Das Wetter in einem "
                    "Satz. 3) 'Heute steht an': nur, was im GEDÄCHTNIS nach Termin, Vorhaben oder To-do klingt. Steht nichts "
                    "drin oder hast du kein Gedächtnis, sag das in einem Satz. 4) Kurze Frage, womit du helfen kannst. "
                    "Höchstens sechs Sätze.")
        else:
            gemerkt = gemerkter_wetter_ort(vorher) if wetter and not w else ""
            if wetter and not w and (WETTER_RE.search(ADRESSE_RE.sub(" ", u)) or folgefrage(u, gemerkt)):
                from jarvis.module.wetter import (gemerkter_ort, klingt_gleich, kurzsatz, ort_und_region,
                                                  satz as wetter_satz, tag_aus_satz)
                ort, sicher, region = ort_und_region(text)
                tag = tag_aus_satz(u)
                ww = wetter.jetzt(", ".join(x for x in (ort, region) if x) or gemerkt, tag)
                e.aus_gespraech = bool(gemerkt) and not ort
                if ort and ww.get("unbekannt") and klingt_gleich(ort, gemerkt.split(",")[0]):
                    ww = wetter.jetzt(gemerkt, tag)                 # "Sausol" heard again for "Sorso"
                    e.aus_gespraech = True
                elif ort and not sicher and ww.get("unbekannt"):   # "für Gartenarbeit" is no place
                    ww = wetter.jetzt(gemerkt or None, tag)
                    e.aus_gespraech = bool(gemerkt)
                e.wetter_ort = gemerkter_ort(ww)
                # the browser's weather note shows a current temperature, which a forecast does not have
                typ = "wetter_vorschau" if ww.get("tag") else "wetter"
                e.hinzu({"typ": typ, "wetter": ww}, wetter_satz(ww), kurzsatz(ww))
            if SYS_RE.search(u):
                sw = systemwerte.messen(self.app.daten)
                e.hinzu({"typ": "system", "system": sw}, systemwerte.satz(sw), None)
        return e


def gemerkter_wetter_ort(vorher, jetzt=None):
    """The place of the last weather answer in the conversation if it was at most FOLGE_MINUTEN ago, else ""."""
    jetzt = jetzt or datetime.datetime.now()
    for m in reversed(list(vorher or [])[-8:]):
        if m.get("rolle") != "user" or not m.get("wetter_ort"):
            continue
        try:
            alt = jetzt - datetime.datetime.fromisoformat(str(m.get("zeit")))
        except ValueError:
            return ""
        return str(m["wetter_ort"])[:120] if alt <= datetime.timedelta(minutes=FOLGE_MINUTEN) else ""
    return ""


def eigenstaendig(text, e, vorher=()):
    """True if the answer without AI (Sparmodus) fits: a command that stands on its own. A sentence that refers to
    the turn before, a weather place taken from the conversation, or a topic the AI was just answering goes to the
    AI, which sees the whole conversation."""
    if RUECKBEZUG_RE.search(text.lower()) or e.aus_gespraech:
        return False
    if e.wetter_ort:
        letzte = list(vorher or [])[-2:]
        if len(letzte) == 2 and letzte[0].get("wetter_ort") and letzte[1].get("rolle") == "assistant" \
                and not letzte[1].get("ohne_ki"):
            return False                                    # the AI just talked about the weather: it goes on
    return True


def folgefrage(u, gemerkt):
    """True for a short follow-up to a weather answer that names no weather itself."""
    if not gemerkt or len(u) > 80 or VERNEINT_RE.search(u):
        return False
    return bool(FOLGE_DA_RE.search(u) or FOLGE_ORT_RE.match(u) or FOLGE_TAG_RE.match(u))


def einrichten(app):
    b = Befehle(app)
    app.dienste["befehle"] = b

    def testen(a):
        text = a.daten.get("text")
        if not isinstance(text, str) or not text.strip():
            return 400, {"ok": False, "fehler": "Text fehlt."}
        e = b.erkennen(text[:500], app.einstellungen.alle())
        return {"ok": True, "aktionen": e.aktionen, "kontext": e.kontext, "direkt": e.direkt, "kurz": e.kurz}

    app.route("POST", "/api/befehle/testen", testen)     # für Bastler: zeigt, was ein Satz auslösen würde
