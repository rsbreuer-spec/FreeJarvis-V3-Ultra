# Kalender plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""The calendar: reads the user's appointments from one or more iCal subscription addresses (e.g. kalender.digital:
menu ☰ → „iCal-Export“) and shows them in the Zentrale (widget „Kalender“) and to the brain (tool `termine`).

Hard limits:
- It only reads. There is no code that writes to a calendar.
- The address is a secret (whoever has it sees every appointment): it lives in daten/schluessel.json, is never sent
  to the browser, never written to the log, never part of a prompt or an answer. Errors name the source, not the
  address.
- Only over jarvis.kern.netz (no redirects, no proxy, pinned addresses). Into the internet only with https. With
  „Strikt lokal“ only a calendar on this PC or in the home network.
- Appointments are foreign text (others can write them through an editor link or an import): the tool is `fremd`.
- A cloud AI gets neither the tool nor the appointments unless the user allows it („Termine an Cloud-KI“, off).
"""
import datetime
import importlib.util
import os
import re
import threading
import time
import urllib.error

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern import netz, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "kalender"
TITEL = "Kalender"
G = "kalender"
_HERE = os.path.dirname(os.path.abspath(__file__))


def _part(name):
    """Another file of this plugin (the plugin folder is not a Python package)."""
    spec = importlib.util.spec_from_file_location("jarvis_plugin_kalender_" + name, os.path.join(_HERE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ical = _part("ical")

OPTIONEN = [
    Option("kalender_an", "bool", False, G, "Kalender",
           "An: Jarvis liest deine Termine über die iCal-Adresse, zeigt sie im Widget „Kalender“ und beantwortet "
           "Fragen wie „Was hab ich morgen?“. Er liest nur, eintragen kann er nichts."),
    Option("kalender_quellen", "text", "", G, "iCal-Adressen",
           "Bei kalender.digital: Kalender öffnen → Menü ☰ → „iCal-Export“ → Adresse für „Alle Unterkalender“ "
           "kopieren. Mehrere Kalender mit Semikolon trennen, je „Name = Adresse“, z. B. „Privat = https://…; "
           "RBE = https://…“. Die Adresse ist wie ein Schlüssel: Wer sie hat, sieht alle Termine. Sie bleibt auf "
           "diesem PC. Danach im Widget „Kalender“ auf „Neu laden“: Dort steht, ob es klappt.",
           geheim=True, max_laenge=4000),
    Option("kalender_tage", "int", 14, G, "So viele Tage vorausschauen",
           "Für das Widget und für Fragen ohne Zeitangabe.", minimum=1, maximum=60),
    Option("kalender_cloud", "bool", False, "datenschutz", "Termine an Cloud-KI",
           "Aus: Deine Termine bekommt nur die lokale KI. An: Auch eine KI aus dem Internet (Gemini, ChatGPT, Claude) "
           "darf sie lesen, nur den gefragten Zeitraum, Notizen gekürzt. Im Kalender stehen oft Daten anderer "
           "Menschen (Kunden, Gäste)."),
]

CACHE_S = 600
TICK_S = 60
TIMEOUT_S = 15
MAX_BYTES = 5_000_000
MAX_SOURCES = 10
TEXT_CUT = 200
SHOW_MAX = 80                    # appointments in one tool answer
SOURCE_RE = re.compile(r"^(?:([^=]{1,40}?)\s*=\s*)?((?:https?|webcal)://\S+)$", re.I)
WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONTHS = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november",
          "dezember")


class KalenderFehler(Exception):
    pass


# ------------------------------------------------------------------ the setting „iCal-Adressen“
def parse_sources(text):
    """'Privat = https://…; RBE = webcal://…' -> ([(name, url)], [problem]). Problems never contain the address."""
    out, problems, names = [], [], set()
    items = [x.strip() for x in re.split(r"[;\n]", str(text or "")) if x.strip()]
    for n, item in enumerate(items, 1):
        m = SOURCE_RE.match(item)
        if not m:
            problems.append("Eintrag %d ist keine Adresse (sie beginnt mit https://)." % n)
            continue
        name, url = (m.group(1) or "").strip(), m.group(2)
        if url.lower().startswith("webcal://"):
            url = "https://" + url[len("webcal://"):]
        if "@" in url.split("/")[2]:
            problems.append("Eintrag %d: keine Zugangsdaten in der Adresse." % n)
            continue
        name = re.sub(r"[^\w äöüÄÖÜß.&+-]", "", name)[:30].strip() or "Kalender"
        base, k = name, 2
        while name.lower() in names:
            name, k = "%s %d" % (base, k), k + 1
        names.add(name.lower())
        out.append((name, url))
        if len(out) >= MAX_SOURCES:
            break
    return out, problems


# ------------------------------------------------------------------ days in a sentence
def day_from(text, today):
    """'morgen', 'Freitag', '24.12.', '2026-12-24', 'wochenende', 'nächste woche' -> (date, days or None).
    Raises KalenderFehler for something unreadable."""
    t = re.sub(r"\s+", " ", str(text or "").strip().lower().replace("ue", "ü").replace("ae", "ä"))
    t = re.sub(r"^(am|an|ab|für|den|dem|kommenden|kommender)\s+", "", t)
    if t in ("", "heute", "jetzt", "gerade"):
        return today, None
    if t == "morgen":
        return today + datetime.timedelta(days=1), 1
    if t == "übermorgen":
        return today + datetime.timedelta(days=2), 1
    if t == "gestern":
        return today - datetime.timedelta(days=1), 1
    if "wochenende" in t:
        delta = (5 - today.weekday()) % 7
        if today.weekday() == 6:
            return today, 1
        if "nächst" in t and delta == 0:
            delta = 7
        return today + datetime.timedelta(days=delta), 2
    if re.fullmatch(r"(diese )?woche", t):
        return today, 7 - today.weekday()
    if re.fullmatch(r"nächste woche", t):
        return today + datetime.timedelta(days=7 - today.weekday()), 7
    if re.fullmatch(r"(diesen |nächsten )?monat", t) and "nächst" not in t:
        return today, 30
    nxt = "nächst" in t
    t2 = re.sub(r"^(nächsten|nächste|nächster|diesen|diese|dieser)\s+", "", t)
    for i, w in enumerate(WEEKDAYS):
        if t2 in (w.lower(), w.lower()[:2], w.lower()[:3]):
            delta = (i - today.weekday()) % 7
            if nxt and delta == 0:
                delta = 7
            return today + datetime.timedelta(days=delta), 1
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return _date(int(m.group(1)), int(m.group(2)), int(m.group(3))), 1
    m = re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.?(?:\s?(\d{2,4}))?", t)
    if m:
        return _guess_year(int(m.group(1)), int(m.group(2)), m.group(3), today), 1
    m = re.fullmatch(r"(\d{1,2})\.?\s?([a-zä]+)\.?(?:\s(\d{4}))?", t)
    if m:
        month = next((i + 1 for i, n in enumerate(MONTHS) if m.group(2) == n or (len(m.group(2)) >= 3 and n.startswith(m.group(2)))), 0)
        if month:
            return _guess_year(int(m.group(1)), month, m.group(3), today), 1
    raise KalenderFehler("Den Tag „%s“ verstehe ich nicht. Nimm heute, morgen, einen Wochentag oder ein Datum "
                         "wie 24.12." % str(text)[:40])


def _date(y, m, d):
    try:
        return datetime.date(y, m, d)
    except ValueError:
        raise KalenderFehler("Dieses Datum gibt es nicht.")


def _guess_year(d, m, y, today):
    if y:
        y = int(y)
        return _date(y + 2000 if y < 100 else y, m, d)
    guess = _date(today.year, m, d) if not (m == 2 and d == 29) else None
    if guess is None or guess < today - datetime.timedelta(days=30):      # „24.1.“ in December: next year
        for y in range(today.year, today.year + 5):
            try:
                g = datetime.date(y, m, d)
            except ValueError:
                continue
            if g >= today - datetime.timedelta(days=30):
                return g
    return guess


def day_name(d, today=None):
    text = "%s, %d.%d." % (WEEKDAYS[d.weekday()], d.day, d.month)
    if today is not None and d.year != today.year:
        text += str(d.year)
    if today is not None:
        word = {0: "heute", 1: "morgen", 2: "übermorgen"}.get((d - today).days)
        if word:
            text = "%s (%s)" % (word.capitalize(), text)
    return text


def _clock(t):
    return "%d:%02d" % (t.hour, t.minute)


def _cut(text, n=TEXT_CUT):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


# ------------------------------------------------------------------ the service
class Kalender(object):
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.cache = {}                    # (name, url) -> {"t", "events", "error", "first", "last", "name"}
        self.clock = time.time
        self.now = lambda: ical.berlin(ical.utc_now())        # German time, naive

    def settings(self):
        return self.app.einstellungen.alle()

    def blocked(self, s=None):
        s = s or self.settings()
        if not s.get("kalender_an"):
            return "Der Kalender ist aus (Einstellungen → kalender)."
        if not parse_sources(s.get("kalender_quellen"))[0]:
            return "Noch keine Kalender-Adresse eingetragen (Einstellungen → kalender → iCal-Adressen)."
        return ""

    # ---------------------------------------------------------------- reading the feeds
    def fetch(self, url, s):
        """The text of one feed. Raises KalenderFehler with a message that never contains the address."""
        if netz.ist_internet(url):
            if s.get("strikt_lokal"):
                raise KalenderFehler("Strikt lokal ist an, der Kalender liegt im Internet.")
            if not url.lower().startswith("https://"):
                raise KalenderFehler("ins Internet nur verschlüsselt (Adresse mit https://).")
        erlaubt = (netz.PC, netz.NETZ) if s.get("strikt_lokal") else (netz.PC, netz.NETZ, netz.INTERNET)
        try:
            status, kopf, daten = netz.anfrage(url, erlaubt=erlaubt, zeit=TIMEOUT_S, grenze=MAX_BYTES,
                                               kopf={"Accept": "text/calendar, text/plain;q=0.5, */*;q=0.1"})
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (401, 403, 404, 410):
                raise KalenderFehler("Fehler %d. Ist die Adresse noch gültig?" % e.code)
            raise KalenderFehler("Fehler %d." % e.code)
        except netz.Umleitung:
            raise KalenderFehler("Der Kalender leitet auf eine andere Adresse um; Jarvis folgt Umleitungen nicht. "
                                 "Kopiere die Adresse neu aus dem Kalender.")
        except netz.ZuGross:
            raise KalenderFehler("Der Kalender ist größer als 5 MB.")
        except netz.ZielGesperrt:
            raise KalenderFehler("Adresse nicht gefunden oder nicht erlaubt.")
        except (OSError, ValueError, netz.NetzFehler):
            raise KalenderFehler("nicht erreichbar.")
        if status != 200:
            raise KalenderFehler("Fehler %d." % status)
        return daten.decode("utf-8-sig", "replace")

    def _load_one(self, name, url, s):
        text = self.fetch(url, s)
        try:
            cal = ical.parse(text)
        except ical.IcalFehler:
            raise KalenderFehler("Die Adresse liefert keine Kalender-Datei (.ics).")
        singles = sorted(e.start if not isinstance(e.start, datetime.datetime) else e.start.date()
                         for e in cal["events"] if not (e.rule or e.rdates))
        return {"t": self.clock(), "events": cal["events"], "error": "", "name": cal["name"],
                "first": singles[0] if singles else None, "last": singles[-1] if len(singles) >= 3 else None}

    def refresh(self, force=False):
        """Loads what is older than CACHE_S (all with force). Keeps the last good state when a feed fails."""
        s = self.settings()
        sources = parse_sources(s.get("kalender_quellen"))[0]
        with self.lock:
            for key in [k for k in self.cache if k not in sources]:
                del self.cache[key]               # removed or changed address: forget it
        if self.blocked(s):
            return
        for name, url in sources:
            old = self.cache.get((name, url))
            if old and not force and self.clock() - old["t"] < CACHE_S:
                continue
            try:
                new = self._load_one(name, url, s)
            except KalenderFehler as e:
                new = dict(old or {"events": [], "first": None, "last": None, "name": "", "good": None},
                           t=self.clock(), error="Quelle %s: %s" % (name, e))
                if not old or old.get("error") != new["error"]:          # once per new problem, not every 10 min
                    protokoll.fehler("Kalender: " + new["error"], terminal=False)
            else:
                new["good"] = new["t"]
            with self.lock:
                self.cache[(name, url)] = new

    def appointments(self, start, end, search=""):
        """Occurrences in [start, end) of all sources (German time). -> dict with list, errors and state."""
        self.refresh()
        s = self.settings()
        sources = parse_sources(s.get("kalender_quellen"))[0]
        with self.lock:
            states = [(name, self.cache.get((name, url))) for name, url in sources]
        found, errors, good, firsts, lasts = [], [], [], [], []
        for index, (name, st) in enumerate(states):
            if not st:
                continue
            if st.get("error"):
                errors.append(st["error"])
            if st.get("good"):
                good.append(st["good"])
                if st.get("first"):
                    firsts.append(st["first"])
                if st.get("last"):
                    lasts.append(st["last"])
            for occ in ical.occurrences(st["events"], start, end):
                e = occ["event"]
                sub = e.categories[0] if e.categories else ""
                found.append({"titel": e.title, "ort": e.place, "notiz": e.text, "start": occ["start"],
                              "ende": occ["end"], "ganztag": occ["allday"], "quelle": name, "unterkalender": sub,
                              "farbe": index, "wiederholt": occ["repeats"],
                              "ungerechnet": e.repeats_unexpanded})
        q = str(search or "").strip().lower()
        if q:
            words = q.split()
            found = [x for x in found
                     if all(w in " ".join((x["titel"], x["ort"], x["notiz"], x["unterkalender"], x["quelle"])).lower()
                            for w in words)]
        found.sort(key=lambda x: (ical._sort_key(x["start"]), not x["ganztag"], x["titel"].lower()))
        return {"termine": found, "fehler": errors, "quellen": [n for n, _ in sources],
                "stand": min(good) if good else None, "geladen": bool(good),
                "ab": min(firsts) if firsts else None, "bis": max(lasts) if lasts else None}

    # ---------------------------------------------------------------- for the routes
    def overview(self, day=None, days=None, force=False):
        s = self.settings()
        why = self.blocked(s)
        now = self.now()
        days = max(1, min(60, int(days or s.get("kalender_tage") or 14)))
        out = {"ok": True, "an": bool(s.get("kalender_an")), "hinweis": why, "jetzt": now.isoformat(timespec="minutes"),
               "heute": now.date().isoformat(), "tage": days, "termine": [], "fehler": [], "quellen": []}
        if why:
            return out
        if force:
            self.refresh(force=True)
        start_day = day or now.date()
        start = datetime.datetime.combine(start_day, datetime.time())
        r = self.appointments(start, start + datetime.timedelta(days=days))
        out["termine"] = [{"titel": _cut(x["titel"], 120), "ort": _cut(x["ort"], 80), "ganztag": x["ganztag"],
                           "start": x["start"].isoformat() if x["ganztag"] else x["start"].isoformat(timespec="minutes"),
                           "ende": x["ende"].isoformat() if x["ganztag"] else x["ende"].isoformat(timespec="minutes"),
                           "quelle": x["quelle"], "unterkalender": _cut(x["unterkalender"], 40), "farbe": x["farbe"],
                           "wiederholt": x["wiederholt"]} for x in r["termine"][:300]]
        out["fehler"], out["quellen"] = r["fehler"], r["quellen"]
        out["vor_s"] = int(self.clock() - r["stand"]) if r["stand"] else None
        return out

    def check_text(self):
        """What „Neu laden“ reports: connected and how many appointments, or what went wrong."""
        s = self.settings()
        why = self.blocked(s)
        if why:
            return False, why
        self.refresh(force=True)
        now = self.now()
        start = datetime.datetime.combine(now.date(), datetime.time())
        r = self.appointments(start, start + datetime.timedelta(days=30))
        n = len(r["termine"])
        if not r["geladen"]:
            return False, " · ".join(r["fehler"]) or "Nicht verbunden."
        text = "Verbunden, %d %s in den nächsten 30 Tagen" % (n, "Termin" if n == 1 else "Termine")
        if len(r["quellen"]) > 1:
            text += " (%d Kalender)" % len(r["quellen"])
        text += "."
        if r["bis"]:
            text += " Der Kalender reicht bis %s." % r["bis"].strftime("%d.%m.%Y")
        if r["fehler"]:
            text += " " + " · ".join(r["fehler"])
        return True, text

    def run(self):
        """Background loop: keeps the feeds fresh while the calendar is on."""
        while True:
            time.sleep(TICK_S)
            try:
                if not self.blocked():
                    self.refresh()
            except Exception as e:
                protokoll.fehler("Kalender, Hintergrund: %s" % type(e).__name__)


# ------------------------------------------------------------------ the tool for the brain
def answer(k, von="", tage="", suche=""):
    """The text the brain gets. k: the Kalender service."""
    s = k.settings()
    why = k.blocked(s)
    if why:
        raise KalenderFehler(why)
    now = k.now()
    today = now.date()
    day, preset = day_from(von, today)
    search = str(suche or "").strip()[:60]
    if str(tage or "").strip():
        try:
            days = int(float(str(tage).replace(",", ".")))
        except ValueError:
            raise KalenderFehler("„tage“ muss eine Zahl sein.")
    elif preset:
        days = preset
    elif search:
        days = 60
    elif str(von or "").strip():
        days = 1
    else:
        days = int(s.get("kalender_tage") or 14)
    days = max(1, min(60, days))
    start = datetime.datetime.combine(day, datetime.time())          # the whole day, also what already began
    end = start + datetime.timedelta(days=days)
    r = k.appointments(start, end, search)
    if not r["geladen"]:
        raise KalenderFehler("Der Kalender ist gerade nicht erreichbar (%s). Ich weiß deshalb nicht, welche Termine "
                             "anstehen." % ("; ".join(r["fehler"]) or "noch nicht geladen"))
    span = day_name(day, today) if days == 1 else "%s bis %s" % (day_name(day, today),
                                                                 day_name(end.date() - datetime.timedelta(days=1), today))
    head = "Termine %s%s" % (span, (" mit „%s“" % search) if search else "")
    lines = []
    several = len(r["quellen"]) > 1
    current = None
    for x in r["termine"][:SHOW_MAX]:
        d = x["start"] if x["ganztag"] else x["start"].date()
        if x["ganztag"] and d < day:
            d = day
        if days > 1 and d != current:
            lines.append("%s:" % day_name(d, today))
            current = d
        if x["ganztag"]:
            last = x["ende"] - datetime.timedelta(days=1)
            when = "ganztägig" + (" bis %s" % day_name(last) if last > x["start"] else "")
        elif x["ende"] > x["start"]:
            when = "%s–%s" % (_clock(x["start"]), _clock(x["ende"]))
            if x["ende"].date() != x["start"].date():
                when = "%s bis %s %s" % (_clock(x["start"]), day_name(x["ende"].date()), _clock(x["ende"]))
        else:
            when = _clock(x["start"])
        if not x["ganztag"] and x["start"].date() < d:
            when = "läuft seit %s, %s" % (day_name(x["start"].date()), when)
        line = "- %s %s" % (when, x["titel"])
        extra = []
        if x["ort"]:
            extra.append("Ort: " + _cut(x["ort"], 100))
        if several or x["unterkalender"]:
            extra.append("Kalender: " + " / ".join(v for v in (x["quelle"] if several else "", x["unterkalender"]) if v))
        if x["ungerechnet"]:
            extra.append("wiederholt sich (Regel nicht ausgerechnet, nur der erste Termin)")
        if x["notiz"]:
            extra.append("Notiz: " + _cut(x["notiz"]))
        if extra:
            line += " (" + "; ".join(extra) + ")"
        lines.append(line)
    if len(r["termine"]) > SHOW_MAX:
        lines.append("… und %d weitere." % (len(r["termine"]) - SHOW_MAX))
    if not r["termine"]:
        text = "%s: keine Termine." % head
    else:
        text = head + ":\n" + "\n".join(lines)
    notes = []
    if r["bis"] and day > r["bis"]:
        notes.append("Der Kalender-Feed enthält Termine nur bis etwa %s. Für später kann ich nichts sicher sagen."
                     % r["bis"].strftime("%d.%m.%Y"))
    if r["ab"] and end.date() <= r["ab"]:
        notes.append("Der Kalender-Feed beginnt erst am %s." % r["ab"].strftime("%d.%m.%Y"))
    if r["fehler"]:
        notes.append("Nicht erreichbar, diese Termine fehlen: " + "; ".join(r["fehler"]))
    if notes:
        text += "\nHinweis: " + " ".join(notes)
    return text


def _verfuegbar(ktx):
    s = ktx.s
    return bool(s.get("kalender_an") and (not ktx.cloud or s.get("kalender_cloud")) and NAME in ktx.app.dienste)


def _w_termine(ktx, a):
    try:
        return answer(ktx.app.dienste[NAME], a.get("von"), a.get("tage"), a.get("suche"))
    except KalenderFehler as e:
        raise WerkzeugFehler(str(e))


def einrichten(app):
    k = Kalender(app)
    app.dienste[NAME] = k

    def day_of(raw):
        raw = str(raw or "").strip()
        if not raw:
            return None
        try:
            return datetime.date.fromisoformat(raw)
        except ValueError:
            raise JarvisFehler(400, "„von“ muss ein Datum wie 2026-12-24 sein.")

    def days_of(raw):
        raw = str(raw or "").strip()
        return int(raw) if raw.isdigit() else None

    def termine(a):
        return k.overview(day_of(a.query.get("von")), days_of(a.query.get("tage")))

    def neu_laden(a):
        d = a.daten if isinstance(a.daten, dict) else {}
        ok, text = k.check_text()
        out = k.overview(day_of(d.get("von")), days_of(d.get("tage")))
        out.update({"verbunden": ok, "text": text})
        return out

    base = "/api/plugin/kalender/"
    app.route("GET", base + "termine", termine)
    app.route("POST", base + "neu_laden", neu_laden)
    if "termine" not in REGISTER:
        registrieren(Werkzeug(
            "termine", "Für JEDE Frage nach Terminen, Kalender, „was steht an“, „hab ich morgen Zeit“, „wann ist der "
            "Termin mit …“. Liest den Kalender des Nutzers (nur lesen, eintragen geht nicht). Ohne Treffer: sag ehrlich, "
            "dass nichts eingetragen ist, rate nie.",
            {"von": "leer = heute; morgen, übermorgen, ein Wochentag, wochenende, nächste woche oder ein Datum wie 24.12.",
             "tage": "wie viele Tage ab „von“ (1 bis 60), leer = passend zur Frage",
             "suche": "optional: Name, Stichwort oder Ort, z. B. Daniel"},
            _w_termine, "lesen", fremd=True, nur_lokal=True, verfuegbar=_verfuegbar))
    app.hintergrund.append(k.run)
