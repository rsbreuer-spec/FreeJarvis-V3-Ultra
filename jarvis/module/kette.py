# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The chain ("Kette"): a spoken conversation built from separate parts instead of Gemini Live. Ear: Whisper on this PC
(module hoeren), brain: a cloud text model (setting kette_modell, Gemini), mouth: Gemini Flash TTS (module stimme).
The browser drives it (web/app/kette.js with app/stimme.js and kern/chat.js); this module holds its settings, which
model thinks, and the book of chain conversations, daten/ketten_gespraeche.json: per conversation the duration, text
tokens in and out, characters and audio tokens of the voice, US dollars at list price and the waiting time per stage
of every round. The cost overview shows the last seven days next to the Live calls (/api/kosten, field "kette").

The browser makes a conversation id (32 hex) when the wake word or the orb opens a conversation and sends it with
every question (/api/chat) and every piece read out (/api/stimme/gemini). Both book here. POST /api/kette reports the
duration and the stage times; GET /api/kette shows the week and the median of the stages.
"""
import datetime
import os
import re
import statistics
import threading

from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "kette"
TITEL = "Kette (Gespräch)"
G = "stimme"
OPTIONEN = [
    Option("kette_modell", "text", "gemini-4-hydrogen", G, "Kette: Text-Modell (Gemini)",
           "Im Gesprächsmodus „Kette (günstig)“ denkt dieses Gemini-Modell, nicht das Modell oben im Kopf (z. B. "
           "Bonsai bleibt für den Mail-Bot frei). Geschriebene Nachrichten beantwortet weiter das Modell im Kopf. "
           "Leer = das Modell im Kopf. Braucht den Gemini-Schlüssel; private Nachrichten gehen wie immer an die "
           "lokale KI.", max_laenge=80),
    Option("kette_nachhoeren", "int", 20, G, "Kette: nach der Antwort weiter zuhören (Sekunden)",
           "So lange bleibt das Mikrofon nach Jarvis' Antwort offen, ohne „Hey Jarvis“, damit du in Ruhe weiterreden "
           "kannst. Wie „Nach Jarvis' Antwort weiter zuhören“ bei Gemini Live. 0 = nur eine Frage.",
           minimum=0, maximum=120),
    Option("kette_unterbrechen", "bool", True, G, "Kette: Unterbrechen durch Reinreden",
           "Redest du, während Jarvis spricht, hört er auf und hört dir zu. Damit seine eigene Stimme ihn nicht "
           "unterbricht, nutzt Jarvis die Echo-Unterdrückung des Browsers und misst, wie laut sein Echo im Mikrofon "
           "ist; erst deutlich lauteres, anhaltendes Sprechen zählt. Mit Lautsprechern ohne Kopfhörer kann das "
           "trotzdem danebengehen: Unterbricht er sich selbst, hier ausschalten oder die Empfindlichkeit senken. "
           "„Hey Jarvis“ unterbricht immer."),
    Option("kette_empfindlichkeit", "int", 5, G, "Kette: Empfindlichkeit beim Reinreden",
           "1 = nur lautes, langes Reinreden zählt, 9 = schon leises. Unterbricht er sich selbst: niedriger. "
           "Reagiert er nicht: höher.", minimum=1, maximum=9, regler=(1, "")),
]

BUCH_MAX = 1000                         # conversations kept
RUNDEN_MAX = 40                         # rounds with stage times kept per conversation
ID_RE = re.compile(r"^[0-9a-f]{32}$")
# The stages of one round, in order: ms after the end of speech. text: Whisper's text is there, token: the first
# word of the answer, audio: the first sound plays, antwort: the answer text is complete, fertig: read out to the end
STUFEN = ("text", "token", "audio", "antwort", "fertig")
MAX_MS = 600_000


def gueltig(kennung):
    return isinstance(kennung, str) and bool(ID_RE.match(kennung))


def gehirn(s):
    """(provider, model) that thinks in a chain conversation, or None for the model in the header. Only Gemini, and
    only where Gemini may be asked at all."""
    m = str(s.get("kette_modell") or "").strip()
    if not m or not s.get("gemini_key") or s.get("strikt_lokal"):
        return None
    return "gemini", m


def listenpreis(modell, ein, aus, tag=None):
    """US dollars at Google's list price (paid tier), whatever tariff is set: the book says what it costs."""
    from jarvis.module.kosten import gemini_preis, jetzt
    p = gemini_preis(modell, tag or jetzt().date().isoformat())
    return round(((ein or 0) * p[0] + (aus or 0) * p[1]) / 1e6, 6) if p else 0.0


def _zahl(n):
    return isinstance(n, (int, float)) and not isinstance(n, bool) and 0 <= n < MAX_MS


def median(werte):
    return round(statistics.median(werte)) if werte else None


class KettenBuch(object):
    def __init__(self, app):
        self.app, self.sperre = app, threading.Lock()
        self.pfad = os.path.join(app.daten, "ketten_gespraeche.json")
        d = dateien.json_lesen(self.pfad, {})
        liste = d.get("gespraeche") if isinstance(d, dict) else None
        self.gespraeche = [x for x in liste if isinstance(x, dict) and x.get("id")] if isinstance(liste, list) else []

    def _eintrag(self, kennung):
        e = next((x for x in reversed(self.gespraeche) if x.get("id") == kennung), None)
        if e is None:
            e = {"id": kennung, "start": datetime.datetime.now().isoformat(timespec="seconds"), "dauer": 0,
                 "usd": 0.0, "text_ein": 0, "text_aus": 0, "text_anfragen": 0, "tts_zeichen": 0, "tts_ein": 0,
                 "tts_aus": 0, "tts_sekunden": 0.0, "tts_anfragen": 0, "runden": [], "ende": False}
            self.gespraeche.append(e)
            del self.gespraeche[:-BUCH_MAX]
        return e

    def _speichern(self):
        dateien.json_schreiben(self.pfad, {"gespraeche": self.gespraeche})

    def text(self, kennung, modell, z):
        """One answer of the text model: tokens as the provider reported them (z of jarvis/ki/anbieter)."""
        if not gueltig(kennung):
            return
        ein, aus = int(z.get("ein") or 0), int(z.get("aus") or 0)
        with self.sperre:
            e = self._eintrag(kennung)
            e["text_ein"] += ein
            e["text_aus"] += aus
            e["text_anfragen"] += 1
            e["text_modell"] = str(modell or "")[:80]
            e["usd"] = round(e["usd"] + listenpreis(modell, ein, aus), 6)
            self._speichern()

    def stimme(self, kennung, modell, zeichen, z, sekunden):
        """One piece read out by Gemini Flash: characters sent, tokens (z, Google's or estimated), seconds of audio."""
        if not gueltig(kennung):
            return
        ein, aus = int(z.get("ein") or 0), int(z.get("aus") or 0)
        with self.sperre:
            e = self._eintrag(kennung)
            e["tts_zeichen"] += int(zeichen or 0)
            e["tts_ein"] += ein
            e["tts_aus"] += aus
            e["tts_sekunden"] = round(e["tts_sekunden"] + (sekunden or 0.0), 2)
            e["tts_anfragen"] += 1
            e["usd"] = round(e["usd"] + listenpreis(modell, ein, aus), 6)
            self._speichern()

    def melden(self, kennung, dauer, ende, runde):
        """From the browser: seconds since the conversation started, whether it is over, the stage times of a round."""
        with self.sperre:
            e = self._eintrag(kennung)
            if _zahl(dauer) and dauer < 86400:
                e["dauer"] = max(e["dauer"], int(dauer))
            e["ende"] = e["ende"] or ende is True
            if isinstance(runde, dict):
                r = {k: int(runde[k]) for k in STUFEN if _zahl(runde.get(k))}
                for k in ("zeichen", "teile"):
                    if _zahl(runde.get(k)):
                        r[k] = int(runde[k])
                if runde.get("unterbrochen") is True:
                    r["unterbrochen"] = True
                if r:
                    e["runden"].append(r)
                    del e["runden"][:-RUNDEN_MAX]
            self._speichern()

    def woche(self, eur, heute=None, tage=7):
        """The last `tage` days: conversations, minutes, euros (list price), euros and cents per minute, the parts of
        the bill, and the median waiting time per stage over all rounds of these days."""
        heute = heute or datetime.date.today()
        ab = (heute - datetime.timedelta(days=tage - 1)).isoformat()
        with self.sperre:
            liste = [dict(x, runden=list(x.get("runden") or [])) for x in self.gespraeche
                     if str(x.get("start"))[:10] >= ab and str(x.get("start"))[:10] <= heute.isoformat()]
        minuten = sum((x.get("dauer") or 0) for x in liste) / 60.0
        usd = sum(x.get("usd") or 0.0 for x in liste)
        teile = {k: sum(x.get(k) or 0 for x in liste)
                 for k in ("text_ein", "text_aus", "text_anfragen", "tts_zeichen", "tts_ein", "tts_aus", "tts_anfragen")}
        teile["tts_sekunden"] = round(sum(x.get("tts_sekunden") or 0.0 for x in liste), 1)
        runden = [r for x in liste for r in x["runden"]]
        stufen = {k: median([r[k] for r in runden if k in r]) for k in STUFEN}
        e = eur(usd)
        return {"anzahl": len(liste), "minuten": round(minuten, 1), "eur": round(e, 4),
                "eur_pro_minute": round(e / minuten, 4) if minuten else None,
                "ct_pro_minute": round(e / minuten * 100, 2) if minuten else None,
                "eur_monat": round(e / tage * 30, 2), "teile": teile, "runden": len(runden), "stufen_ms": stufen,
                "unterbrochen": sum(1 for r in runden if r.get("unterbrochen"))}


def einrichten(app):
    buch = KettenBuch(app)
    app.dienste["kette"] = buch

    def wochenkosten():
        k = app.dienste.get("kosten")
        return buch.woche(k.eur if k else (lambda usd: usd))
    app.dienste["kette_kosten"] = wochenkosten

    def melden(a):
        kennung = a.daten.get("kette")
        if not gueltig(kennung):
            raise JarvisFehler(400, "Ungültige Gesprächs-Kennung.")
        buch.melden(kennung, a.daten.get("dauer"), a.daten.get("ende"), a.daten.get("runde"))
        return {"ok": True}

    app.route("POST", "/api/kette", melden)
    app.route("GET", "/api/kette", lambda a: dict(wochenkosten(), ok=True))
