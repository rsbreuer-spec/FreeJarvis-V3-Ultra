# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul wetter: aktuelles Wetter und Vorhersage (bis 7 Tage) für jeden Ort über Open-Meteo (ohne Schlüssel).

/api/wetter liefert dazu den WMO-Wettercode, Tag oder Nacht, die nächsten Stunden und die nächsten drei Tage (für das
Wetter-Widget der Zentrale).

Gesendet wird nur der Ortsname (zur Ortssuche) bzw. die Koordinaten. Bei „Strikt lokal“ wird nichts abgerufen.
"""
import datetime
import re
import threading
import time
import urllib.parse

from jarvis.kern import netz
from jarvis.kern.einstellungen import Option

NAME = "wetter"
TITEL = "Wetter"
OPTIONEN = [
    Option("ort", "text", "Berlin", "allgemein", "Ort für Wetter", "Stadt oder Ort, z. B. Hamburg oder 80331 München.",
           max_laenge=80),
]
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"       # in Tests überschrieben
WETTER_URL = "https://api.open-meteo.com/v1/forecast"
ERLAUBT = (netz.INTERNET,)                                      # nur Internet: kein Umweg auf Geräte im Heimnetz
WMO = {0: ("klar", "sonne"), 1: ("überwiegend klar", "sonne"), 2: ("teils bewölkt", "wolkig"), 3: ("bedeckt", "bedeckt"),
       45: ("Nebel", "nebel"), 48: ("Nebel", "nebel"), 51: ("leichter Nieselregen", "regen"), 53: ("Nieselregen", "regen"),
       55: ("Nieselregen", "regen"), 56: ("gefrierender Nieselregen", "regen"), 57: ("gefrierender Nieselregen", "regen"),
       61: ("leichter Regen", "regen"), 63: ("Regen", "regen"), 65: ("starker Regen", "regen"),
       66: ("gefrierender Regen", "regen"), 67: ("gefrierender Regen", "regen"), 71: ("leichter Schneefall", "schnee"),
       73: ("Schneefall", "schnee"), 75: ("starker Schneefall", "schnee"), 77: ("Schneegriesel", "schnee"),
       80: ("Regenschauer", "regen"), 81: ("Regenschauer", "regen"), 82: ("heftige Regenschauer", "regen"),
       85: ("Schneeschauer", "schnee"), 86: ("Schneeschauer", "schnee"), 95: ("Gewitter", "gewitter"),
       96: ("Gewitter mit Hagel", "gewitter"), 99: ("Gewitter mit Hagel", "gewitter")}


STUNDEN = 8             # how many coming hours /api/wetter reports
TAGE_VORAUS = 3         # and how many coming days


def symbol_fuer(code, tag=True):
    """(German words, picture name) for a WMO weather code; a clear sky at night is the moon."""
    text, symbol = WMO.get(code, ("wechselhaft", "wolkig"))
    return text, "mond" if symbol == "sonne" and not tag else symbol


def zahl(reihen, k, i):
    """Value i of the series k of an Open-Meteo block, rounded; None if it is missing."""
    reihe = reihen.get(k) or []
    v = reihe[i] if i < len(reihe) else None
    return None if v is None else round(float(v))


def stunden_vorschau(stuendlich, ab, anzahl=STUNDEN):
    """The coming hours after `ab` (local time "YYYY-MM-DDTHH:MM" of the current weather)."""
    out = []
    for i, zeit in enumerate(stuendlich.get("time") or []):
        zeit = str(zeit)
        temp = zahl(stuendlich, "temperature_2m", i)
        if zeit <= ab or temp is None:                  # ISO times sort as text
            continue
        code, hell = zahl(stuendlich, "weather_code", i), zahl(stuendlich, "is_day", i) != 0
        text, symbol = symbol_fuer(code, hell)
        out.append({"zeit": zeit[11:16], "temp": temp, "code": code, "hell": hell, "text": text, "symbol": symbol,
                    "regen": zahl(stuendlich, "precipitation_probability", i)})
        if len(out) >= anzahl:
            break
    return out


def tage_vorschau(taeglich):
    """One entry per day of the "daily" block, today first."""
    out = []
    for i, datum in enumerate(taeglich.get("time") or []):
        code = zahl(taeglich, "weather_code", i)
        text, symbol = symbol_fuer(code)
        out.append({"datum": str(datum), "code": code, "text": text, "symbol": symbol,
                    "tmax": zahl(taeglich, "temperature_2m_max", i), "tmin": zahl(taeglich, "temperature_2m_min", i),
                    "regen": zahl(taeglich, "precipitation_probability_max", i),
                    "wind": zahl(taeglich, "wind_speed_10m_max", i)})
    return out


# ------------------------------------------------------------------ what a German sentence asks for
WOCHENTAGE = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag")
_TAG_RE = re.compile(r"\b((?:nächste[nmr]?|kommende[nmr]?)\s+)?(%s|sonnabend)(?:s|früh|morgen|vormittag|mittag|"
                     r"nachmittag|abend|nacht)?\b" % "|".join(WOCHENTAGE))
_WORT_RE = re.compile(r"[\w'’\-]+(?:\.(?=\w)[\w\-]+)*\.?|[,;:?!()]")
_VERBINDER = {"an", "am", "im", "ob", "vor", "der", "dem", "in"}      # "an der Enz", "am Main", "Weil der Stadt"
_ARTIKEL = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einem", "einer", "einen"}
_ENDE = set(WOCHENTAGE) | _ARTIKEL | set(
    "heute morgen übermorgen sonnabend wochenende woche gerade jetzt aktuell momentan derzeit zur aus denn so bitte "
    "eigentlich mal früh abend vormittag nachmittag mittag nacht uhr wird werden ist sein sieht regnen regnet "
    "schneien schneit scheint geben gibt und oder aber ob wie was wann nächste nächsten nächstes kommende kommenden "
    "für in bei zu warm kalt sonnig grad aussehen noch auch dann".split())
_KEIN_ORT = set(
    "mein meine meinem meiner meinen dein deine deinem deiner unser unsere unserem unserer euer eurem ihr ihrem "
    "ihrer sein seinem seiner dieser diesem diese welcher welchem welche etwa ca circa ungefähr mich mir dich dir "
    "uns euch ihn ihm sie ordnung draußen draussen drinnen zukunft prozent celsius fahrenheit wenigen paar einigen "
    "zwei drei vier fünf sechs sieben acht neun zehn nähe region gegend".split())
_WETTERWORT = {"regen", "schnee", "sonne", "wind", "sturm", "nebel", "gewitter", "hitze", "kälte", "frost", "wetter"}


def ort_aus_satz(text):
    """(place named in the sentence, True if it followed "in") or ("", False). "Wetter in Frankfurt am Main"."""
    worte = _WORT_RE.findall(text or "")
    klein = [w.lower().rstrip(".") for w in worte]
    for i, vor in enumerate(klein):
        if vor not in ("in", "bei", "für", "fuer"):
            continue
        j, ort = i + 1, []
        if j >= len(worte) or klein[j] in _KEIN_ORT or (vor != "in" and klein[j] in _WETTERWORT):
            continue
        if klein[j:j + 2] == ["den", "haag"]:
            return "Den Haag", vor == "in"
        while j < len(worte) and len(ort) < 6 and worte[j][0] not in ",;:?!()":
            if ort and klein[j] in _VERBINDER:
                k = j
                while k < len(worte) and klein[k] in _VERBINDER:
                    k += 1
                if k < len(worte) and worte[k][0].isalpha() and klein[k] not in _ENDE | _KEIN_ORT:
                    ort += worte[j:k + 1]
                    j = k + 1
                    continue
                break
            if klein[j] in _ENDE or (klein[j].isdigit() and (ort or len(klein[j]) != 5)):
                break
            ort.append(worte[j])
            j += 1
        name = " ".join(ort).strip(" .-")
        if name and not name.isdigit():
            return name[:80], vor == "in"
    return "", False


def tag_aus_satz(text):
    """The day a sentence asks about, as text for tag_versatz(); "" = now."""
    u = (text or "").lower()
    m = _TAG_RE.search(u)
    if m:
        return (m.group(1) or "") + m.group(2)
    if "übermorgen" in u:
        return "übermorgen"
    u = re.sub(r"\b(?:heute|guten|am|jeden)\s+morgen\b", " ", u)
    return "morgen" if re.search(r"\bmorgen\b", u) else ""


def tag_versatz(tag, heute=None):
    """(days from today, German words for that day). ValueError for anything else."""
    t = " ".join(str(tag or "").lower().split()).strip(" .!?")
    heute = heute or datetime.date.today()
    if t in ("", "heute", "jetzt", "aktuell"):
        return 0, ""
    if t in ("morgen", "übermorgen", "uebermorgen"):
        return (1, "morgen") if t == "morgen" else (2, "übermorgen")
    m = _TAG_RE.search(t)
    if m:
        wd = WOCHENTAGE.index("samstag" if m.group(2) == "sonnabend" else m.group(2))
        n = (wd - heute.weekday()) % 7
        if not n and m.group(1):
            n = 7
        return n, "am " + WOCHENTAGE[wd].title() if n else ""
    try:
        n = (datetime.date.fromisoformat(t) - heute).days
    except ValueError:
        n = -1
    if not 0 <= n <= 7:
        raise ValueError("Vorhersage gibt es nur für heute, morgen und die nächsten 7 Tage")
    return n, ("am " + WOCHENTAGE[(heute.weekday() + n) % 7].title()) if n else ""


_ORT_SETZEN_RE = re.compile(
    r"^\s*(?:(?:hey|hallo|ok|okay)[\s,]+)?(?:jarvis[\s,:!.]+)?(?:bitte\s+)?(?:(?:kannst|könntest|würdest)\s+du\s+)?"
    r"(?:(?:bitte|mal|jetzt)\s+)*(?:(?:stell|stelle|setz|setze|änder|ändere|aendere|wechsel|wechsle|mach|mache)\s+)?"
    r"(?:(?:bitte|mal|jetzt)\s+)*(?:(?:den|meinen|mein|der)\s+)?wetter[\s\-]?(?:stand)?ort\s+(?:(?:bitte|mal|jetzt)\s+)*"
    r"(?:auf|zu|nach)\s+(.+)$", re.I)


def ort_befehl(text):
    """"Stell den Wetter-Ort auf Ulm" -> "Ulm", otherwise None."""
    m = _ORT_SETZEN_RE.match((text or "").strip().rstrip(" .!?"))
    if not m:
        return None
    ort = m.group(1)
    while True:
        kurz = re.sub(r"[\s,]+(?:um|ein|bitte|stellen|setzen|ändern|umstellen|wechseln|danke)$", "", ort, flags=re.I)
        if kurz == ort:
            break
        ort = kurz
    ort = ort.strip(" .,!?\"'„“")
    return ort if ort and len(ort) <= 80 and not re.search(r"\bnicht\b", ort, re.I) else None


class OrtUnbekannt(ValueError):
    pass


class Wetter(object):
    def __init__(self, app):
        self.app = app
        self.cache = {}
        self.sperre = threading.Lock()

    def _gemerkt(self, key, sek, fn):
        with self.sperre:
            hit = self.cache.get(key)
            if hit and time.time() - hit[0] < sek:
                return hit[1]
        wert = fn()
        with self.sperre:
            self.cache[key] = (time.time(), wert)
        return wert

    def ort_suchen(self, ort):
        def holen():
            q = urllib.parse.urlencode({"name": ort, "count": 1, "language": "de", "format": "json"})
            j = netz.json_anfrage(GEO_URL + "?" + q, erlaubt=ERLAUBT, zeit=8, grenze=200_000)
            r = (j.get("results") or [None])[0]
            if not isinstance(r, dict):
                mit_plz = re.match(r"^\d{5}\s+(\D.*)$", ort)            # the search knows no "71665 Vaihingen"
                if mit_plz:
                    return self.ort_suchen(mit_plz.group(1))
                raise OrtUnbekannt("Ort '%s' nicht gefunden" % ort)
            return float(r["latitude"]), float(r["longitude"]), str(r.get("name") or ort)[:80]
        return self._gemerkt("geo:" + ort.lower(), 86400, holen)

    def jetzt(self, ort=None, tag=None):
        """Weather now (tag empty or "heute") or the forecast of one day, for the home place or any other one."""
        s = self.app.einstellungen.alle()
        ort = (str(ort or "").strip() or (s.get("ort") or "Berlin").strip())[:80]
        if s.get("strikt_lokal"):
            return {"fehler": "Strikt lokal ist an, deshalb wird kein Wetter aus dem Internet geladen.", "ort": ort}

        def holen():
            lat, lon, name = self.ort_suchen(ort)
            q = urllib.parse.urlencode({"latitude": lat, "longitude": lon,
                                        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day",
                                        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                                                 "precipitation_probability_max,wind_speed_10m_max",
                                        "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
                                        "timezone": "auto", "forecast_days": 8})
            j = netz.json_anfrage(WETTER_URL + "?" + q, erlaubt=ERLAUBT, zeit=8, grenze=200_000)
            c, d = j["current"], j.get("daily") or {}
            code, hell = int(c["weather_code"]), bool(c.get("is_day", 1))
            text, symbol = symbol_fuer(code, hell)
            tage = tage_vorschau(d)
            return {"ort": name, "temp": round(float(c["temperature_2m"])), "gefuehlt": round(float(c["apparent_temperature"])),
                    "code": code, "hell": hell, "text": text, "symbol": symbol,
                    "wind": round(float(c.get("wind_speed_10m") or 0)),
                    "tmax": zahl(d, "temperature_2m_max", 0), "tmin": zahl(d, "temperature_2m_min", 0),
                    "regen": zahl(d, "precipitation_probability_max", 0), "quelle": "Open-Meteo",
                    "stunden": stunden_vorschau(j.get("hourly") or {}, str(c.get("time") or "")),
                    "vorschau": tage[1:1 + TAGE_VORAUS], "tage": tage}
        try:
            versatz, wann = tag_versatz(tag)
            alles = self._gemerkt("wetter:" + ort.lower(), 600, holen)
            if not versatz:
                return {k: v for k, v in alles.items() if k != "tage"}
            if versatz >= len(alles["tage"]) or alles["tage"][versatz]["tmax"] is None:
                raise ValueError("für %s liegt keine Vorhersage vor" % wann)
            return dict(alles["tage"][versatz], ort=alles["ort"], tag=wann, quelle="Open-Meteo")
        except OrtUnbekannt as e:
            return {"fehler": str(e), "ort": ort, "unbekannt": True}
        except Exception as e:
            return {"fehler": (str(e)[:160] or type(e).__name__), "ort": ort}

    def ort_setzen(self, ort):
        """Changes the home place (setting "ort"). Returns the spoken answer."""
        s = self.app.einstellungen.alle()
        bisher = s.get("ort") or "Berlin"
        name = ""
        if not s.get("strikt_lokal"):
            try:
                name = self.ort_suchen(ort)[2]
            except OrtUnbekannt:
                return "Den Ort %s finde ich nicht. Der Wetter-Ort bleibt %s." % (ort, bisher)
            except Exception:
                return "Ich konnte %s gerade nicht prüfen. Der Wetter-Ort bleibt %s." % (ort, bisher)
        # the user's own wording finds the same place again; a lower-case one gets the proper spelling
        neu = (name or ort.title()) if ort == ort.lower() else ort
        fehler, _ = self.app.einstellungen.aendern({"ort": neu})
        if fehler:
            return "Der Ort ließ sich nicht speichern. Der Wetter-Ort bleibt %s." % bisher
        return "Der Wetter-Ort ist jetzt %s." % neu


def satz(w):
    if w.get("fehler"):
        return "Wetter für %s: nicht abrufbar (%s). Sag ehrlich, dass das Wetter gerade nicht lädt." % (w.get("ort"), w["fehler"])
    if w.get("tag"):
        t = "Wettervorhersage für %s %s (%s): %s, %s bis %s Grad" % (w["ort"], w["tag"], w["datum"], w["text"], w["tmin"],
                                                                   w["tmax"])
        if w.get("wind") is not None:
            t += ", Wind bis %s km/h" % w["wind"]
    else:
        t = "Wetter in %s jetzt: %s Grad (gefühlt %s), %s, Wind %s km/h" % (w["ort"], w["temp"], w["gefuehlt"], w["text"],
                                                                           w["wind"])
        if w.get("tmax") is not None:
            t += ", heute %s bis %s Grad" % (w["tmin"], w["tmax"])
    if w.get("regen") is not None:
        t += ", Regenwahrscheinlichkeit bis %s Prozent" % w["regen"]
    return t + ". Quelle: Open-Meteo."


def kurzsatz(w):
    """Fertige Antwort ohne KI (Sparmodus)."""
    if w.get("fehler"):
        return "Das Wetter lädt gerade nicht: %s." % w["fehler"]
    if w.get("tag"):
        t = "In %s %s: %s, %s bis %s Grad." % (w["ort"], w["tag"], w["text"], w["tmin"], w["tmax"])
        if w.get("regen") is not None:
            t += " Regenwahrscheinlichkeit %s Prozent." % w["regen"]
        return t
    t = "In %s sind es %s Grad, %s." % (w["ort"], w["temp"], w["text"])
    if w.get("tmax") is not None:
        t += " Heute %s bis %s Grad." % (w["tmin"], w["tmax"])
    return t


def einrichten(app):
    w = Wetter(app)
    app.dienste["wetter"] = w
    app.route("GET", "/api/wetter", lambda a: dict(w.jetzt(), ok=True))
