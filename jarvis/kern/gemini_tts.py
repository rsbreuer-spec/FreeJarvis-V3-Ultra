# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Gemini Flash text-to-speech: one request per piece of text, the audio comes back while it is made (Interactions API,
raw PCM, mono, 16 bit, 24 kHz). The text goes to Google; who may send what is decided in jarvis/module/stimme.py.

Google limits the requests per minute (paid tier 1 refused the sister model above 10 a minute). Jarvis counts its own
requests, so that a piece that would be refused goes to the local voice at once, and it waits as long as Google asks
after a refusal.
"""
import base64
import binascii
import collections
import http.client
import json
import re
import threading
import time
import urllib.error

from jarvis.ki import anbieter
from jarvis.kern import netz
from jarvis.kern.http import JarvisFehler

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"       # overridden in tests
MODELL = "gemini-3.8-flash-tts"
RATE = 24000
TOKEN_JE_SEKUNDE = 25                   # audio output tokens per second, if Google reports no usage
ZEIT = 20                               # seconds without a byte until the request is given up
MAX_TON = 20_000_000                    # bytes of audio per request (about seven minutes)
STIL = "lässig und trocken, wie ein guter Kumpel, zügiges natürliches Tempo"
STIMMEN = ["Charon", "Zephyr", "Puck", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe", "Autonoe", "Enceladus",
           "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
           "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia",
           "Sadaltager", "Sulafat"]
WARTEN_RE = re.compile(r"retry in (?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*([\d.]+)?s?", re.I)


def wartezeit(text):
    """Seconds Google asks to wait ("Please retry in 57s", "retry in 2h3m4.5s"), 60 if it names none."""
    m = WARTEN_RE.search(text or "")
    if not m or not any(m.groups()):
        return 60.0
    stunden, minuten, sekunden = (float(x or 0) for x in m.groups())
    return stunden * 3600 + minuten * 60 + sekunden


class Grenze(object):
    """Requests of the last minute, and the pause after a refusal."""

    def __init__(self, uhr=time.monotonic):
        self.uhr, self.sperre = uhr, threading.Lock()
        self.anfragen = collections.deque()
        self.bis = 0.0

    def nehmen(self, je_minute):
        with self.sperre:
            jetzt = self.uhr()
            if jetzt < self.bis:
                raise JarvisFehler(429, "Anfragegrenze bei Google, wieder in %d s." % (self.bis - jetzt + 1))
            while self.anfragen and jetzt - self.anfragen[0] >= 60:
                self.anfragen.popleft()
            if len(self.anfragen) >= max(1, int(je_minute)):
                raise JarvisFehler(429, "Eigene Anfragegrenze erreicht (%d je Minute)." % len(self.anfragen))
            self.anfragen.append(jetzt)

    def sperren(self, sekunden):
        with self.sperre:
            self.bis = max(self.bis, self.uhr() + sekunden)


def oeffnen(s, text, grenze):
    """Starts the speech request. Returns the open answer; a refusal raises JarvisFehler."""
    grenze.nehmen(s.get("gemini_tts_limit") or 10)
    teil = {"type": "text", "text": text}
    stil = (s.get("gemini_tts_stil") or "").strip()
    if stil:
        teil["annotations"] = [{"type": "speech_metadata", "style": stil}]
    body = {"model": MODELL, "input": [{"type": "user_input", "content": [teil]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": s.get("gemini_tts_stimme") or STIMMEN[0]}]},
            "stream": True, "store": False}
    try:
        return netz.oeffnen(URL, anbieter.erlaubt(s), body, {"x-goog-api-key": s["gemini_key"]}, zeit=ZEIT)
    except urllib.error.HTTPError as e:
        meldung = anbieter.fehler_text(e)
        if e.code == 429:
            grenze.sperren(wartezeit(meldung))
        raise JarvisFehler(429 if e.code == 429 else 502, "Gemini TTS (%d): %s" % (e.code, meldung))
    except netz.NetzFehler as e:
        raise JarvisFehler(502, "Gemini TTS: " + str(e))
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        raise JarvisFehler(502, "Gemini TTS nicht erreichbar.")


def ton(antwort, verbrauch):
    """The audio of an open answer, piece by piece (PCM bytes). Fills verbrauch with "bytes" and, once Google reports
    it, "ein" and "aus" (tokens). Raises JarvisFehler if the stream breaks or brings no audio at all."""
    verbrauch.setdefault("bytes", 0)
    try:
        for roh in antwort:
            zeile = roh.decode("utf-8", "replace").strip()
            if not zeile.startswith("data:") or zeile[5:].strip() == "[DONE]":
                continue
            ev = json.loads(zeile[5:])
            if ev.get("error"):
                f = ev["error"]
                raise JarvisFehler(502, "Gemini TTS: " + str(f.get("message") if isinstance(f, dict) else f)[:300])
            u = ev.get("usage") or (ev.get("interaction") or {}).get("usage") or (ev.get("metadata") or {}).get("usage")
            if u:
                verbrauch["ein"] = int(u.get("total_input_tokens") or 0)
                verbrauch["aus"] = int(u.get("total_output_tokens") or 0) + int(u.get("total_thought_tokens") or 0)
            d = ev.get("delta") or {}
            if d.get("type") == "audio" and d.get("data"):
                pcm = base64.b64decode(d["data"])
                verbrauch["bytes"] += len(pcm)
                if verbrauch["bytes"] > MAX_TON:
                    raise JarvisFehler(502, "Gemini TTS: zu viel Ton, abgebrochen.")
                yield pcm
    except (OSError, ValueError, TypeError, AttributeError, binascii.Error, http.client.HTTPException):
        raise JarvisFehler(502, "Gemini TTS: Die Verbindung ist abgebrochen.")
    if not verbrauch["bytes"]:
        raise JarvisFehler(502, "Gemini TTS hat keinen Ton geliefert.")


def abrechnung(text, verbrauch):
    """Token counts for the cost module: Google's, else estimated from the text and the audio received."""
    if verbrauch.get("aus"):
        return {"ein": verbrauch.get("ein") or 0, "aus": verbrauch["aus"]}
    if not verbrauch.get("bytes"):
        return {}
    return {"ein": int(len(text) / 3.5) + 1, "aus": int(verbrauch["bytes"] / (2.0 * RATE) * TOKEN_JE_SEKUNDE) + 1,
            "geschaetzt": True}
