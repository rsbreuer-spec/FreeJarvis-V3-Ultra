# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""What OpenRouter itself has booked for the key stored in Jarvis (GET /api/v1/key).

The key is only sent to OpenRouter. Of the answer only numbers are kept; the label (a masked form of the key) is
dropped, and error texts are fixed ones, so nothing of the key can reach the log or the browser.
OpenRouter counts in US dollars, per key, with day, week (from Monday) and month in UTC.
Gemini and Claude offer no such query for a normal API key.
"""
import datetime
import hashlib
import math
import threading
import time
import urllib.error

from ..kern import netz
from . import anbieter

ABSTAND = 300          # seconds between two fetches
ABSTAND_NEU = 30       # opening the overview fetches earlier, but not more often than this
ZEITRAEUME = {"gesamt": "usage", "heute": "usage_daily", "woche": "usage_weekly", "monat": "usage_monthly"}


class AbrufFehler(Exception):
    pass


def utc_tag():
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def _zahl(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def openrouter_abholen(s, key):
    try:
        j = netz.json_anfrage(anbieter.OPENROUTER_BASIS + "/key", erlaubt=anbieter.erlaubt(s), zeit=8,
                              grenze=200_000, kopf={"Authorization": "Bearer " + key})
    except urllib.error.HTTPError as e:
        e.close()
        raise AbrufFehler({401: "Schlüssel ungültig (401).", 429: "zu viele Abfragen (429)."}.get(
            e.code, "Fehler %s von OpenRouter." % e.code)) from None
    except Exception:                                   # may quote the request headers: never pass the text on
        raise AbrufFehler("OpenRouter ist nicht erreichbar.") from None
    d = j.get("data") if isinstance(j, dict) else None
    d = d if isinstance(d, dict) else {}
    werte = {name: _zahl(d.get(feld)) for name, feld in ZEITRAEUME.items()}
    if None in werte.values():
        raise AbrufFehler("unerwartete Antwort von OpenRouter.")
    reset = d.get("limit_reset")
    return dict(werte, limit=_zahl(d.get("limit")), rest=_zahl(d.get("limit_remaining")),
                limit_reset=reset if reset in ("daily", "weekly", "monthly") else None,
                zeit=datetime.datetime.now().strftime("%H:%M"), tag=utc_tag())


class OpenRouterVerbrauch(object):
    """Keeps the last answer, so OpenRouter is asked at most every ABSTAND seconds."""

    def __init__(self):
        self.sperre = threading.Lock()
        self._zuruecksetzen(None)

    def _zuruecksetzen(self, kennung):
        self._kennung, self._versuch, self._werte, self._fehler = kennung, None, None, ""

    def stand(self, s, neu=False):
        """None without a key. Otherwise {"werte": numbers or None, "fehler": text of the last attempt}."""
        key = s.get("openrouter_key") or ""
        if not key:
            return None
        if s.get("strikt_lokal"):
            return {"werte": None, "fehler": anbieter.STRIKT_SPERRE}
        kennung = hashlib.sha256(key.encode("utf-8")).hexdigest()
        with self.sperre:
            if kennung != self._kennung:
                self._zuruecksetzen(kennung)
            alt = bool(self._werte) and self._werte["tag"] != utc_tag()      # "today" would be yesterday's number
            if alt:
                self._werte = None
            abstand = ABSTAND_NEU if neu else ABSTAND
            if self._versuch is None or (alt and not self._fehler) or time.monotonic() - self._versuch >= abstand:
                try:
                    self._werte, self._fehler = openrouter_abholen(s, key), ""
                except AbrufFehler as e:
                    self._fehler = str(e)
                self._versuch = time.monotonic()
            return {"werte": self._werte, "fehler": self._fehler}
