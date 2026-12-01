# Videoanruf plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""WhatsApp video and voice calls by voice: "Ruf Daniel per Video an" -> "Soll ich Daniel Klimke per Video anrufen?"
-> "Ja" -> the call runs in the WhatsApp desktop app (whatsapp_uia.py).

Safety, in this order:
- Only people on the user's own list (daten/videoanruf/kontakte.json, kept in the window "Anrufliste" of this PC).
  No AI can change it; numbers from conversations, mails or web pages are never called.
- The AI can only PREPARE a call (tool videoanruf_vorbereiten). It never dials. The call starts only after a yes that
  comes from the user: their own chat or voice text at this PC (hook in module chat, before any AI), their own words in
  a Gemini Live call (the transcript of the microphone, sent by the page), or a click on the card. Valid for 30 s.
- Only at this PC, never without a human (schedules), never after foreign text in the same Live call.
- WhatsApp: the chat opens without text, the head of the chat must show exactly the expected name, else nothing is
  pressed. At most one call per two minutes, never dialled again by itself.
- While the call runs the page keeps Jarvis deaf and silent (wake word, listening, Live, announcements) and lends the
  camera to WhatsApp (plugin anwesenheit, state "extern"). Afterwards everything returns.
- The log has names and outcomes only. The phone number never goes into a prompt.

The tool has the risk level "pc", not "kritisch": "kritisch" would ask for a click before the question is even asked
(module schleife), so a yes by voice would be impossible. The tool cannot dial; the real approval is the yes above.
"""
import importlib.util
import os
import re
import threading
import time
import uuid

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option

NAME = "videoanruf"
TITEL = "Videoanruf"
G = "videoanruf"
_HERE = os.path.dirname(os.path.abspath(__file__))
OPTIONEN = [
    Option("videoanruf_an", "bool", False, G, "WhatsApp-Anrufe per Sprache",
           "„Ruf Daniel per Video an“: Jarvis fragt nach, und erst auf dein Ja ruft WhatsApp an. Nur Personen aus "
           "deiner Anrufliste, nur an diesem PC. Braucht das Python-Paket comtypes."),
    Option("videoanruf_deeplink", "wahl", "send", G, "Weg zum Anruf", wahl=["send", "newcall"],
           namen={"send": "Chat öffnen, Anruf-Knopf drücken", "newcall": "Chat öffnen, dann Anruf-Link (erst testen)"},
           hilfe="Beide prüfen vorher den Namen im Chat-Kopf. Der Anruf-Link ist nicht dokumentiert."),
    Option("videoanruf_max_minuten", "int", 180, G, "Höchstdauer eines Anrufs (Minuten)",
           "Danach hört Jarvis auf jeden Fall wieder zu.", minimum=5, maximum=600),
    Option("videoanruf_knopf_video", "liste", ["Videoanruf", "Video-Anruf"], G, "WhatsApp: Name des Videoanruf-Knopfs",
           "Nur ändern, wenn WhatsApp nach einem Update anders heißt.", max_laenge=40, max_eintraege=6),
    Option("videoanruf_knopf_sprache", "liste", ["Sprachanruf", "Sprach-Anruf"], G,
           "WhatsApp: Name des Sprachanruf-Knopfs", "Nur ändern, wenn WhatsApp nach einem Update anders heißt.",
           max_laenge=40, max_eintraege=6),
    Option("videoanruf_knopf_menue", "liste", ["Anrufen"], G, "WhatsApp: Name des Anruf-Menüs",
           "Falls Video- und Sprachanruf hinter einem Knopf liegen.", max_laenge=40, max_eintraege=6),
    Option("videoanruf_knopf_auflegen", "liste", ["Auflegen", "Anruf beenden"], G, "WhatsApp: Name des Auflegen-Knopfs",
           "Daran erkennt Jarvis, dass der Anruf noch läuft.", max_laenge=40, max_eintraege=6),
]
GUELTIG = 30                  # s a question waits for the yes
ABSTAND = 120                 # s between two calls at least
KAMERA_WARTEN = 5.0           # s the page has to pause Jarvis and release the camera
ERKENNEN = 60                 # s after dialling until a call that is never seen gets a hint
MAX_KONTAKTE = 50
NUMMER_RE = re.compile(r"^\+[1-9][0-9]{6,14}$")


def _teil(name):
    """Another file of this plugin (the plugin folder is not a Python package)."""
    spec = importlib.util.spec_from_file_location("jarvis_plugin_videoanruf_" + name, os.path.join(_HERE, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


uia_modul = _teil("whatsapp_uia")


# ------------------------------------------------------------------ text
def normal(text):
    u = str(text or "").lower()[:200]
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        u = u.replace(a, b)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", u).split())


_FUELL = re.compile(r"\b(?:bitte|mal|jetzt|doch|einfach|gleich|kurz|schnell|sofort)\b")
_VORNE = re.compile(r"^(?:(?:aehm|aeh|ahm|hm|hmm|also|so|und|na) )+")


def _kern(text, name="Jarvis"):
    """The sentence without greeting, address and filler words."""
    u = _VORNE.sub("", normal(text))
    anrede = "|".join(sorted({"jarvis", normal(name) or "jarvis"}))
    u = re.sub(r"^(?:(?:hey|hallo|ok|okay) )?(?:(?:%s) )?" % anrede, "", u)
    u = re.sub(r" (?:%s)$" % anrede, "", u)
    u = _VORNE.sub("", u)
    return " ".join(_FUELL.sub(" ", u).split())


_MITTEL = (r"(?:per|mit|ueber|via|auf|als) (?:whatsapp ?)?(?:video ?anruf|video ?call|video ?telefonat|video)"
           r"|(?:per|mit|ueber|via|auf) whatsapp(?: video)?")
_WER = r"(?P<wer>[a-z0-9]+(?: [a-z0-9]+){0,3}?)"
_BEFEHLE = tuple(re.compile(m) for m in (
    r"^(?:ruf|rufe) (?:bei )?%s(?: (?P<m>%s))? an$" % (_WER, _MITTEL),
    r"^(?:kannst du|koenntest du|wuerdest du|du sollst|ich (?:moechte|will|wuerde gern|wuerde gerne)(?: dass du)?) "
    r"%s(?: (?P<m>%s))? anrufen$" % (_WER, _MITTEL),
    r"^(?:(?:starte|mach|mache|beginne) )?(?:(?:einen|ein|nen) )?"
    r"(?P<m>(?:whatsapp ?)?(?:video ?anruf|video ?call|video ?telefonat|sprach ?anruf|anruf))"
    r"(?: (?:per|ueber) whatsapp)? (?:mit|an|bei|fuer|zu) %s$" % _WER,
))
_NICHT_WER = {"mich", "dich", "uns", "euch", "ihn", "sie", "es", "mir", "zurueck", "niemanden", "keinen"}
_ARTIKEL = re.compile(r"^(?:den|die|dem|der|meinen|meine|meinem|meiner|herrn|herr|frau|bei) ")


def befehl_lesen(text, name="Jarvis"):
    """("daniel", "video"|"sprache") if the whole sentence asks for a call, else None. Pure."""
    u = _kern(text, name)
    for muster in _BEFEHLE:
        t = muster.match(u)
        if not t:
            continue
        wer = _ARTIKEL.sub("", t.group("wer"))
        if not wer or set(wer.split()) & _NICHT_WER:
            return None
        return wer, "video" if "video" in (t.group("m") or "") else "sprache"
    return None


JA = {"ja", "jawohl", "jap", "jep", "ja gerne", "ja gern", "gerne", "ja klar", "klar", "ja genau", "genau", "ja mach",
      "ja mach das", "mach", "mach das", "ja los", "ja ruf an", "ruf an", "ja ruf ihn an", "ja ruf sie an", "ruf ihn an",
      "ruf sie an", "ja anrufen", "anrufen", "ja bitte anrufen", "ja ruf", "ja mach los", "ja richtig", "richtig"}
NEIN = {"nein", "nee", "ne", "noe", "nein danke", "abbrechen", "abbruch", "brich ab", "stopp", "stop", "halt",
        "lass es", "lass das", "lieber nicht", "doch nicht", "nicht anrufen", "nein nicht anrufen", "vergiss es",
        "nein lass es", "nein abbrechen", "nein stopp", "auf keinen fall"}
ENDE = {"anruf ist vorbei", "anruf vorbei", "der anruf ist vorbei", "anruf beendet", "der anruf ist beendet",
        "videoanruf ist vorbei", "videoanruf beendet", "ich habe aufgelegt", "aufgelegt"}


def antwort_lesen(text, name="Jarvis"):
    """"ja", "nein" or None: only a short, clear answer counts. Pure."""
    u = _kern(text, name)
    return "ja" if u in JA else "nein" if u in NEIN else None


# ------------------------------------------------------------------ contacts
def nummer_pruefen(roh):
    """"+49 171 / 123-45" -> "+4917112345". Raises ValueError."""
    n = re.sub(r"[\s/().-]", "", str(roh or ""))
    if n.startswith("00"):
        n = "+" + n[2:]
    if not NUMMER_RE.match(n):
        raise ValueError("Nummer „%s“: bitte mit Ländervorwahl, z. B. +49 171 1234567." % str(roh)[:30])
    return n


def kontakte_pruefen(liste):
    """The list as the window sends it -> cleaned list. Raises ValueError with a reason for the user."""
    if not isinstance(liste, list) or len(liste) > MAX_KONTAKTE:
        raise ValueError("Höchstens %d Kontakte." % MAX_KONTAKTE)
    aus, namen = [], set()
    for e in liste:
        if not isinstance(e, dict):
            raise ValueError("Ungültiger Eintrag.")
        name = " ".join(str(e.get("name") or "").split())[:60]
        if not normal(name):
            raise ValueError("Jeder Kontakt braucht einen Namen.")
        if normal(name) in namen:
            raise ValueError("„%s“ steht doppelt in der Liste." % name)
        namen.add(normal(name))
        roh = e.get("rufnamen") or []
        if isinstance(roh, str):
            roh = roh.split(",")
        if not isinstance(roh, list):
            raise ValueError("Rufnamen bitte mit Komma trennen.")
        rufnamen = [" ".join(str(r).split())[:40] for r in roh if normal(r)][:8]
        whatsapp = " ".join(str(e.get("whatsapp") or "").split())[:80] or name
        aus.append({"name": name, "rufnamen": rufnamen, "whatsapp": whatsapp, "nummer": nummer_pruefen(e.get("nummer"))})
    return aus


def kontakt_finden(kontakte, wer):
    """Every contact the spoken name may mean: the full name, the first name, or a call name. Exact, never similar."""
    w = _ARTIKEL.sub("", normal(wer))
    if not w:
        return []
    out = []
    for k in kontakte:
        namen = {normal(k["name"]), normal(k["name"]).split(" ")[0]} | {normal(r) for r in k.get("rufnamen") or ()}
        if w in namen:
            out.append(k)
    return out


def verdeckt(nummer):
    """+49 … 67 for the card: enough to recognise, not the whole number."""
    return nummer[:3] + " … " + nummer[-2:]


# ------------------------------------------------------------------ the service
class VideoAnruf(object):
    def __init__(self, app, uia=None):
        self.app = app
        self.uia = uia or uia_modul
        self.ordner = os.path.join(app.daten, "videoanruf")
        self.pfad = os.path.join(self.ordner, "kontakte.json")
        self.protokoll_pfad = os.path.join(self.ordner, "protokoll.txt")
        self.sperre = threading.Lock()
        self.log_sperre = threading.Lock()      # melden() is also called while self.sperre is held
        self.anfrage = None           # {id, name, art, zeit}: the question waiting for the yes
        self.anruf = None             # the running call (phase beginn -> waehlt -> laeuft -> ende)
        self.letzter = None           # the last call that ended, for the page
        self.zuletzt = 0.0            # start of the last call (rate limit)
        self.takt = 2.0               # s between two looks whether the call still runs
        self.kamera_warten = KAMERA_WARTEN
        self.zeilen = []

    # --------------------------------------------------------------- contacts and log
    def kontakte(self):
        d = dateien.json_lesen(self.pfad, {})
        try:
            return kontakte_pruefen(d.get("kontakte") if isinstance(d, dict) else [])
        except ValueError:
            return []

    def kontakte_setzen(self, liste):
        k = kontakte_pruefen(liste)
        os.makedirs(self.ordner, exist_ok=True)
        dateien.json_schreiben(self.pfad, {"kontakte": k})
        return k

    def melden(self, text):
        """One line of the call log: name and outcome, never a number or anything WhatsApp shows."""
        zeile = time.strftime("%d.%m. %H:%M ") + text
        with self.log_sperre:
            self.zeilen = (self.zeilen + [zeile])[-20:]
            try:
                os.makedirs(self.ordner, exist_ok=True)
                with open(self.protokoll_pfad, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d ") + zeile + "\n")
            except OSError:
                pass

    # --------------------------------------------------------------- state
    def _offen(self, jetzt=None):
        """The waiting question, or None; an expired one is dropped. Call with the lock held."""
        a = self.anfrage
        if a and (jetzt or time.time()) - a["zeit"] > GUELTIG:
            self.anfrage = None
            self.melden("Anfrage an %s abgelaufen (keine Antwort)" % a["name"])
            return None
        return a

    def laeuft(self):
        with self.sperre:
            return bool(self.anruf)

    def hindernis(self, jetzt=None):
        """Why no call can be prepared or started now, or ""."""
        if not self.app.einstellungen.wert("videoanruf_an"):
            return "WhatsApp-Anrufe sind aus (Einstellungen → Videoanruf)."
        grund = self.uia.hindernis()
        if grund:
            return grund
        if self.anruf:
            return "Es läuft schon ein Anruf."
        rest = ABSTAND - ((jetzt or time.time()) - self.zuletzt)
        if rest > 0:
            return "Gerade eben wurde schon angerufen. Versuch es in %d Sekunden noch einmal." % int(rest + 0.99)
        return ""

    def stand(self):
        with self.sperre:
            a, r, l = self._offen(), self.anruf, self.letzter
            return {"anfrage": a and {"id": a["id"], "name": a["name"], "art": a["art"], "nummer": a["verdeckt"],
                                      "rest": max(0, int(GUELTIG - (time.time() - a["zeit"])))},
                    "anruf": r and {"id": r["id"], "name": r["name"], "art": r["art"], "phase": r["phase"],
                                    "seit": r["seit"], "hinweis": r["hinweis"]},
                    "letzter": l, "protokoll": list(self.zeilen)}

    # --------------------------------------------------------------- the question
    def vorbereiten(self, wer, art):
        """Looks the name up in the own list and opens a question. Never dials. Returns (ok, text)."""
        art = "video" if art == "video" else "sprache"
        with self.sperre:
            grund = self.hindernis()
            if grund:
                return False, grund
            treffer = kontakt_finden(self.kontakte(), wer)
            if not treffer:
                return False, "„%s“ steht nicht in deiner Anrufliste. Trag die Person im Fenster „Anrufliste“ ein." \
                    % " ".join(str(wer).split())[:40]
            if len(treffer) > 1:
                namen = [k["name"] for k in treffer[:4]]
                return False, "Meinst du %s oder %s?" % (", ".join(namen[:-1]), namen[-1])
            k = treffer[0]
            self.anfrage = {"id": uuid.uuid4().hex, "name": k["name"], "art": art, "zeit": time.time(),
                            "verdeckt": verdeckt(k["nummer"])}
        return True, "Soll ich %s %s?" % (k["name"], "per Video anrufen" if art == "video" else "anrufen")

    def abbrechen(self, grund):
        with self.sperre:
            a, self.anfrage = self._offen(), None
        if a:
            self.melden("Anruf an %s abgebrochen (%s)" % (a["name"], grund))
        return bool(a)

    def befehl(self, text, senden=None):
        """Hook of the chat, for a message typed or spoken at this PC, before any AI. None: not for this plugin."""
        if getattr(senden, "ohne_mensch", False) or not self.app.einstellungen.wert("videoanruf_an"):
            return None
        name = self.app.einstellungen.alle().get("name")
        u = _kern(text, name)
        if self.laeuft():
            if u in ENDE:
                self.beenden()
                return "Okay, ich höre wieder zu."
            return None
        with self.sperre:
            a = self._offen()
        if a:
            antwort = antwort_lesen(text, name)
            if antwort == "ja":
                return self.starten(a["id"], "sprache")
            self.abbrechen("Nein" if antwort == "nein" else "andere Antwort")
            if antwort == "nein":
                return "Okay, ich rufe nicht an."
        b = befehl_lesen(text, name)
        return self.vorbereiten(*b)[1] if b else None

    def zusage(self, aid, text=None, klick=False):
        """The yes from the page: a click on the card, or the user's own words in a Live call. Returns (status, dict)."""
        with self.sperre:
            a = self._offen()
        if not a or not isinstance(aid, str) or a["id"] != aid:
            return 409, {"ok": False, "fehler": "Keine offene Anfrage mehr. Sag es bitte noch einmal."}
        if not klick:
            antwort = antwort_lesen(text, self.app.einstellungen.alle().get("name"))
            if antwort == "nein":
                self.abbrechen("Nein")
                return 200, {"ok": True, "gestartet": False, "text": "Okay, ich rufe nicht an."}
            if antwort != "ja":
                return 200, {"ok": True, "gestartet": False}          # other words of the call: still waiting
        text = self.starten(aid, "klick" if klick else "live")
        return 200, {"ok": True, "gestartet": self.laeuft(), "text": text}

    # --------------------------------------------------------------- the call
    def starten(self, aid, wie):
        """Only after a yes of the user (wie: sprache, live, klick). Starts the call in the background."""
        with self.sperre:
            a = self._offen()
            if not a or a["id"] != aid:
                return "Die Frage ist abgelaufen. Sag es bitte noch einmal."
            self.anfrage = None
            grund = self.hindernis()
            if grund:
                return grund
            kontakt = next((k for k in self.kontakte() if k["name"] == a["name"]), None)
            if not kontakt:
                return "%s steht nicht mehr in deiner Anrufliste." % a["name"]
            self.zuletzt = time.time()
            anruf = {"id": a["id"], "name": a["name"], "art": a["art"], "phase": "beginn", "seit": time.time(),
                     "hinweis": "", "frei": threading.Event(), "stopp": threading.Event()}
            self.anruf = anruf
        self.melden("%s an %s bestätigt (%s)" % ("Videoanruf" if a["art"] == "video" else "Anruf", a["name"], wie))
        threading.Thread(target=self._ablauf, args=(anruf, kontakt), daemon=True).start()
        return "Ich rufe %s %s." % (a["name"], "per Video an" if a["art"] == "video" else "an")

    def kamera_frei(self, aid):
        with self.sperre:
            r = self.anruf
        if r and r["id"] == aid:
            r["frei"].set()
            return True
        return False

    def beenden(self):
        """"Anruf ist vorbei" (button or typed): Jarvis listens again. Never hangs up in WhatsApp."""
        with self.sperre:
            r = self.anruf
        if r:
            r["stopp"].set()
        return bool(r)

    def _phase(self, anruf, phase):
        with self.sperre:
            anruf["phase"] = phase

    def _ende(self, anruf, grund, text=""):
        with self.sperre:
            if self.anruf is not anruf:
                return
            self.anruf = None
            self.letzter = {"id": anruf["id"], "name": anruf["name"], "grund": grund, "text": text, "ende": time.time()}
        art = "Videoanruf" if anruf["art"] == "video" else "Anruf"
        if grund == "fehler":
            self.melden("%s an %s nicht gestartet: %s" % (art, anruf["name"], text))
        else:
            self.melden("%s an %s beendet (%s)" % (art, anruf["name"], grund))

    def _ablauf(self, anruf, kontakt):
        s = self.app.einstellungen.alle()
        knoepfe = {"video": s.get("videoanruf_knopf_video") or [], "sprache": s.get("videoanruf_knopf_sprache") or [],
                   "menue": s.get("videoanruf_knopf_menue") or [], "auflegen": s.get("videoanruf_knopf_auflegen") or []}
        try:
            anruf["frei"].wait(self.kamera_warten)       # the page pauses Jarvis and lends the camera
            if anruf["stopp"].is_set():
                return self._ende(anruf, "abgebrochen")
            self._phase(anruf, "waehlt")
            baum = self.uia.Baum()
            self.uia.anrufen(kontakt["nummer"], kontakt["whatsapp"], anruf["art"] == "video", knoepfe,
                             weg=s.get("videoanruf_deeplink") or "send", baum=baum)
        except self.uia.UiaFehler as e:
            return self._ende(anruf, "fehler", str(e))
        except Exception as e:                          # never retried by itself
            return self._ende(anruf, "fehler", "Die WhatsApp-Steuerung ist abgestürzt (%s)." % type(e).__name__)
        self._phase(anruf, "laeuft")
        self.melden("%s an %s gestartet" % ("Videoanruf" if anruf["art"] == "video" else "Anruf", anruf["name"]))
        self._ueberwachen(anruf, baum, knoepfe["auflegen"], int(s.get("videoanruf_max_minuten") or 180) * 60)

    def _ueberwachen(self, anruf, baum, auflegen, hoechstens):
        beginn, gesehen, weg = time.monotonic(), False, 0
        while not anruf["stopp"].wait(self.takt):
            if time.monotonic() - beginn > hoechstens:
                return self._ende(anruf, "Höchstdauer")
            try:
                da = self.uia.laeuft(baum, auflegen)
            except Exception:
                da = None                                # not known this time
            if da:
                gesehen, weg = True, 0
            elif da is False and gesehen:
                weg += 1
                if weg >= 2:
                    return self._ende(anruf, "aufgelegt")
            elif not gesehen and time.monotonic() - beginn > ERKENNEN and not anruf["hinweis"]:
                with self.sperre:
                    anruf["hinweis"] = "Das Ende des Anrufs erkenne ich nicht. Klick auf „Anruf ist vorbei“, wenn ihr fertig seid."
        self._ende(anruf, "von Hand beendet")


# ------------------------------------------------------------------ tool for Gemini Live
def _tool(ktx, args):
    va = ktx.app.dienste.get(NAME)
    if not va or not getattr(ktx, "nutzer_am_pc", False):
        raise WerkzeugFehler("Anrufe startet nur der Nutzer selbst an diesem PC.")
    if getattr(ktx, "fremd", False):
        raise WerkzeugFehler("In diesem Gespräch wurde fremder Text gelesen (Websuche, Mail). Danach bereite ich keinen "
                             "Anruf vor. Der Nutzer kann es in einem neuen Gespräch noch einmal sagen.")
    if getattr(ktx.senden, "ohne_mensch", False):
        raise WerkzeugFehler("Ohne Mensch wird nicht angerufen.")
    ok, text = va.vorbereiten(args.get("kontakt"), str(args.get("art") or "").strip().lower())
    if not ok:
        return "NICHT AUSGEFÜHRT: " + text + " Sag das dem Nutzer kurz."
    return ("Noch nicht angerufen. Frag den Nutzer jetzt wörtlich: „%s“ und warte auf seine Antwort. Ob er zustimmt, "
            "prüft Jarvis selbst an seinen eigenen Worten oder einem Klick auf die Karte. Du kannst den Anruf nicht "
            "auslösen. Sag nicht, dass du schon anrufst." % text)


def einrichten(app):
    va = VideoAnruf(app)
    app.dienste[NAME] = va

    def nur_pc(fn):
        def route(a):
            if a.geraet:
                return 403, {"ok": False, "fehler": "Anrufe gibt es nur an diesem PC."}
            return fn(a)
        return route

    def status(a):
        return dict(va.stand(), ok=True, an=bool(app.einstellungen.wert("videoanruf_an")), hindernis=va.uia.hindernis(),
                    gueltig=GUELTIG)

    def kontakte_lesen(a):
        return {"ok": True, "kontakte": va.kontakte()}

    def kontakte_schreiben(a):
        try:
            return {"ok": True, "kontakte": va.kontakte_setzen(a.daten.get("kontakte"))}
        except ValueError as e:
            return 400, {"ok": False, "fehler": str(e)}

    def zusage(a):
        if not app.einstellungen.wert("videoanruf_an"):
            return 409, {"ok": False, "fehler": "WhatsApp-Anrufe sind aus."}
        klick = a.daten.get("klick") is True
        text = a.daten.get("text")
        if not klick and not isinstance(text, str):
            return 400, {"ok": False, "fehler": "text oder klick fehlt."}
        return va.zusage(a.daten.get("id"), text=(text or "")[:200], klick=klick)

    def abbrechen(a):
        va.abbrechen("Knopf")
        return {"ok": True}

    def kamera_frei(a):
        return {"ok": va.kamera_frei(a.daten.get("id"))}

    def ende(a):
        return {"ok": va.beenden()}

    app.route("GET", "/api/plugin/videoanruf/status", nur_pc(status))
    app.route("GET", "/api/plugin/videoanruf/kontakte", nur_pc(kontakte_lesen))
    app.route("POST", "/api/plugin/videoanruf/kontakte", nur_pc(kontakte_schreiben))
    app.route("POST", "/api/plugin/videoanruf/zusage", nur_pc(zusage))
    app.route("POST", "/api/plugin/videoanruf/abbrechen", nur_pc(abbrechen))
    app.route("POST", "/api/plugin/videoanruf/kamera_frei", nur_pc(kamera_frei))
    app.route("POST", "/api/plugin/videoanruf/ende", nur_pc(ende))
    if "videoanruf_vorbereiten" not in REGISTER:
        registrieren(Werkzeug(
            "videoanruf_vorbereiten", "Bereitet einen WhatsApp-Anruf vor, wenn der Nutzer gerade jemanden anrufen will "
            "(„Ruf Daniel per Video an“, „Ruf Petra an“). kontakt: der Name, wie der Nutzer ihn gesagt hat. art: video "
            "oder sprache. Wählt nie selbst: Danach fragst du den Nutzer mit dem zurückgegebenen Satz.",
            {"kontakt": "Name wie gesagt", "art": "video oder sprache"}, _tool, "pc", pflicht=("kontakt",),
            verfuegbar=lambda k: bool(getattr(k, "nutzer_am_pc", False) and k.app.dienste.get(NAME)
                                      and k.app.einstellungen.wert("videoanruf_an") and not getattr(k, "fremd", False))))
