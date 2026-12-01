# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul wetter: aktuelles Wetter und Vorhersage (bis 7 Tage) für jeden Ort über Open-Meteo (ohne Schlüssel).

/api/wetter liefert dazu den WMO-Wettercode, Tag oder Nacht, die nächsten Stunden und die nächsten drei Tage (für das
Wetter-Widget der Zentrale).

Fragen nach mehreren Tagen ("in den nächsten Tagen", "am Wochenende") bekommen jeden Tag einzeln mit
Regenwahrscheinlichkeit und Menge. Verlangt eine KI für eine Wettervorhersage die Websuche, antwortet dieses Modul
(statt_suche).

Gesendet wird nur der Ortsname (zur Ortssuche) bzw. die Koordinaten. Bei „Strikt lokal“ wird nichts abgerufen.
"""
import datetime
import difflib
import math
import re
import threading
import time
import unicodedata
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


def menge(reihen, i):
    """Precipitation of day i in millimetres, one decimal; None if it is missing."""
    reihe = reihen.get("precipitation_sum") or []
    v = reihe[i] if i < len(reihe) else None
    return None if v is None else round(float(v), 1)


def tage_vorschau(taeglich):
    """One entry per day of the "daily" block, today first."""
    out = []
    for i, datum in enumerate(taeglich.get("time") or []):
        code = zahl(taeglich, "weather_code", i)
        text, symbol = symbol_fuer(code)
        out.append({"datum": str(datum), "code": code, "text": text, "symbol": symbol,
                    "tmax": zahl(taeglich, "temperature_2m_max", i), "tmin": zahl(taeglich, "temperature_2m_min", i),
                    "regen": zahl(taeglich, "precipitation_probability_max", i), "menge": menge(taeglich, i),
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
    "für in bei zu warm kalt sonnig grad aussehen noch auch dann auf da dort".split())
_KEIN_ORT = set(
    "mein meine meinem meiner meinen dein deine deinem deiner unser unsere unserem unserer euer eurem ihr ihrem "
    "ihrer sein seinem seiner dieser diesem diese welcher welchem welche etwa ca circa ungefähr mich mir dich dir "
    "uns euch ihn ihm sie ordnung draußen draussen drinnen zukunft prozent celsius fahrenheit wenigen paar einigen "
    "zwei drei vier fünf sechs sieben acht neun zehn nähe region gegend jeden jede jedem jeder alle alles "
    "keinen fall".split())
_WETTERWORT = {"regen", "schnee", "sonne", "wind", "sturm", "nebel", "gewitter", "hitze", "kälte", "frost", "wetter"}


def ort_aus_satz(text, vorwoerter=("in", "bei", "für", "fuer")):
    """(place named in the sentence, True if it followed "in") or ("", False). "Wetter in Frankfurt am Main"."""
    for name, vor in _ortsangaben(text, vorwoerter):
        return name, vor == "in"
    return "", False


def ort_und_region(text):
    """(place, True if it followed "in", region or country) of a sentence. "auf Sardinien in Sorso" gives ("Sorso",
    True, "Sardinien"); "auf Mallorca" alone is the place itself. "in Sorso in Italien" stays one name, the place
    search splits it only if nothing has that name ("Neustadt in Holstein" has)."""
    angaben = []
    for name, vor in _ortsangaben(text, ("in", "bei", "für", "fuer", "auf")):
        teile = re.split(r"\s+in\s+", name) if vor == "auf" else [name]     # "auf Sardinien in Sorso"
        angaben.append((teile[0], vor))
        angaben += [(t, "in") for t in teile[1:]]
    orte = [a for a in angaben if a[1] != "auf"]
    regionen = [a[0] for a in angaben if a[1] == "auf"]
    if orte:
        return orte[0][0], orte[0][1] == "in", regionen[0] if regionen else ""
    if regionen:
        return regionen[0], False, ""
    return "", False, ""


def _ortsangaben(text, vorwoerter):
    """(name, preposition) for every place-like phrase after one of the prepositions, in sentence order."""
    worte = _WORT_RE.findall(text or "")
    klein = [w.lower().rstrip(".") for w in worte]
    for i, vor in enumerate(klein):
        if vor not in vorwoerter:
            continue
        j, ort = i + 1, []
        if j >= len(worte) or klein[j] in _KEIN_ORT or (vor != "in" and klein[j] in _WETTERWORT):
            continue
        if klein[j:j + 2] == ["den", "haag"]:
            yield "Den Haag", vor
            continue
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
            yield name[:80], vor


_MEHRERE_RE = re.compile(r"\b(?:nächste\w*|kommende\w*|weitere\w*|paar)\s+(?:[\w]+\s+)?tage\w*|"
                         r"\b(?:[2-7]|zwei|drei|vier|fünf|sechs|sieben)\s+tage\w*|\bwoche\b|wochenvorhersage|"
                         r"^\s*(?:tage|vorhersage)\s*$")


def zeitraum(text):
    """"wochenende", "woche" (the coming days) or "" if the text asks about at most one day."""
    u = (text or "").lower()
    if "wochenende" in u:
        return "wochenende"
    return "woche" if _MEHRERE_RE.search(u) else ""


def tag_aus_satz(text):
    """The day a sentence asks about, as text for tag_versatz(), or several days (zeitraum); "" = now."""
    u = (text or "").lower()
    m = _TAG_RE.search(u)
    if m:
        return (m.group(1) or "") + m.group(2)
    if zeitraum(u):
        return zeitraum(u)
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


# ------------------------------------------------------------------ a web search that is really a weather question
_SUCHWETTER_RE = re.compile(r"\b(?:wetter|wettervorhersage|wetterbericht|wetterprognose|regenvorhersage|"
                            r"regenwahrscheinlichkeit|temperaturvorhersage|regnet|regnen)\b|"
                            r"\b(?:regen|temperatur\w*|schnee)\b.*\bvorhersage\b|\bvorhersage\b.*\b(?:regen|temperatur|schnee)|"
                            r"\bwie\s*viele?\s+grad\b|"                  # "Temperatur Sorso aktuell": the weather now
                            r"\btemperatur\w*\b.*\b(?:aktuell\w*|jetzt|heute|gerade|morgen)\b|"
                            r"\b(?:aktuell\w*|jetzt|heute|gerade|morgen)\b.*\btemperatur")
# not a forecast: the past, climate, or something to buy
_KEIN_SUCHWETTER_RE = re.compile(r"\b(?:gestern|vorgestern|letzte[nmrs]?|vergangen\w*|rekord\w*|klima\w*|historisch\w*|"
                                 r"kaufen|preise?|testbericht|apps?)\b")
_FUELL = set(WOCHENTAGE) | set(
    "wetter wettervorhersage wetterbericht wetterprognose vorhersage prognose regen regnet regnen regenvorhersage "
    "regenwahrscheinlichkeit niederschlag temperatur temperaturen temperaturvorhersage schnee wind heute morgen "
    "übermorgen jetzt aktuell aktuelle aktuelles aktuellen wochenende woche tage tagen tag nächste nächsten nächster "
    "kommende kommenden diese diesem dieser dieses für bei in die das den und oder von bis ab wird es soll wie ist "
    "stunden uhr grad viel viele wieviel gerade deutschland januar februar märz april mai juni juli august september oktober november dezember".split())


def ort_aus_suche(begriff):
    """The place in search words such as "Wetter Vaihingen an der Enz Vorhersage", "" for the home place."""
    ort, _ = ort_aus_satz(begriff)
    if ort and ort.split()[0].lower() not in _FUELL:
        return ort
    rest = [w for w in _WORT_RE.findall(begriff or "") if w[0].isalnum() and w.lower().rstrip(".") not in _FUELL
            and not (w.rstrip(".").replace(".", "").isdigit() and len(w) != 5)]
    while rest and rest[0].lower() in _VERBINDER:
        rest.pop(0)
    return ort_aus_satz("in " + " ".join(rest))[0] if rest else ""


class OrtUnbekannt(ValueError):
    pass


class OrtUnklar(OrtUnbekannt):
    """Several places fit, or only a vague one: better to ask than to give the weather of the wrong place."""

    def __init__(self, ort, vorschlaege):
        self.vorschlaege = vorschlaege
        OrtUnbekannt.__init__(self, "Bei '%s' bin ich unsicher, welcher Ort gemeint ist: %s" % (
            ort, " oder ".join(vorschlaege) if vorschlaege else "keiner passt sicher"))


def _norm(name):
    """Lower case without accents and punctuation: "Frankfurt (Oder)" ~ "frankfurt oder". German umlauts become two
    letters, so "Müchen" is not the Chinese "Muchen"."""
    t = str(name or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("ø", "o")):
        t = t.replace(a, b)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _klang(name):
    """How a name sounds to the speech recognition: German ears swallow the r and hear "au" for "o", so "Sorso",
    "Soso" and "Sausol" come close."""
    t = _norm(name).replace(" ", "").replace("au", "o").replace("r", "").replace("h", "")
    return re.sub(r"(.)\1+", r"\1", t)


def _aehnlich(a, b):
    return difflib.SequenceMatcher(None, _klang(a), _klang(b)).ratio()


def klingt_gleich(a, b):
    """True if two place names are probably the same place heard twice ("Soso", "Sausol" for "Sorso")."""
    return bool(a and b) and _aehnlich(a, b) >= 0.7


def _beschreibung(r):
    """ "Sorso (Sardinien, Italien)" for a question back."""
    mehr = [str(r[k]) for k in ("admin1", "country") if r.get(k)]
    return "%s (%s)" % (r.get("name"), ", ".join(mehr)) if mehr else str(r.get("name"))


def _im_gebiet(r, region):
    """True if result r lies in the named region or country (admin1 to admin4, country)."""
    rk = _norm(region)
    for k in ("admin1", "admin2", "admin3", "admin4", "country"):
        feld = _norm(r.get(k))
        if feld and (feld == rk or feld.startswith(rk + " ") or rk in feld.split()):
            return True
    return False


def _km(a, b):
    """Distance in km between two results (good enough for "near the island")."""
    la1, lo1, la2, lo2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(h)))


NAH_KM = 150            # a region that is no admin unit ("Mallorca"): places this close to it count
GROSS = 5000            # an exact name with this many inhabitants is meant even if the name exists elsewhere too


def _bester(name, liste):
    """The result meant by a bare name. The search ranks "Sorsogon" (Philippines) before "Sorso" (Sardinia), so an
    exact name wins over a similar one; a small exact name that exists in several countries is asked back."""
    k = _norm(name)
    exakt = [r for r in liste if _norm(r.get("name")) == k]
    wort = [r for r in liste if _norm(r.get("name")).startswith(k + " ")]      # "Frankfurt" -> "Frankfurt am Main"
    if exakt:
        erster = exakt[0]
        vorn = [r for r in wort[:1] if liste.index(r) < liste.index(erster)]
        if vorn and (vorn[0].get("population") or 0) >= max(GROSS, 10 * (erster.get("population") or 0)):
            return vorn[0]                              # the city ranked first, not the hamlet named "Frankfurt"
        if len(exakt) == 1 or len({r.get("country") for r in exakt}) == 1 or (erster.get("population") or 0) >= GROSS:
            return erster
        raise OrtUnklar(name, [_beschreibung(r) for r in exakt[:3]])
    if wort:                                            # "Bad Homburg" -> "Bad Homburg vor der Höhe"
        return wort[0]
    nah = [r for r in liste[:3] if _aehnlich(name, r.get("name")) >= 0.85]      # a typo such as "Müchen"
    if nah:
        return nah[0]
    raise OrtUnklar(name, [_beschreibung(r) for r in liste[:3]])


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
        """(latitude, longitude, name). "Sorso", "Sorso, Sardinien" and "Sorso Sardinien" find the town on Sardinia."""
        r = self.ort_finden(ort)
        return float(r["latitude"]), float(r["longitude"]), str(r.get("name") or ort)[:80]

    def ort_finden(self, ort):
        """The geocoding result for a place, optionally "place, region or country". OrtUnklar if it is not clear."""
        return self._gemerkt("geo:" + ort.lower(), 86400, lambda: self._finden(ort))

    def _treffer(self, name, anzahl=10):
        def holen():
            q = urllib.parse.urlencode({"name": name, "count": anzahl, "language": "de", "format": "json"})
            j = netz.json_anfrage(GEO_URL + "?" + q, erlaubt=ERLAUBT, zeit=8, grenze=2_000_000)
            return [r for r in (j.get("results") or []) if isinstance(r, dict) and "latitude" in r and "longitude" in r]
        return self._gemerkt("geoliste:%d:%s" % (anzahl, name.lower()), 86400, holen)

    def _finden(self, ort):
        name, _, region = (s.strip() for s in ort.partition(","))
        liste = self._treffer(name) if name else []
        if region:
            return self._in_region(name, region, liste)
        if not liste:
            mit_plz = re.match(r"^\d{5}\s+(\D.*)$", name)            # the search knows no "71665 Vaihingen"
            if mit_plz:
                return self._finden(mit_plz.group(1))
            if " in " in name:                                        # "Sorso in Italien", "Neustadt in Holstein"
                vorn, _, hinten = name.rpartition(" in ")
                return self._finden(vorn + ", " + hinten)
            worte = name.split()
            for i in range(len(worte) - 1, max(0, len(worte) - 3), -1):     # "Sorso Sardinien": a region at the end
                try:
                    return self._finden(" ".join(worte[:i]) + ", " + " ".join(worte[i:]))
                except OrtUnklar:
                    raise
                except OrtUnbekannt:
                    continue
            raise OrtUnbekannt("Ort '%s' nicht gefunden" % ort)
        return _bester(name, liste)

    def _in_region(self, name, region, liste):
        """The place in this region whose name fits best: the exact name, otherwise the one that sounds closest."""
        mitte = []

        def im_gebiet(pool):
            treffer = [r for r in pool if _im_gebiet(r, region)]
            if treffer:
                return treffer
            if not mitte:                                     # an island or area that is no admin unit ("Mallorca")
                mitte.extend(self._treffer(region)[:1] or [None])
            return [r for r in pool if mitte[0] and _km(r, mitte[0]) <= NAH_KM]

        pool = list(liste)
        exakt = [r for r in im_gebiet(pool) if _norm(r.get("name")) == _norm(name)]
        if exakt:
            return exakt[0]
        # misheard ("Soso" for "Sorso"): look among names that start like it, with and without a swallowed r
        basis = _norm(name).replace(" ", "").replace("au", "o")
        for anfang in dict.fromkeys(a for a in (basis[:3], basis[:2] + "r") if len(a) == 3):
            pool += self._treffer(anfang, 100)
        drin = im_gebiet(pool)
        wort = [r for r in drin if _norm(r.get("name")).startswith(_norm(name) + " ")]    # "Palma de Mallorca"
        if wort:
            return wort[0]
        if drin:
            r = max(drin, key=lambda r: _aehnlich(name, r.get("name")))
            if klingt_gleich(name, r.get("name")):
                return r
        raise OrtUnbekannt("In %s finde ich keinen Ort, der wie '%s' klingt" % (region, name))

    def jetzt(self, ort=None, tag=None):
        """Weather now (tag empty or "heute") or the forecast of one day, for the home place or any other one."""
        s = self.app.einstellungen.alle()
        ort = (str(ort or "").strip() or (s.get("ort") or "Berlin").strip())[:80]
        if s.get("strikt_lokal"):
            return {"fehler": "Strikt lokal ist an, deshalb wird kein Wetter aus dem Internet geladen.", "ort": ort}

        def holen():
            gefunden = self.ort_finden(ort)
            lat, lon, name = float(gefunden["latitude"]), float(gefunden["longitude"]), str(gefunden.get("name") or ort)[:80]
            q = urllib.parse.urlencode({"latitude": lat, "longitude": lon,
                                        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day",
                                        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                                                 "precipitation_probability_max,precipitation_sum,wind_speed_10m_max",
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
                    "gebiet": str(gefunden.get("admin1") or "")[:80], "land": str(gefunden.get("country") or "")[:80],
                    "stunden": stunden_vorschau(j.get("hourly") or {}, str(c.get("time") or "")),
                    "vorschau": tage[1:1 + TAGE_VORAUS], "tage": tage}
        try:
            mehrere = zeitraum(tag)
            versatz, wann = (0, "") if mehrere else tag_versatz(tag)
            alles = self._gemerkt("wetter:" + ort.lower(), 600, holen)
            if mehrere:
                return mehrere_tage(alles, mehrere, tag)
            if not versatz:
                return {k: v for k, v in alles.items() if k != "tage"}
            if versatz >= len(alles["tage"]) or alles["tage"][versatz]["tmax"] is None:
                raise ValueError("für %s liegt keine Vorhersage vor" % wann)
            return dict(alles["tage"][versatz], ort=alles["ort"], gebiet=alles["gebiet"], land=alles["land"], tag=wann,
                        quelle="Open-Meteo")
        except OrtUnbekannt as e:
            return dict({"fehler": str(e), "ort": ort, "unbekannt": True},
                        **({"vorschlaege": e.vorschlaege} if isinstance(e, OrtUnklar) else {}))
        except Exception as e:
            return {"fehler": (str(e)[:160] or type(e).__name__), "ort": ort}

    def statt_suche(self, begriff):
        """The forecast as context for an AI that asked the web search for the weather, or None: then it searches."""
        u = (begriff or "").lower()
        if not _SUCHWETTER_RE.search(u) or _KEIN_SUCHWETTER_RE.search(u):
            return None
        ort = ort_aus_suche(begriff)
        w = self.jetzt(ort, "woche")
        heimat = str(self.app.einstellungen.wert("ort") or "")
        if w.get("unbekannt") and set(ort.lower().split()) <= set(heimat.lower().split()):    # "Vaihingen Enz"
            w = self.jetzt(None, "woche")
        return None if w.get("fehler") and w.get("vorschlaege") is None else satz(w)     # unclear: ask back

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


def mehrere_tage(alles, art, tag):
    """The answer of jetzt() for several days: the coming week (today first) or the next weekend."""
    tage = [dict(t, name=_tagname(i, t["datum"])) for i, t in enumerate(alles["tage"]) if t["tmax"] is not None]
    if art == "wochenende":
        ab = next((i for i, t in enumerate(tage) if _wochentag(t["datum"]) >= 5), len(tage))
        tage = [t for t in tage[ab:ab + 2] if _wochentag(t["datum"]) >= 5]
        wann = "am Wochenende"
    else:
        zahl_tage = re.search(r"\b([2-7])\s+tage", str(tag or "").lower())
        tage = tage[:int(zahl_tage.group(1)) + 1 if zahl_tage else 7]
        wann = "in den nächsten Tagen"
    if not tage:
        raise ValueError("für %s liegt keine Vorhersage vor" % wann)
    return {"ort": alles["ort"], "gebiet": alles["gebiet"], "land": alles["land"], "tag": wann, "mehrere": tage,
            "quelle": "Open-Meteo",
            "temp": alles["temp"], "text": alles["text"]}


def _wochentag(datum):
    return datetime.date.fromisoformat(datum).weekday()


def _tagname(i, datum):
    return ("heute", "morgen")[i] if i < 2 else WOCHENTAGE[_wochentag(datum)].title()


def _mm(v):
    return ("%.1f" % v).replace(".", ",")


def _tageszeile(t):
    teile = ["%s, %s bis %s Grad" % (t["text"], t["tmin"], t["tmax"])]
    if t.get("regen") is not None:
        teile.append("Regenwahrscheinlichkeit %s Prozent" % t["regen"])
    if t.get("menge") is not None:
        teile.append("%s mm Niederschlag" % _mm(t["menge"]))
    if t.get("wind") is not None:
        teile.append("Wind bis %s km/h" % t["wind"])
    d = datetime.date.fromisoformat(t["datum"])
    return "%s (%s %02d.%02d.): %s" % (t["name"], WOCHENTAGE[d.weekday()][:2].title(), d.day, d.month, ", ".join(teile))


def gemerkter_ort(w):
    """ "Sorso, Sardinien": finds the same place again in a follow-up question; "" if w is no weather."""
    if w.get("fehler") or not w.get("ort"):
        return ""
    return ", ".join(x for x in (w["ort"], w.get("gebiet")) if x)


def satz(w):
    if w.get("vorschlaege") is not None:
        return ("Wetter für %s: Der Ort ist nicht eindeutig (%s). Frag kurz nach, welcher Ort gemeint ist, und nenne "
                "keine Wetterwerte." % (w.get("ort"), w["fehler"]))
    if w.get("fehler"):
        return "Wetter für %s: nicht abrufbar (%s). Sag ehrlich, dass das Wetter gerade nicht lädt." % (w.get("ort"), w["fehler"])
    if w.get("mehrere"):
        return ("Wettervorhersage für %s %s. Jetzt: %s Grad, %s. Tag für Tag:\n%s\nQuelle: Open-Meteo. Beantworte die "
                "Frage aus diesen Daten, eine Websuche ist dafür nicht nötig."
                % (w["ort"], w["tag"], w["temp"], w["text"], "\n".join(_tageszeile(t) for t in w["mehrere"])))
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
    if w.get("menge") is not None:
        t += ", %s mm Niederschlag" % _mm(w["menge"])
    return t + ". Quelle: Open-Meteo."


def kurzsatz(w):
    """Fertige Antwort ohne KI (Sparmodus)."""
    if w.get("vorschlaege"):
        return "Welchen Ort meinst du: %s?" % " oder ".join(w["vorschlaege"])
    if w.get("unbekannt"):
        return "%s. Welchen Ort meinst du genau?" % w["fehler"]
    if w.get("fehler"):
        return "Das Wetter lädt gerade nicht: %s." % w["fehler"]
    if w.get("mehrere"):
        tage = w["mehrere"]
        nass = [t for t in tage if (t.get("regen") or 0) >= 50 or (t.get("menge") or 0) >= 1]
        if nass:
            t = "In %s %s ist Niederschlag wahrscheinlich: %s." % (w["ort"], w["tag"], "; ".join(
                "%s %s%s" % (n["name"], n["text"], "" if n.get("regen") is None else ", %s Prozent" % n["regen"])
                + ("" if n.get("menge") is None else ", %s Millimeter" % _mm(n["menge"])) for n in nass))
        else:
            hoch = max(tage, key=lambda x: x.get("regen") or 0)
            t = "In %s sieht es %s eher trocken aus, höchstens %s Prozent Regenwahrscheinlichkeit (%s)." % (
                w["ort"], w["tag"], hoch.get("regen") or 0, hoch["name"])
        if w.get("temp") is not None:                       # "Wie ist es in New York und die nächsten 3 Tage?"
            t = "In %s sind es jetzt %s Grad, %s. %s" % (w["ort"], w["temp"], w["text"], t)
        return t + " Temperaturen von %s bis %s Grad." % (min(x["tmin"] for x in tage), max(x["tmax"] for x in tage))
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
