# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul stimme: Vorlesen mit der Browser-Stimme, einer lokalen Stimme (Phonon, Piper), Gemini Flash oder ElevenLabs.

Lokale Stimme: Phonon (jarvis/kern/phonon.py) bzw. Piper. Fehlt Phonon oder scheitert es, spricht Piper. Text und Ton
bleiben auf dem PC.

Browser-Stimme: läuft im Browser. Achtung, manche Browser-Stimmen (z. B. „Google Deutsch“ in Chrome) sind Online-Stimmen
und schicken den Text an den Hersteller. Bei „Strikt lokal“ nimmt Jarvis nur Stimmen, die der Browser als lokal meldet,
sonst bleibt er stumm.

Gemini Flash (jarvis/kern/gemini_tts.py): Der Antworttext geht an Google, auch der der lokalen KI; wer die Stimme
wählt oder ruft, will das. Nicht an Google gehen: alles bei „Strikt lokal“, Zugangsdaten und als privat erkannte
Texte (wie beim Gedächtnis für Gemini Live), Ansagen ohne ausdrückliche Freigabe. Dann, und wenn Google ablehnt oder
das Anfrage- oder Kostenlimit greift, liest die lokale Stimme (POST /api/stimme).

ElevenLabs: Der Text geht an ElevenLabs (Cloud). Deshalb:
- bei „Strikt lokal“ gesperrt
- Antworten aus lokalen oder privaten Gesprächen gehen NICHT an ElevenLabs, außer du erlaubst es ausdrücklich
  („Lokale Antworten an ElevenLabs“). Dann liest die Browser-Stimme vor. (2.1 hat hier nicht unterschieden.)
- Zwischenspeicher (optional, Standard aus): gleiche Sätze kosten nur einmal. Die Audiodateien enthalten den
  gesprochenen Text und liegen in daten/stimme_cache/.
"""
import atexit
import base64
import hashlib
import os
import re
import subprocess
import uuid
import urllib.error
import urllib.parse

from jarvis.ki import anbieter, privat
from jarvis.kern import gemini_tts, netz, phonon, protokoll, sprechtext
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import Abgebrochen, JarvisFehler
from jarvis.module.gedaechtnis import VERBOTEN_RE

NAME = "stimme"
TITEL = "Stimme"
G = "stimme"
# Local speech programs and models (Whisper, Piper, Phonon). Used to prefill the paths if the files exist;
# Phonon is always looked for in its subfolder "phonon".
STIMME_ORDNER = os.environ.get("JARVIS_STIMME_ORDNER", r"E:\KI-Modelle\stimme")


def standard_pfad(*teile):
    pfad = os.path.join(STIMME_ORDNER, *teile) if STIMME_ORDNER else ""
    return pfad if pfad and os.path.isfile(pfad) else ""


def nur_browser(s):
    """The browser voice is wanted itself: "Browser" is chosen and the offline fallback voice must not replace it."""
    return s.get("stimme") == "browser" and s.get("ersatz_stimme_lokal") is False


FUELL_STANDARD = """[start]
Moment, ich schau mir das an.
Alles klar, ich kümmere mich drum.
Sekunde, ich sortiere das kurz.
[suche]
Ich schau mal, was das Netz dazu sagt.
Ich suche dir das raus.
[treffer]
Da kommt was rein, ich werte es aus.
Die ersten Treffer sind da.
[werkzeug]
Ich erledige das gerade.
Einen Schritt noch.
[bot]
Ich frage kurz einen Kollegen aus dem Team.
[warten]
Dauert einen Moment länger, bleib dran."""
FUELL_ARTEN = ("start", "suche", "treffer", "werkzeug", "bot", "warten")


def aussprache_paare(text):
    """The setting "aussprache" as [(written, spoken)]: lines (or ;) of "Ralph = Ralf", at most 100."""
    paare = []
    for zeile in re.split(r"[\n;]", str(text or "")):
        if "=" in zeile and not zeile.strip().startswith("#"):
            a, b = (x.strip() for x in zeile.split("=", 1))
            if a and b and len(paare) < 100:
                paare.append((a[:60], b[:60]))
    return paare


def aussprechen(text, paare):
    """The spoken form: every written word of the list replaced as a whole word (also with a genitive s: Ralphs),
    case ignored."""
    for a, b in paare:
        text = re.sub(r"(?<!\w)%s(?=(?:s|es)?(?!\w))" % re.escape(a), b.replace("\\", "\\\\"), text, flags=re.I)
    return text


def darf_an_google(s, text):
    """Why this text must not go to Google for reading out, or "". The same rule as the memory notes of Gemini Live
    (a help, no guarantee): credentials and entries marked private never, with the privacy switch on nothing that
    looks private."""
    if s.get("strikt_lokal"):
        return "Strikt lokal ist an: Gemini Flash ist gesperrt."
    if VERBOTEN_RE.search(text):
        return "Klingt nach Zugangsdaten: bleibt auf dem PC."
    gruende = privat.erkennen(text, s.get("privat_woerter"))
    if "als privat markiert" in gruende or (gruende and s.get("privat_weiche")):
        return "Als privat erkannt (%s): bleibt auf dem PC." % ", ".join(gruende)
    return ""


def fuellsaetze_lesen(text):
    out, art = {}, "start"
    for zeile in str(text or "").splitlines():
        z = zeile.strip()
        if not z or z.startswith("#"):
            continue
        m = re.match(r"^\[\s*([a-zäöü_]+)\s*\]$", z, re.I)
        if m:
            art = m.group(1).lower()
            continue
        if art in FUELL_ARTEN and len(out.setdefault(art, [])) < 20:
            out[art].append(z[:160])
    return out


OPTIONEN = [
    Option("stimme", "wahl", "browser", G, "Stimme",
           "Wer vorliest. Phonon: die neue Stimme auf diesem PC (Anton oder Jette). Piper: die ältere Stimme auf diesem "
           "PC; sie springt auch ein, wenn Phonon fehlt. Browser: Stimme des Browsers (ist die Ersatz-Stimme an, liest "
           "stattdessen Phonon bzw. Piper vor, außer „Ersatz-Stimme statt Browser-Stimme“ ist aus). Gemini Flash: "
           "natürliche Stimme von Google, der Antworttext geht dorthin; fällt sie aus, liest die lokale Stimme. "
           "ElevenLabs: Stimme aus dem Internet.",
           wahl=["browser", "phonon", "piper", "gemini", "elevenlabs", "aus"],
           namen={"browser": "Browser", "phonon": "Phonon (lokal)", "piper": "Piper (lokal)",
                  "gemini": "Gemini Flash (Cloud)", "elevenlabs": "ElevenLabs (Cloud)", "aus": "aus"}),
    Option("gemini_tts_stimme", "wahl", gemini_tts.STIMMEN[0], G, "Gemini Flash: Stimme",
           "Wer spricht, wenn Gemini Flash vorliest oder du „Flash“ rufst. Wirkt ab dem nächsten Satz.",
           wahl=gemini_tts.STIMMEN),
    Option("gemini_tts_stil", "text", gemini_tts.STIL, G, "Gemini Flash: Sprechstil",
           "In eigenen Worten, wie gesprochen werden soll. Wird nicht vorgelesen. Leer = ohne Vorgabe.", max_laenge=300),
    Option("gemini_tts_limit", "int", 10, G, "Gemini Flash: Anfragen je Minute",
           "So oft fragt Jarvis die Stimme höchstens in einer Minute, danach liest die lokale Stimme. Google lehnt "
           "darüber hinaus ab. Dein Limit steht in AI Studio unter „Rate limits“.", minimum=1, maximum=1000),
    Option("phonon_stimme", "wahl", "anton", G, "Lokale Stimme (Phonon)",
           "Wer spricht, wenn Phonon vorliest. Wirkt ab dem nächsten Satz.",
           wahl=list(phonon.STIMMEN), namen={"anton": "Anton (männlich)", "jette": "Jette (weiblich)"}),
    Option("satzweise", "bool", True, G, "Satzweise vorlesen",
           "Die Stimme beginnt nach dem ersten Satz, nicht erst nach der ganzen Antwort."),
    Option("piper_pfad", "text", standard_pfad("piper", "piper.exe"), G, "Piper-Programm",
           "Voller Pfad zu piper.exe (Windows) bzw. piper. Download: github.com/rhasspy/piper (Releases).", max_laenge=400),
    Option("piper_stimme", "text", standard_pfad("piper", "de_DE-thorsten-high.onnx"), G, "Piper-Stimme",
           "Voller Pfad zur Stimmdatei *.onnx (daneben muss die gleichnamige *.onnx.json liegen), z. B. de_DE-thorsten-medium.onnx.",
           max_laenge=400),
    Option("mikro", "wahl", "aus", G, "Mikrofon",
           "Nur auf Knopfdruck, nach jeder Antwort wieder zuhören oder dauernd zuhören. "
           "Die Spracherkennung des Browsers nutzt einen Online-Dienst (Chrome/Edge) und ist bei „Strikt lokal“ gesperrt.",
           wahl=["aus", "nach_antwort", "immer"], namen={"aus": "nur auf Knopfdruck", "nach_antwort": "nach jeder Antwort", "immer": "immer"}),
    Option("gespraech_folge_sekunden", "int", 8, G, "Gesprächsmodus: auf eine Folgefrage warten (Sekunden)",
           "Nach „Hey Jarvis“ oder einem Klick hört Jarvis nach jeder Antwort so lange noch einmal zu, ohne Weckwort. "
           "„Das war’s“ oder „Danke, tschüss“ beendet sofort. 0 = aus. Gilt, wenn das Mikrofon auf „nur auf "
           "Knopfdruck“ steht. Im Live-Gespräch legt Jarvis so lange nach seiner Antwort auf, wenn du nichts mehr "
           "sagst (0 = gleich nach der Antwort). Danach reagiert er nur noch auf das Weckwort.", minimum=0, maximum=60),
    Option("sprechpause_ms", "int", 1500, G, "Sprechpause bis zum Satzende (Millisekunden)",
           "So lange darfst du beim Sprechen Luft holen, bevor Jarvis deine Antwort für fertig hält. Gilt für Whisper "
           "auf diesem PC und für Gemini Live (ab dem nächsten Gespräch), nicht für die Spracherkennung des Browsers. "
           "In einer Fragerunde gibt Jarvis dir eine Sekunde mehr. Höher: lange Antworten werden nicht abgeschnitten, "
           "dafür antwortet Jarvis etwas später.", minimum=600, maximum=4000),
    Option("gespraech_ton", "bool", True, G, "Gesprächsmodus: leiser Ton",
           "Ein Ton, wenn Jarvis wieder zuhört, und zwei fallende, wenn das Gespräch vorbei ist."),
    Option("weckwort_an", "bool", False, G, "Nur auf Weckwort reagieren", "Jarvis reagiert nur, wenn das Wort fällt."),
    Option("weckwort", "text", "Jarvis", G, "Weckwort", max_laenge=30),
    Option("browser_stimme", "text", "", G, "Browser-Stimme", "Name der Stimme. Leer = Standard des Browsers.", max_laenge=120),
    Option("tempo", "float", 1.0, G, "Tempo", minimum=0.5, maximum=2.0, regler=(0.05, "×")),
    Option("tonhoehe", "float", 1.0, G, "Tonhöhe", minimum=0.5, maximum=2.0, regler=(0.05, "×")),
    Option("lautstaerke", "float", 1.0, G, "Lautstärke", minimum=0.0, maximum=1.0, regler=(0.05, "%")),
    Option("eleven_key", "text", "", G, "ElevenLabs-Schlüssel", geheim=True, max_laenge=300),
    Option("eleven_voice", "text", "", G, "ElevenLabs-Stimmen-ID", max_laenge=80),
    Option("eleven_modell", "text", "eleven_multilingual_v2", G, "ElevenLabs-Modell", max_laenge=80),
    Option("stimme_lokal_cloud", "bool", False, "datenschutz", "Lokale Antworten an ElevenLabs",
           "Aus: Antworten aus lokalen oder privaten Gesprächen liest die Browser-Stimme vor."),
    Option("fuellsaetze_an", "bool", False, G, "Füllsätze",
           "Während Jarvis arbeitet, sagt er kurz, was gerade wirklich passiert (Suche, Werkzeug, Bot …). Mit derselben "
           "Stimme wie die Antworten, auch mit ElevenLabs (jeder Satz wird einmal erzeugt und gespeichert) oder einer "
           "lokalen Stimme."),
    Option("fuellsaetze", "text", FUELL_STANDARD, G, "Füllsätze je Arbeitsschritt",
           "Abschnitte [start], [suche], [treffer], [werkzeug], [bot], [warten]. Eine Zeile je Satz.", max_laenge=4000),
    Option("aussprache", "text", "Ralph = Ralf", G, "Aussprache",
           "Wie Wörter gesprochen werden, eine Zeile je Wort: geschrieben = gesprochen, z. B. Ralph = Ralf. Gilt nur "
           "für das Vorlesen (Phonon, Piper, Gemini Live als Stimme), im Chat bleibt die Schreibweise.",
           max_laenge=3000),
    Option("stimme_cache", "bool", False, G, "Stimmen-Zwischenspeicher",
           "Gleiche Sätze kosten nur einmal. Die Audiodateien liegen in daten/stimme_cache."),
]
ELEVEN_URL = "https://api.elevenlabs.io"          # in Tests überschrieben
MAX_TEXT = 1200
CACHE_MAX = 300
TEIL_MAX = 320            # Zeichen je vorgelesenem Teil (ein bis wenige Sätze)
ABKUERZUNGEN = {"z", "b", "bzw", "ca", "usw", "etc", "dr", "nr", "st", "vgl", "d", "h", "u", "a", "o", "s", "ggf", "inkl",
                "evtl", "mio", "mrd", "bspw", "str", "jh", "prof", "hr", "fr", "tel", "abs", "bzgl"}
PIPER_ZEIT = 30


def saetze(text, laenge=TEIL_MAX):
    """Teilt eine Antwort in vorlesbare Teile: an Satzenden, kurze Sätze zusammengefasst, lange hart gekürzt.
    Abkürzungen wie „z. B.“ und Zahlen wie „1. Mai“ trennen nicht. Gleiche Eingabe gibt immer gleiche Teile."""
    text = re.sub(r"\s+", " ", (text or "").strip())[:MAX_TEXT * 4]
    stuecke, start = [], 0
    for m in re.finditer(r"[.!?…:;]+[\"'»)\]]*\s", text):
        ende = m.end()
        vorher = text[start:m.start()].split(" ")[-1]
        if vorher[-1:].isdigit() or vorher.strip("(").lower().rstrip(".").split(".")[-1] in ABKUERZUNGEN:
            continue
        stuecke.append(text[start:ende].strip())
        start = ende
    if text[start:].strip():
        stuecke.append(text[start:].strip())
    teile = []
    for st in stuecke:
        while len(st) > laenge:
            schnitt = st.rfind(" ", 0, laenge)
            schnitt = schnitt if schnitt > laenge // 2 else laenge
            teile.append(st[:schnitt].strip())
            st = st[schnitt:].strip()
        if len(teile) > 1 and len(teile[-1]) + len(st) + 1 <= 160:  # kurze Sätze zusammen (nicht der erste: schneller Start)
            teile[-1] += " " + st
        elif st:
            teile.append(st)
    return teile


def piper_ausfuehren(befehl, eingabe):
    """Eigene Funktion, damit Tests sie ersetzen können. Gibt den Rückgabewert des Programms zurück."""
    try:
        return subprocess.run(befehl, input=eingabe, capture_output=True, timeout=PIPER_ZEIT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except subprocess.TimeoutExpired:
        raise JarvisFehler(504, "Piper hat zu lange gebraucht.")
    except OSError as e:
        raise JarvisFehler(502, "Piper ließ sich nicht starten: %s" % e)


class Stimme(object):
    def __init__(self, app):
        self.app = app
        self.ordner = os.path.join(app.daten, "stimme_cache")
        self.ordner_tmp = os.path.join(app.daten, "stimme_tmp")
        self.phonon = phonon.Phonon(lambda: STIMME_ORDNER)
        self.gemini_grenze = gemini_tts.Grenze()

    def _cache_pfad(self, s, text):
        h = hashlib.sha256(("%s|%s|%s" % (s.get("eleven_voice"), s.get("eleven_modell"), text)).encode("utf-8")).hexdigest()[:40]
        return os.path.join(self.ordner, h + ".mp3")

    def _aufraeumen(self):
        try:
            dateien = sorted((os.path.join(self.ordner, n) for n in os.listdir(self.ordner) if n.endswith(".mp3")),
                             key=os.path.getmtime)
            for p in dateien[:-CACHE_MAX]:
                os.remove(p)
        except OSError:
            pass

    def piper_grund(self, s):
        """Why Piper cannot speak, or "" if it can."""
        prog, modell = (s.get("piper_pfad") or "").strip(), (s.get("piper_stimme") or "").strip()
        if os.path.basename(prog).lower() not in ("piper", "piper.exe") or not os.path.isfile(prog):
            return "Piper: Programm nicht gefunden. In den Einstellungen den Pfad zu piper.exe eintragen."
        if not modell.lower().endswith(".onnx") or not os.path.isfile(modell) or not os.path.isfile(modell + ".json"):
            return "Piper: Stimme nicht gefunden (*.onnx mit *.onnx.json daneben)."
        return ""

    def lokal_name(self, s):
        """Which local voice speaks: "phonon", or "piper" if it is chosen or Phonon cannot."""
        return "piper" if s.get("stimme") == "piper" or self.phonon.grund(s) else "phonon"

    def lokal_grund(self, s):
        """Why no local voice can speak, or "" if one can."""
        if self.lokal_name(s) == "phonon" or not self.piper_grund(s):
            return ""
        return " ".join(([] if s.get("stimme") == "piper" else [self.phonon.grund(s)]) + [self.piper_grund(s)])

    def lokal(self, s, text, art="phonon"):
        """WAV data from a local voice. art "piper": Piper. art "phonon": Phonon, Piper if Phonon is missing or fails."""
        if art == "phonon":
            grund = self.phonon.grund(s)
            if not grund:
                try:
                    return self.phonon.sprechen(s, self._sprechbar(s, text))
                except JarvisFehler as e:
                    if e.code == 400 or self.piper_grund(s):
                        raise
                    protokoll.fehler("%s Piper springt ein." % e.text)
            elif self.piper_grund(s):
                raise JarvisFehler(409, "%s %s" % (grund, self.piper_grund(s)))
        return self.piper(s, text)

    @staticmethod
    def _sprechbar(s, text):
        text = aussprechen(text.strip()[:MAX_TEXT], aussprache_paare(s.get("aussprache")))
        if (s.get("sprache") or "de-DE").startswith("de"):
            text = sprechtext.sprechtext(text)
        if not text:
            raise JarvisFehler(400, "Nichts zum Vorlesen.")
        return text

    def piper(self, s, text):
        """Lokale Stimme: startet das eingestellte Piper-Programm (keine Shell, feste Argumente, Zeitlimit).
        Gibt WAV-Daten zurück. Nur Programme mit dem Namen piper/piper.exe und Stimmen *.onnx."""
        grund = self.piper_grund(s)
        if grund:
            raise JarvisFehler(409, grund)
        prog, modell = s["piper_pfad"].strip(), s["piper_stimme"].strip()
        text = self._sprechbar(s, text)
        os.makedirs(self.ordner_tmp, exist_ok=True)
        ziel = os.path.join(self.ordner_tmp, "teil-%s.wav" % uuid.uuid4().hex)
        tempo = float(s.get("tempo") or 1.0)
        try:
            ergebnis = piper_ausfuehren([prog, "--model", modell, "--output_file", ziel,
                                         "--length_scale", "%.2f" % (1.0 / max(0.5, min(2.0, tempo)))],
                                        text.encode("utf-8"))
            if ergebnis != 0 or not os.path.isfile(ziel):
                raise JarvisFehler(502, "Piper konnte nicht sprechen (Rückgabe %s)." % ergebnis)
            with open(ziel, "rb") as f:
                return f.read(20_000_000)
        finally:
            try:
                os.remove(ziel)
            except OSError:
                pass

    def gemini(self, s, text):
        """Starts reading out with Gemini Flash. Returns (spoken text, open answer); JarvisFehler if it may not or
        cannot: then nothing was sent, or Google refused (nothing to pay)."""
        roh = text.strip()[:MAX_TEXT]
        grund = darf_an_google(s, roh)
        if grund:
            raise JarvisFehler(403, grund)
        if not s.get("gemini_key"):
            raise JarvisFehler(409, "Gemini Flash: Kein Gemini-Schlüssel eingetragen.")
        gesprochen = sprechtext.ohne_zeichen(aussprechen(roh, aussprache_paare(s.get("aussprache"))))
        gesprochen = " ".join(gesprochen.replace("<", " ").split())      # Gemini takes <…> for a stage direction
        if not gesprochen:
            raise JarvisFehler(400, "Nichts zum Vorlesen.")
        kosten = self.app.dienste.get("kosten")
        sperre = kosten.sperre_grund("gemini", gemini_tts.MODELL) if kosten else ""
        if sperre:
            raise JarvisFehler(409, sperre)
        return gesprochen, gemini_tts.oeffnen(s, gesprochen, self.gemini_grenze)

    def gemini_buchen(self, gesprochen, verbrauch, kette=None):
        """kette: id of a chain conversation (jarvis/module/kette.py), which gets the piece in its own book too."""
        kosten = self.app.dienste.get("kosten")
        z = gemini_tts.abrechnung(gesprochen, verbrauch)
        if kosten and z:
            try:
                kosten.buchen("gemini", gemini_tts.MODELL, z, True)
            except OSError as e:
                protokoll.fehler("Kosten konnten nicht gespeichert werden: %s" % e)
        buch = self.app.dienste.get("kette") if kette and z else None
        if buch:
            try:
                buch.stimme(kette, gemini_tts.MODELL, len(gesprochen), z,
                            (verbrauch.get("bytes") or 0) / (2.0 * gemini_tts.RATE))
            except OSError as e:
                protokoll.fehler("Kettenbuch: %s" % e)

    def erzeugen(self, s, text, immer_cache=False):
        if s.get("strikt_lokal"):
            raise JarvisFehler(409, "Strikt lokal ist an: ElevenLabs ist gesperrt.")
        key, vid = s.get("eleven_key"), s.get("eleven_voice")
        if not key or not vid:
            raise JarvisFehler(409, "ElevenLabs: Schlüssel oder Stimmen-ID fehlt.")
        text = text.strip()[:MAX_TEXT]
        cache = self._cache_pfad(s, text) if (s.get("stimme_cache") or immer_cache) else None
        if cache and os.path.isfile(cache):
            with open(cache, "rb") as f:
                return f.read()
        body = {"text": text, "model_id": s.get("eleven_modell") or "eleven_multilingual_v2",
                "voice_settings": {"stability": 0.45, "similarity_boost": 0.8}}
        url = "%s/v1/text-to-speech/%s?output_format=mp3_44100_128" % (ELEVEN_URL, urllib.parse.quote(vid, safe=""))
        try:
            with netz.oeffnen(url, anbieter.erlaubt(s), body, {"xi-api-key": key, "accept": "audio/mpeg"}, zeit=60) as r:
                audio = netz.lesen(r, 10_000_000)
        except urllib.error.HTTPError as e:
            raise JarvisFehler(502, "ElevenLabs: " + anbieter.fehler_text(e))
        except netz.NetzFehler as e:
            raise JarvisFehler(502, "ElevenLabs: " + str(e))
        except (urllib.error.URLError, OSError):
            raise JarvisFehler(502, "ElevenLabs nicht erreichbar.")
        if cache:
            try:
                os.makedirs(self.ordner, exist_ok=True)
                with open(cache, "wb") as f:
                    f.write(audio)
                self._aufraeumen()
            except OSError:
                pass
        return audio


def einrichten(app):
    st = Stimme(app)
    app.dienste["stimme"] = st
    atexit.register(st.phonon.stoppen)

    def sprechen(a):
        s = app.einstellungen.alle()
        art = s.get("stimme")
        zuruf = a.daten.get("phonon_stimme")
        if zuruf is not None:
            # called by name ("Jette, wie wird das Wetter?"): this Phonon voice for the conversation, whatever is set
            if zuruf not in phonon.STIMMEN:
                raise JarvisFehler(400, "Unbekannte Stimme.")
            s["phonon_stimme"], art = zuruf, "phonon"
        if art == "gemini":
            art = "phonon"          # this route never goes to Google: the local voice stands in and reads announcements
        # The offline fallback voice speaks locally, whatever the usual voice is (unless voice output is off)
        if a.daten.get("ersatz") is True and s.get("ersatz_an") and art not in ("aus", "piper") and not nur_browser(s):
            art = "phonon"
        if art not in ("elevenlabs", "phonon", "piper"):
            raise JarvisFehler(409, "Weder ElevenLabs noch eine lokale Stimme ist gewählt.")
        gid, idx, teil = a.daten.get("gespraech"), a.daten.get("nachricht"), a.daten.get("teil")
        fuell = a.daten.get("fuellsatz")
        if fuell is not None:
            # Füllsatz mit der eigenen Stimme: Der Browser nennt nur Art und Nummer, den Text nimmt der Server aus
            # deiner Füllsatz-Liste. So gelangt über diesen Weg nie Gesprächsinhalt zu ElevenLabs. Füllsätze werden
            # immer zwischengespeichert: Jeder Satz kostet nur einmal und kommt danach sofort.
            nr = a.daten.get("nr")
            liste = fuellsaetze_lesen(s.get("fuellsaetze")).get(fuell) if isinstance(fuell, str) else None
            if not s.get("fuellsaetze_an") or not liste or isinstance(nr, bool) or not isinstance(nr, int) or not 0 <= nr < len(liste):
                raise JarvisFehler(404, "Füllsatz nicht gefunden.")
            if art != "elevenlabs":
                a.binaer(st.lokal(s, liste[nr], art), "audio/wav")
            else:
                a.binaer(st.erzeugen(s, liste[nr], immer_cache=True), "audio/mpeg")
            return None
        if teil is not None and (isinstance(teil, bool) or not isinstance(teil, int) or not 0 <= teil < 200):
            raise JarvisFehler(400, "Ungültiger Teil.")
        if gid is not None:
            gs = app.dienste.get("gespraeche")
            g = gs.laden(gid) if gs and isinstance(gid, str) else None
            if g is None or isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx < len(g["nachrichten"]):
                raise JarvisFehler(404, "Nachricht nicht gefunden.")
            m = g["nachrichten"][idx]
            frage = g["nachrichten"][idx - 1] if idx > 0 else {}
            lokal = m.get("ort") != "cloud" or frage.get("privat")
            if art == "elevenlabs" and lokal and not s.get("stimme_lokal_cloud"):
                raise JarvisFehler(403, "Lokale Antwort: bleibt auf dem PC, die Browser-Stimme liest vor.")
            text = m.get("text") or ""
        elif art != "elevenlabs":
            text = a.daten.get("text")              # lokal: freier Text verlässt den PC nicht
            if not isinstance(text, str):
                raise JarvisFehler(400, "Text fehlt.")
        else:
            # Freier Text: Der Server weiß nicht, woher er stammt. Deshalb nur, wenn lokale Texte an ElevenLabs dürfen.
            if not s.get("stimme_lokal_cloud"):
                raise JarvisFehler(403, "Freier Text geht nur an ElevenLabs, wenn lokale Antworten erlaubt sind.")
            text = a.daten.get("text")
            if not isinstance(text, str):
                raise JarvisFehler(400, "Text fehlt.")
        if not text.strip():
            raise JarvisFehler(400, "Text fehlt.")
        extra = []
        if teil is not None:
            # Satzweise: Teil n der Antwort; der Browser lädt den nächsten, während dieser spielt.
            teile = saetze(text)
            if teil >= len(teile):
                raise JarvisFehler(404, "Kein weiterer Teil.")
            text = teile[teil]
            extra = [("X-Jarvis-Teile", str(len(teile)))]
        if art != "elevenlabs":
            a.binaer(st.lokal(s, text, art), "audio/wav", extra)
        else:
            a.binaer(st.erzeugen(s, text), "audio/mpeg", extra)
        return None

    def gemini(a):
        """One piece of text, read by Gemini Flash: lines {"t": "ton", "d": base64 PCM} while it is made, then
        {"t": "ende"}; {"t": "fehler"} if it breaks off. Refused before the first sound: an HTTP error."""
        s = app.einstellungen.alle()
        if s.get("stimme") != "gemini" and a.daten.get("zuruf") is not True:
            raise JarvisFehler(409, "Gemini Flash ist weder gewählt noch gerufen.")
        text = a.daten.get("text")
        if not isinstance(text, str) or not text.strip():
            raise JarvisFehler(400, "Text fehlt.")
        gesprochen, antwort = st.gemini(s, text)
        verbrauch = {}
        try:
            with antwort:
                stuecke = gemini_tts.ton(antwort, verbrauch)
                erstes = next(stuecke)              # an error up to here still gets a proper status
                senden = a.strom()
                try:
                    senden({"t": "ton", "d": base64.b64encode(erstes).decode("ascii")})
                    for pcm in stuecke:
                        senden({"t": "ton", "d": base64.b64encode(pcm).decode("ascii")})
                    senden({"t": "ende"})
                except JarvisFehler as e:
                    protokoll.fehler(e.text)
                    senden({"t": "fehler", "text": e.text})
        except Abgebrochen:
            pass                                    # interrupted: what Google has sent so far is still booked
        finally:
            st.gemini_buchen(gesprochen, verbrauch, a.daten.get("kette"))
        return None

    app.route("POST", "/api/stimme", sprechen)
    app.route("POST", "/api/stimme/gemini", gemini)
    app.route("GET", "/api/fuellsaetze", lambda a: {"ok": True, "an": app.einstellungen.wert("fuellsaetze_an"),
                                                    "saetze": fuellsaetze_lesen(app.einstellungen.wert("fuellsaetze"))})
