# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul ki: Einstellungen der KI-Anbieter, Modellliste, Verbindungstest."""
import re

from jarvis.ki import anbieter, tempo
from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option

NAME = "ki"
TITEL = "KI & Modelle"
G = "ki"
OPTIONEN = [
    Option("anbieter", "wahl", "ollama", G, "Anbieter", "Ollama läuft lokal und kostenlos. ChatGPT, Gemini und Claude "
           "laufen in der Cloud, brauchen einen Schlüssel und kosten je nach Verbrauch.", wahl=list(anbieter.ANBIETER),
           namen=anbieter.NAMEN),
    Option("modell", "text", "", G, "Modell", "Leer = automatisch das erste verfügbare.", max_laenge=120),
    Option("ollama_url", "url", "http://localhost:11434", G, "Ollama-Adresse",
           "Auch ein anderer PC im Heimnetz geht, z. B. http://192.168.1.50:11434. Das zählt als lokal."),
    Option("ollama_halten", "wahl", "30m", G, "Modell geladen halten",
           "Wie lange Ollama das Modell nach einer Antwort im Speicher behält. Länger = schnellere nächste Antwort, "
           "belegt aber Grafik- bzw. Arbeitsspeicher.", wahl=["5m", "30m", "2h", "-1"], namen={"5m": "5 Minuten", "30m": "30 Minuten", "2h": "2 Stunden", "-1": "immer"}),
    Option("vorwaermen", "bool", True, G, "Modell vorwärmen",
           "Lädt das Ollama-Modell vorab: beim Start, beim Öffnen der Zentrale und nach einem Modellwechsel. "
           "Gemessen: erstes Wort nach 0,1 statt 5 Sekunden."),
    Option("claude_key", "text", "", G, "Claude-Schlüssel", "Von console.anthropic.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("openai_url", "url", "https://api.openai.com/v1", G, "ChatGPT: Adresse",
           "Für ChatGPT so lassen. Andere OpenAI-kompatible Dienste gehen auch, z. B. https://api.groq.com/openai/v1 "
           "oder LM Studio http://localhost:1234/v1"),
    Option("openai_key", "text", "", G, "ChatGPT: Schlüssel", "Von platform.openai.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("gemini_key", "text", "", G, "Gemini: Schlüssel", "Von aistudio.google.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("openrouter_key", "text", "", G, "OpenRouter: Schlüssel",
           "Von openrouter.ai/keys. Ein Schlüssel für hunderte Modelle, Abrechnung über dein OpenRouter-Guthaben. "
           "Bleibt auf diesem PC.", geheim=True, max_laenge=300),
    Option("modell_favoriten", "objekte", [], G, "Modell-Favoriten",
           "Deine Modelle mit Sprechnamen. Die Auswahl in der Zentrale zeigt nur diese, und du wechselst per Satz: "
           "„Schalte um auf Gemini Neon“. Mehrere Sprechnamen mit Komma trennen, der erste wird angezeigt. Das Modell "
           "ist die genaue Kennung beim Anbieter. Leer = alle Modelle.", max_eintraege=60, felder=[
               Option("namen", "text", "", titel="Sprechnamen (mit Komma)", max_laenge=200),
               Option("anbieter", "wahl", "ollama", titel="Anbieter", wahl=list(anbieter.ANBIETER), namen=anbieter.NAMEN),
               Option("modell", "text", "", titel="Modell", max_laenge=120),
           ]),
    Option("antwortlaenge", "wahl", "kurz", G, "Antwortlänge", wahl=["kurz", "normal", "ausfuehrlich"], namen={"kurz": "kurz", "normal": "normal", "ausfuehrlich": "ausführlich"}),
    Option("denken", "wahl", "auto", G, "Nachdenken (lokale KI)",
           "Gilt nur für lokale OpenAI-kompatible Server (z. B. llama.cpp). Ohne Nachdenken kommt die Antwort viel "
           "schneller, mit Nachdenken stimmt sie öfter. Automatisch: nachdenken bei Zahlen, Geld, Code, "
           "Entscheidungen und Plänen sowie bei Missionen.",
           wahl=["auto", "aus", "nur_missionen", "immer"],
           namen={"auto": "automatisch", "aus": "nie", "nur_missionen": "nur bei Missionen", "immer": "immer"}),
    Option("denken_budget", "int", anbieter.DENK_BUDGET, G, "Denk-Budget im Chat (Token)",
           "So lange darf die lokale KI höchstens nachdenken, bevor sie antworten muss (llama.cpp). Kommt keine "
           "Antwort, fragt Jarvis ohne Nachdenken neu. Gilt nicht für Missionen. 0 = ohne Grenze.",
           minimum=0, maximum=32000),
    Option("denken_cloud", "bool", False, G, "Rechnungen und Entscheidungen an Cloud-KI",
           "Nur bei „automatisch“ mit lokaler KI: Was sonst Nachdenken auslösen würde, beantwortet das Cloud-Modell "
           "unten. Die Nachricht geht dann ins Internet und kostet je nach Modell Geld. Private Nachrichten, Gespräche "
           "mit privaten Angaben, PC-Befehle und „Strikt lokal“ bleiben lokal, bei erreichtem Kostenlimit auch. Die "
           "Cloud-KI sieht den lokalen Verlauf nicht."),
    Option("denken_cloud_anbieter", "wahl", "openrouter", G, "Cloud-KI dafür: Anbieter",
           "Braucht den passenden Schlüssel oben.", wahl=["openrouter", "gemini", "claude"],
           namen={k: anbieter.NAMEN[k] for k in ("openrouter", "gemini", "claude")}),
    Option("denken_cloud_modell", "text", "", G, "Cloud-KI dafür: Modell",
           "Ein günstiges Modell, z. B. google/gemini-2.5-flash bei OpenRouter. Leer = bleibt lokal.", max_laenge=120),
    Option("sparmodus", "bool", True, G, "Sparmodus", "Kürzerer Verlauf, knappes Gedächtnis: weniger Token."),
    Option("verlauf_zusammenfassen", "bool", True, G, "Lange Gespräche zusammenfassen",
           "Ältere Nachrichten fasst die gewählte KI kurz zusammen, damit Jarvis den Faden behält. Läuft nach der "
           "Antwort im Hintergrund. Bei Cloud-KI kostet das ab und zu eine kleine zusätzliche Anfrage."),
    Option("prompt_cache", "bool", True, G, "Zwischenspeicher (Claude)",
           "Feste Anweisungen und bisheriger Verlauf kosten ab der zweiten Frage nur noch einen Bruchteil."),
    Option("persona", "text", "", G, "Persönlichkeit", "Eigene Anweisungen zum Charakter von Jarvis.", max_laenge=2000),
    Option("persona_profile", "objekte", [], "persona", "Persönlichkeits-Profile",
           "Mehrere Charaktere zum Umschalten, z. B. „Sachlich“, „Locker“, „Streamer“. Im Chat: „Persönlichkeit: Name“.",
           max_eintraege=20, felder=[
               Option("name", "text", "", titel="Name", max_laenge=40),
               Option("assistent", "text", "", titel="Name des Assistenten (leer = wie eingestellt)", max_laenge=40),
               Option("text", "text", "", titel="Charakter und Regeln", max_laenge=3000),
           ]),
    Option("persona_aktiv", "text", "", "persona", "Aktives Profil", "Leer = kein Profil, nur „Persönlichkeit“.", max_laenge=40),
    Option("lokal_modell", "text", "", "datenschutz", "Lokales Modell für Privates",
           "Ollama-Modell, das private Nachrichten bekommt. Leer = erstes verfügbares.", max_laenge=120),
    Option("privat_woerter", "text", "", "datenschutz", "Eigene private Stichwörter",
           "Mit Komma getrennt. Nachrichten mit diesen Wörtern bleiben lokal.", max_laenge=1000),
]


# ------------------------------------------------------------------ favourites with spoken names
KURZ = {"claude": "Claude", "gemini": "Gemini", "openrouter": "OpenRouter", "openai": "ChatGPT", "ollama": "Ollama"}
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_ZAHLWOERTER = {"null": "0", "eins": "1", "zwei": "2", "zwo": "2", "drei": "3", "vier": "4", "fuenf": "5", "sechs": "6",
                "sieben": "7", "acht": "8", "neun": "9", "zehn": "10", "elf": "11", "zwoelf": "12"}
_FUELLWOERTER = {"das", "die", "der", "den", "dem", "modell", "model", "ki", "bitte", "mal", "jetzt", "wieder", "von",
                 "punkt", "komma", "version"}
_WIE_CLAUDE = {"cloud", "claud", "klaud", "klod"}    # speech recognition often writes "Claude" like this


def sprechform(text):
    """Comparable words of a spoken or written model name: lower case, no umlauts, number words as digits."""
    out = []
    for w in re.findall(r"[a-z]+|\d+", str(text or "").lower().translate(_UMLAUTE)):
        w = "lokal" if w.startswith("lokal") else _ZAHLWOERTER.get(w, w)
        if w not in _FUELLWOERTER:
            out.append(w)
    return out


def sprechnamen(fav):
    return [n.strip() for n in str(fav.get("namen") or "").split(",") if n.strip()] or [fav.get("modell") or ""]


def _passt(ziel, formen):
    """All words of the target occur in the forms; its numbers are the start of one form's numbers ("Sonnet 5" fits
    5.5, "Sonnet 4" does not)."""
    worte = {w for f in formen for w in f if not w.isdigit()}
    zahlen = [w for w in ziel if w.isdigit()]
    gesucht = {w for w in ziel if not w.isdigit()}
    return bool(gesucht) and gesucht <= worte and (
        not zahlen or any([w for w in f if w.isdigit()][:len(zahlen)] == zahlen for f in formen))


def favoriten_finden(favoriten, text):
    """The favourites a spoken name means: none, one, or several (ambiguous, e.g. "Gemini"). An exact name wins over
    a part of a name, which wins over a match that needs the model id (e.g. the version "Sonnet 5.5")."""
    ziel = sprechform(text)
    if len(ziel) > 1:
        ziel = ["claude" if w in _WIE_CLAUDE else w for w in ziel]
    if not ziel:
        return []
    paare = [(f, [sprechform(n) for n in sprechnamen(f)]) for f in favoriten]
    for treffer in ([f for f, namen in paare if "".join(ziel) in ["".join(n) for n in namen]],
                    [f for f, namen in paare if any(_passt(ziel, [n]) for n in namen)],
                    [f for f, namen in paare if _passt(ziel, namen + [sprechform(f.get("modell"))])]):
        if treffer:
            return treffer
    return []


def favoriten_umziehen(app):
    """Once: the former setting "openrouter_favoriten" (one model per line) becomes favourites."""
    roh = dateien.json_lesen(app.einstellungen.pfad, {})
    if not isinstance(roh, dict) or "modell_favoriten" in roh or not isinstance(roh.get("openrouter_favoriten"), str):
        return
    modelle = [z.strip() for z in roh["openrouter_favoriten"].splitlines() if 0 < len(z.strip()) <= 120]
    if modelle:
        app.einstellungen.aendern({"modell_favoriten": [
            {"namen": m.split("/", 1)[-1].replace("-", " ").replace(",", " ")[:200], "anbieter": "openrouter",
             "modell": m} for m in dict.fromkeys(modelle)][:60]})


class Modellwahl(object):
    """Switches between the favourites. Used by the voice command (module befehle), the tool ki_modell_wechseln and
    the model list of the Zentrale."""

    def __init__(self, app):
        self.app = app

    @staticmethod
    def favoriten(s):
        return [f for f in s.get("modell_favoriten") or [] if f.get("modell")]

    @staticmethod
    def _ist_lokalki(s, fav):
        """Is this the local model of the plugin "lokalki"?"""
        return fav["anbieter"] == "openai" and bool(s.get("lokalki_name")) and fav["modell"] == s["lokalki_name"]

    def werte(self, s, fav):
        """The settings that select this favourite."""
        w = {"anbieter": fav["anbieter"], "modell": fav["modell"]}
        if self._ist_lokalki(s, fav):
            w["openai_url"] = "http://127.0.0.1:%d/v1" % int(s.get("lokalki_port") or 8080)
        return w

    def sperre(self, s, fav):
        """Why this favourite cannot be used right now, or ""."""
        a = fav["anbieter"]
        ziel = dict(s, **self.werte(s, fav))
        if s.get("strikt_lokal") and anbieter.ist_cloud(ziel, a):
            return "„Strikt lokal“ ist an"
        braucht_key = a in ("claude", "gemini", "openrouter") or (a == "openai" and anbieter.ist_cloud(ziel, a))
        if braucht_key and not s.get("%s_key" % a):
            return "kein %s-Schlüssel eingetragen" % KURZ[a]
        return ""

    def uebersicht(self, s):
        out = []
        for f in self.favoriten(s):
            grund = self.sperre(s, f)
            out.append({"name": sprechnamen(f)[0], "anbieter": f["anbieter"], "modell": f["modell"],
                        "verfuegbar": not grund, "grund": grund, "werte": self.werte(s, f)})
        return out

    def _namen_liste(self, s):
        return ", ".join(sprechnamen(f)[0] for f in self.favoriten(s)) or "noch keine"

    def _aendern(self, werte):
        fehler, geaendert = self.app.einstellungen.aendern(werte)
        for fn in self.app.bei_aenderung:
            try:
                fn(geaendert)
            except Exception:
                pass
        return "; ".join("%s: %s" % x for x in fehler.items())

    def _lokalki(self, aktion):
        """Calls the KI-Schalter service. Returns (state, error text)."""
        r = self.app.dienste["lokalki"][aktion]()
        if isinstance(r, tuple):
            r = r[1]
        return r, r.get("fehler") or ""

    def _waehlen(self, s, fav, laden=False):
        """Selects one favourite. laden: the local model of "lokalki" is also started. Returns (ok, reply)."""
        name = sprechnamen(fav)[0]
        grund = self.sperre(s, fav)
        if grund:
            return False, "%s geht gerade nicht: %s." % (name, grund)
        zusatz = ""
        if laden and "lokalki" in self.app.dienste and s.get("lokalki_programm") and self._ist_lokalki(s, fav):
            stand, fehler = self._lokalki("laden")
            zusatz = "" if stand.get("bereit") else " Das Modell lädt noch."
        else:
            fehler = self._aendern(self.werte(s, fav))
        if fehler:
            return False, "Das Umschalten hat nicht geklappt: %s" % fehler
        return True, "Okay, jetzt %s.%s" % (name, zusatz)

    def nach_name(self, text):
        """Tool path: only switches settings to a favourite. Returns (ok, reply)."""
        s = self.app.einstellungen.alle()
        treffer = favoriten_finden(self.favoriten(s), text)
        if len(treffer) == 1:
            return self._waehlen(s, treffer[0])
        if treffer:
            return False, "Nicht eindeutig. Möglich: %s." % ", ".join(sprechnamen(f)[0] for f in treffer)
        return False, "Dieses Modell ist kein Favorit. Favoriten: %s." % self._namen_liste(s)

    def sprachbefehl(self, ziel, stark):
        """A "switch to X" sentence. stark: the wording clearly asks for a switch, so an unknown name is answered.
        Returns the reply, or None if the sentence is meant for the AI."""
        s = self.app.einstellungen.alle()
        if sprechform(ziel) in (["lokal"], ["cloud"]):
            return self._lokal_oder_cloud(s, sprechform(ziel)[0])
        favoriten = self.favoriten(s)
        treffer = favoriten_finden(favoriten, ziel)
        if len(treffer) == 1:
            return self._waehlen(s, treffer[0], laden=True)[1]
        if treffer:
            namen = [sprechnamen(f)[0] for f in treffer]
            return "Meinst du %s oder %s?" % (", ".join(namen[:-1]), namen[-1])
        if favoriten and stark and len(ziel.split()) <= 5:
            return "Das Modell kenne ich nicht. Deine Favoriten: %s." % self._namen_liste(s)
        return None

    def _lokal_oder_cloud(self, s, art):
        if art == "cloud" and s.get("strikt_lokal"):
            return "„Strikt lokal“ ist an, die Cloud bleibt aus."
        if "lokalki" in self.app.dienste:
            stand, fehler = self._lokalki("laden" if art == "lokal" else "freigeben")
            if fehler:
                return "Das Umschalten hat nicht geklappt: %s" % fehler
            if art == "lokal":
                return "Okay, jetzt lokal.%s" % ("" if stand.get("bereit") else " Das Modell lädt noch.")
            neu = self.app.einstellungen.alle()
            name = next((sprechnamen(f)[0] for f in self.favoriten(neu)
                         if (f["anbieter"], f["modell"]) == (neu["anbieter"], neu["modell"])),
                        neu["modell"] or KURZ[neu["anbieter"]])
            return "Okay, jetzt Cloud: %s." % name
        # without the plugin: the favourite called like that, otherwise the first usable one of that kind
        favoriten = self.favoriten(s)
        if not favoriten:
            return None
        art_von = lambda f: "cloud" if anbieter.ist_cloud(dict(s, **self.werte(s, f)), f["anbieter"]) else "lokal"
        passend = [f for f in favoriten if [art] in [sprechform(n) for n in sprechnamen(f)]] or \
            [f for f in favoriten if art_von(f) == art and not self.sperre(s, f)]
        if not passend:
            return "In deinen Favoriten ist kein nutzbares %s." % ("lokales Modell" if art == "lokal" else "Cloud-Modell")
        return self._waehlen(s, passend[0])[1]


def einrichten(app):
    favoriten_umziehen(app)
    wahl = Modellwahl(app)
    app.dienste["modellwahl"] = wahl

    def modelle(a):
        s = app.einstellungen.alle()
        if a.query.get("neu") == "1":
            anbieter.cache_leeren()
        liste = anbieter.alle_modelle(s)
        orte = {k: ("cloud" if anbieter.ist_cloud(s, k) else "lokal") for k in anbieter.ANBIETER}
        return {"ok": True, "anbieter": s["anbieter"], "modell": s["modell"], "liste": liste, "orte": orte,
                "favoriten": wahl.uebersicht(s)}

    def testen(a):
        s = app.einstellungen.alle()
        k = a.daten.get("anbieter")
        if k not in anbieter.ANBIETER:
            return 400, {"ok": False, "fehler": "Unbekannter Anbieter."}
        anbieter.cache_leeren()
        r = anbieter.LISTEN[k](s)
        return {"ok": r["ok"], "text": ("Verbunden, %d Modelle gefunden." % len(r["modelle"])) if r["ok"] else r["fehler"]}

    waermer = tempo.Waermer(app)
    app.dienste["waermer"] = waermer
    app.hintergrund.append(lambda: waermer.anstossen("start"))
    app.bei_aenderung.append(lambda geaendert: waermer.anstossen("wechsel")
                             if set(geaendert) & {"anbieter", "modell", "ollama_url", "vorwaermen"} else None)
    mess_sperre = __import__("threading").Lock()

    def vorwaermen(a):
        return {"ok": True, "gestartet": waermer.anstossen("zentrale"), "stand": waermer.stand}

    def vorwaermen_stand(a):
        return {"ok": True, "stand": waermer.stand}

    def ollama_modelle(s):
        r = anbieter.LISTEN["ollama"](s)
        return r.get("modelle", []) if r.get("ok") else []

    def hardware(a):
        s = app.einstellungen.alle()
        return dict(tempo.bericht(s, app.daten, ollama_modelle(s)), ok=True)

    def messen(a):
        s = app.einstellungen.alle()
        m = a.daten.get("modell")
        if not isinstance(m, str) or not re.match(r"^[A-Za-z0-9._:/-]{1,120}$", m) or m not in ollama_modelle(s):
            return 400, {"ok": False, "fehler": "Nur installierte Ollama-Modelle lassen sich messen."}
        if not mess_sperre.acquire(blocking=False):
            return 409, {"ok": False, "fehler": "Es läuft schon eine Messung."}
        try:
            return dict(tempo.messen(s, m), ok=True)
        except Exception as e:                     # Ollama weg, Modell defekt …: verständlich melden
            return 502, {"ok": False, "fehler": "Messung fehlgeschlagen: %s" % (str(e)[:200] or type(e).__name__)}
        finally:
            mess_sperre.release()

    app.route("GET", "/api/ki/modelle", modelle)
    app.route("POST", "/api/ki/testen", testen)
    app.route("POST", "/api/ki/vorwaermen", vorwaermen)
    app.route("GET", "/api/ki/vorwaermen", vorwaermen_stand)
    app.route("GET", "/api/ki/hardware", hardware)
    app.route("POST", "/api/ki/tempo", messen)
