# Kalender plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""A small iCalendar reader (RFC 5545), standard library only. It reads, it never writes.

What it understands:
- line unfolding, escaping, parameters (also quoted ones with ":" or ";")
- VEVENT with SUMMARY, DTSTART, DTEND or DURATION, LOCATION, DESCRIPTION, CATEGORIES, STATUS (CANCELLED is skipped),
  all-day events (VALUE=DATE), UTC times, times with TZID and floating times
- time zones: the VTIMEZONE blocks of the file (STANDARD/DAYLIGHT with a yearly RRULE or RDATE), otherwise zoneinfo
  if Python has the data, otherwise the EU rule for the usual European zones (Windows ships no zone data, see
  jarvis/module/kosten.berlin). Everything comes out in German time (Europe/Berlin), as naive datetimes.
- repeating events: RRULE with FREQ DAILY/WEEKLY/MONTHLY/YEARLY, INTERVAL, COUNT, UNTIL, BYDAY (also 1MO, -1FR),
  BYMONTHDAY, BYMONTH, BYSETPOS, WKST; RDATE, EXDATE and changed single events (RECURRENCE-ID).
  A rule beyond that (e.g. HOURLY, BYWEEKNO, BYYEARDAY) is not expanded: the event shows up once, marked
  "wiederholt sich", instead of being calculated wrong.
"""
import datetime
import re

MAX_EVENTS = 20000
MAX_ITERATIONS = 100000            # periods walked through for one rule (daily since 1750 would be about this)
DAY = datetime.timedelta(days=1)
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
KNOWN_PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}

# The usual European zones and their standard offset in hours. All follow the EU rule: summer time from the last
# Sunday of March to the last Sunday of October, switching at 01:00 UTC.
EU_ZONES = {
    "europe/berlin": 1, "europe/vienna": 1, "europe/zurich": 1, "europe/paris": 1, "europe/amsterdam": 1,
    "europe/brussels": 1, "europe/luxembourg": 1, "europe/rome": 1, "europe/madrid": 1, "europe/prague": 1,
    "europe/warsaw": 1, "europe/copenhagen": 1, "europe/stockholm": 1, "europe/oslo": 1, "europe/budapest": 1,
    "europe/bratislava": 1, "europe/ljubljana": 1, "europe/zagreb": 1, "europe/belgrade": 1, "europe/monaco": 1,
    "europe/vaduz": 1, "europe/busingen": 1, "cet": 1, "mez": 1,
    "w. europe standard time": 1, "central europe standard time": 1, "romance standard time": 1,
    "central european standard time": 1, "mitteleuropäische zeit": 1,
    "europe/london": 0, "europe/dublin": 0, "europe/lisbon": 0, "gmt standard time": 0, "wet": 0,
    "europe/helsinki": 2, "europe/athens": 2, "europe/kyiv": 2, "europe/kiev": 2, "europe/bucharest": 2,
    "europe/sofia": 2, "europe/riga": 2, "europe/tallinn": 2, "europe/vilnius": 2, "fle standard time": 2,
    "gtb standard time": 2, "eet": 2,
}


class IcalFehler(Exception):
    pass


# ------------------------------------------------------------------ German time
def _last_sunday(year, month, hour=1):
    end = datetime.datetime(year, month, 31, hour)
    return end - datetime.timedelta(days=(end.weekday() + 1) % 7)


def eu_summer(utc):
    """True if the EU summer time applies at this naive UTC time."""
    return _last_sunday(utc.year, 3) <= utc < _last_sunday(utc.year, 10)


def berlin(utc):
    """German time for a naive UTC time (the rule of jarvis/module/kosten.berlin)."""
    return utc + datetime.timedelta(hours=2 if eu_summer(utc) else 1)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------ zones
class Zone(object):
    """Turns a wall clock time of this zone into UTC (both naive)."""
    name = "?"

    def offset(self, utc):
        raise NotImplementedError

    def to_utc(self, wall):
        # Try the offsets that are valid around this time; the first one that maps back is right. In the gap of the
        # spring change no offset maps back: then the time is read with the offset before the change (RFC 5545).
        tries = []
        for probe in (wall - DAY, wall, wall + DAY):
            o = self.offset(probe)
            if o not in tries:
                tries.append(o)
        for o in sorted(tries, reverse=True):
            u = wall - o
            if self.offset(u) == o:
                return u
        return wall - self.offset(wall - DAY)


class Utc(Zone):
    name = "UTC"

    def offset(self, utc):
        return datetime.timedelta(0)

    def to_utc(self, wall):
        return wall


class EuZone(Zone):
    def __init__(self, name, hours):
        self.name, self.base = name, datetime.timedelta(hours=hours)

    def offset(self, utc):
        return self.base + (datetime.timedelta(hours=1) if eu_summer(utc) else datetime.timedelta(0))


class PyZone(Zone):
    """A zone from Python's zoneinfo (only where the data exists, e.g. Linux or Docker)."""
    def __init__(self, name, info):
        self.name, self.info = name, info

    def offset(self, utc):
        return utc.replace(tzinfo=datetime.timezone.utc).astimezone(self.info).utcoffset()


class FileZone(Zone):
    """A VTIMEZONE of the file: a list of changes (onset as wall time before the change, offset after)."""
    def __init__(self, name, observances):
        self.name, self.observances = name, observances      # [(dtstart_wall, offset_from, offset_to, rule, rdates)]
        self._cache = {}

    def _changes(self, year):
        if year not in self._cache:
            out = []
            for start, o_from, o_to, rule, rdates in self.observances:
                onsets = [d for d in rdates if d.year == year]
                if start.year == year:
                    onsets.append(start)
                if rule and start.year <= year:
                    for occ in _expand(rule, start, datetime.datetime(year, 1, 1), datetime.datetime(year + 1, 1, 1)):
                        if occ.year == year:
                            onsets.append(occ)
                for d in onsets:
                    if d >= start:
                        out.append((d - o_from, o_to))          # the change as UTC time
            self._cache[year] = sorted(set(out))
            if len(self._cache) > 50:
                self._cache.pop(next(iter(self._cache)))
        return self._cache[year]

    def offset(self, utc):
        best = None
        for year in (utc.year - 1, utc.year):
            for when, o in self._changes(year):
                if when <= utc:
                    best = o
        if best is None:                    # before every known change: the offset before the first one
            first = min(self.observances, key=lambda x: x[0])
            return first[1]
        return best


def zone_for(tzid, file_zones):
    """The zone of a TZID: from the file, from zoneinfo, the EU rule, or None (unknown, read as German time)."""
    tzid = (tzid or "").strip().strip('"')
    if tzid in file_zones:
        return file_zones[tzid]
    name = tzid.lstrip("/")
    low = name.lower()
    if low in ("utc", "gmt", "etc/utc", "etc/gmt", "z"):
        return Utc()
    try:
        import zoneinfo
        return PyZone(name, zoneinfo.ZoneInfo(name))
    except Exception:
        pass
    if low in EU_ZONES:
        return EuZone(name, EU_ZONES[low])
    for key, hours in EU_ZONES.items():          # e.g. "/freeassociation.sourceforge.net/Europe/Berlin"
        if "/" in key and low.endswith(key):
            return EuZone(name, hours)
    return None


BERLIN = EuZone("Europe/Berlin", 1)


# ------------------------------------------------------------------ lines and values
def unfold(text):
    """RFC 5545 3.1: a line break followed by a space or a tab continues the line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", text).split("\n")


def split_line(line):
    """'DTSTART;TZID="Europe/Berlin":20261201T100000' -> ('DTSTART', {'TZID': 'Europe/Berlin'}, '20261201T100000')."""
    name_end = len(line)
    for i, ch in enumerate(line):
        if ch in ";:":
            name_end = i
            break
    name = line[:name_end].strip().upper()
    params, i, quoted = {}, name_end, False
    if i >= len(line):
        return name, params, ""
    if line[i] == ":":
        return name, params, line[i + 1:]
    start = i + 1
    i += 1
    while i < len(line):
        ch = line[i]
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in ";:":
            part = line[start:i]
            if "=" in part:
                k, v = part.split("=", 1)
                params[k.strip().upper()] = v.strip().strip('"')
            if ch == ":":
                return name, params, line[i + 1:]
            start = i + 1
        i += 1
    return name, params, ""


def unescape(value):
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def split_list(value):
    """A comma separated text list, escaped commas stay."""
    parts, cur, i = [], [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            cur.append(value[i:i + 2])
            i += 2
            continue
        if ch == ",":
            parts.append(unescape("".join(cur)).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append(unescape("".join(cur)).strip())
    return [p for p in parts if p]


_DT = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$")


def parse_time(value, params=None):
    """-> (date) for all-day values, (datetime, 'utc'|'wall') for times. Raises IcalFehler."""
    m = _DT.match((value or "").strip().upper())
    if not m:
        raise IcalFehler("Zeit unlesbar")
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        if m.group(4) is None or (params or {}).get("VALUE", "").upper() == "DATE":
            return datetime.date(y, mo, d), None
        sec = min(59, int(m.group(6) or 0))
        return datetime.datetime(y, mo, d, int(m.group(4)), int(m.group(5)), sec), ("utc" if m.group(7) else "wall")
    except ValueError:
        raise IcalFehler("Zeit unlesbar")


_DUR = re.compile(r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_duration(value):
    m = _DUR.match((value or "").strip().upper())
    if not m or value.strip().upper() in ("P", "PT", "+P", "-P"):
        raise IcalFehler("Dauer unlesbar")
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    out = datetime.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return -out if m.group(1) == "-" else out


def parse_offset(value):
    m = re.match(r"^([+-])(\d{2})(\d{2})(\d{2})?$", (value or "").strip())
    if not m:
        raise IcalFehler("Zeitversatz unlesbar")
    out = datetime.timedelta(hours=int(m.group(2)), minutes=int(m.group(3)), seconds=int(m.group(4) or 0))
    return -out if m.group(1) == "-" else out


def parse_rule(value):
    """'FREQ=WEEKLY;BYDAY=MO,WE' -> dict. Unknown parts stay in the dict (then the rule is not expanded)."""
    rule = {}
    for part in (value or "").strip().split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        rule[k.strip().upper()] = v.strip().upper()
    return rule


# ------------------------------------------------------------------ the rule
def _byday(values):
    """'1MO,-1FR,TU' -> [(1, 0), (-1, 4), (0, 1)]."""
    out = []
    for v in values.split(","):
        m = re.match(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$", v.strip())
        if not m:
            raise IcalFehler("BYDAY unlesbar")
        out.append((int(m.group(1) or 0), WEEKDAYS.index(m.group(2))))
    return out


def _ints(values, low, high):
    out = []
    for v in values.split(","):
        n = int(v)
        if n == 0 or not (low <= abs(n) <= high):
            raise IcalFehler("Zahl außerhalb des Bereichs")
        out.append(n)
    return out


def rule_supported(rule):
    if rule.get("FREQ") not in FREQS or set(rule) - KNOWN_PARTS:
        return False
    try:
        _compile(rule)
    except (IcalFehler, ValueError):
        return False
    return True


def _compile(rule):
    c = {"freq": rule["FREQ"], "interval": max(1, int(rule.get("INTERVAL") or 1)),
         "count": int(rule["COUNT"]) if rule.get("COUNT") else None,
         "byday": _byday(rule["BYDAY"]) if rule.get("BYDAY") else None,
         "bymonthday": _ints(rule["BYMONTHDAY"], 1, 31) if rule.get("BYMONTHDAY") else None,
         "bymonth": _ints(rule["BYMONTH"], 1, 12) if rule.get("BYMONTH") else None,
         "bysetpos": _ints(rule["BYSETPOS"], 1, 366) if rule.get("BYSETPOS") else None,
         "wkst": WEEKDAYS.index(rule["WKST"]) if rule.get("WKST") in WEEKDAYS else 0}
    if c["bymonth"] and any(n < 0 for n in c["bymonth"]):
        raise IcalFehler("BYMONTH negativ")
    if c["byday"] and c["freq"] in ("DAILY", "WEEKLY") and any(n for n, _ in c["byday"]):
        raise IcalFehler("BYDAY mit Zahl nur bei MONTHLY/YEARLY")
    if c["byday"] and c["freq"] == "YEARLY" and c["bymonth"] is None and any(n for n, _ in c["byday"]) \
            and c["bymonthday"]:
        raise IcalFehler("zu verschachtelt")
    limit = 5 if c["freq"] == "MONTHLY" or c["bymonth"] else 53
    if c["byday"] and any(abs(n) > limit for n, _ in c["byday"]):
        raise IcalFehler("BYDAY-Zahl zu groß")
    if c["count"] is not None and c["count"] < 1:
        raise IcalFehler("COUNT")
    return c


def _days_in_month(y, m):
    return ((datetime.date(y + (m == 12), m % 12 + 1, 1)) - datetime.date(y, m, 1)).days


def _month_days(c, y, m, start):
    """The candidate days of one month for MONTHLY (and YEARLY with months)."""
    n = _days_in_month(y, m)
    days = None
    if c["bymonthday"]:
        days = {(d if d > 0 else n + d + 1) for d in c["bymonthday"]}
        days = {d for d in days if 1 <= d <= n}
    if c["byday"]:
        wd = set()
        for nth, w in c["byday"]:
            all_w = [d for d in range(1, n + 1) if datetime.date(y, m, d).weekday() == w]
            if nth == 0:
                wd.update(all_w)
            elif -len(all_w) <= nth <= len(all_w) and nth != 0:
                wd.add(all_w[nth - 1] if nth > 0 else all_w[nth])
        days = wd if days is None else days & wd
    if days is None:
        days = {start.day} if start.day <= n else set()
    return [datetime.date(y, m, d) for d in sorted(days)]


def _year_days(c, y, start):
    if c["bymonth"]:
        months = sorted(set(c["bymonth"]))
    elif c["byday"] and not c["bymonthday"] and any(nth for nth, _ in c["byday"]):
        # e.g. FREQ=YEARLY;BYDAY=20MO: the n-th weekday of the year
        out = set()
        first, last = datetime.date(y, 1, 1), datetime.date(y, 12, 31)
        for nth, w in c["byday"]:
            all_w = []
            d = first + datetime.timedelta(days=(w - first.weekday()) % 7)
            while d <= last:
                all_w.append(d)
                d += datetime.timedelta(days=7)
            if nth == 0:
                out.update(all_w)
            elif -len(all_w) <= nth <= len(all_w):
                out.add(all_w[nth - 1] if nth > 0 else all_w[nth])
        return sorted(out)
    elif c["byday"] or c["bymonthday"]:
        months = list(range(1, 13))
    else:
        months = [start.month]
    out = []
    for m in months:
        if not c["byday"] and not c["bymonthday"]:
            if start.day <= _days_in_month(y, m):
                out.append(datetime.date(y, m, start.day))
        else:
            out.extend(_month_days(c, y, m, start))
    return out


def _period_days(c, index, start):
    """Candidate days of the index-th period (already multiplied by the interval)."""
    f = c["freq"]
    if f == "DAILY":
        d = start.date() + datetime.timedelta(days=index)
        ok = (not c["bymonth"] or d.month in c["bymonth"]) and \
             (not c["byday"] or d.weekday() in {w for _, w in c["byday"]})
        if ok and c["bymonthday"]:
            n = _days_in_month(d.year, d.month)
            ok = any((x if x > 0 else n + x + 1) == d.day for x in c["bymonthday"])
        return [d] if ok else []
    if f == "WEEKLY":
        first = start.date() - datetime.timedelta(days=(start.weekday() - c["wkst"]) % 7) + datetime.timedelta(weeks=index)
        wanted = {w for _, w in c["byday"]} if c["byday"] else {start.weekday()}
        days = [first + datetime.timedelta(days=i) for i in range(7)]
        return [d for d in days if d.weekday() in wanted and (not c["bymonth"] or d.month in c["bymonth"])]
    if f == "MONTHLY":
        total = start.year * 12 + start.month - 1 + index
        y, m = divmod(total, 12)
        if c["bymonth"] and m + 1 not in c["bymonth"]:
            return []
        return _month_days(c, y, m + 1, start)
    return _year_days(c, start.year + index, start)


def _period_start(c, index, start):
    """Where the index-th period begins (wall time)."""
    f = c["freq"]
    if f == "DAILY":
        return datetime.datetime.combine(start.date() + datetime.timedelta(days=index), datetime.time())
    if f == "WEEKLY":
        first = start.date() - datetime.timedelta(days=(start.weekday() - c["wkst"]) % 7)
        return datetime.datetime.combine(first + datetime.timedelta(weeks=index), datetime.time())
    if f == "MONTHLY":
        y, m = divmod(start.year * 12 + start.month - 1 + index, 12)
        return datetime.datetime(y, m + 1, 1)
    return datetime.datetime(start.year + index, 1, 1)


def _expand(rule, start, window_start, window_end):
    """Occurrence starts (wall time, naive datetime) of a rule from start, as long as they begin before window_end.
    Occurrences before window_start are counted (COUNT) but the caller filters them. rule["_until"] (wall time) is an
    optional end; the UNTIL of events is compared by the caller in UTC."""
    c = _compile(rule)
    until, count, made, t = rule.get("_until"), c["count"], 0, start.time()
    for i in range(MAX_ITERATIONS):
        index = i * c["interval"]
        if _period_start(c, index, start) >= window_end:
            return
        days = _period_days(c, index, start)
        if c["bysetpos"] and days:
            days = sorted({days[p - 1] if p > 0 else days[p] for p in c["bysetpos"] if -len(days) <= p <= len(days)})
        for d in days:
            occ = datetime.datetime.combine(d, t)
            if occ < start:
                continue
            if until is not None and occ > until:
                return
            made += 1
            if (count is not None and made > count) or occ >= window_end:
                return
            yield occ


# ------------------------------------------------------------------ the file
def _components(lines):
    """Nested components as dicts: {'name', 'props': [(name, params, value)], 'subs': [...]}."""
    root = {"name": "ROOT", "props": [], "subs": []}
    stack = [root]
    for line in lines:
        if not line.strip():
            continue
        name, params, value = split_line(line)
        if name == "BEGIN":
            comp = {"name": value.strip().upper(), "props": [], "subs": []}
            stack[-1]["subs"].append(comp)
            stack.append(comp)
        elif name == "END":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1]["props"].append((name, params, value))
    return root


def _first(comp, name):
    for n, p, v in comp["props"]:
        if n == name:
            return p, v
    return None, None


def _zone_from(comp):
    name = (_first(comp, "TZID")[1] or "").strip()
    obs = []
    for sub in comp["subs"]:
        if sub["name"] not in ("STANDARD", "DAYLIGHT"):
            continue
        try:
            start = parse_time(_first(sub, "DTSTART")[1] or "")[0]
            if not isinstance(start, datetime.datetime):
                start = datetime.datetime.combine(start, datetime.time())
            o_from = parse_offset(_first(sub, "TZOFFSETFROM")[1])
            o_to = parse_offset(_first(sub, "TZOFFSETTO")[1])
        except IcalFehler:
            continue
        rule = parse_rule(_first(sub, "RRULE")[1]) if _first(sub, "RRULE")[1] else None
        if rule and not rule_supported({k: v for k, v in rule.items() if k != "UNTIL"}):
            rule = None
        if rule and rule.get("UNTIL"):
            try:
                u = parse_time(rule["UNTIL"])[0]
                rule["_until"] = u if isinstance(u, datetime.datetime) else datetime.datetime.combine(u, datetime.time(23, 59))
                rule["_until"] = rule["_until"] + o_from if rule["UNTIL"].endswith("Z") else rule["_until"]
            except IcalFehler:
                pass
            rule.pop("UNTIL", None)
        rdates = []
        for n, p, v in sub["props"]:
            if n == "RDATE":
                for x in v.split(","):
                    try:
                        r = parse_time(x)[0]
                        rdates.append(r if isinstance(r, datetime.datetime) else datetime.datetime.combine(r, datetime.time()))
                    except IcalFehler:
                        pass
        obs.append((start, o_from, o_to, rule, rdates))
    return (name, FileZone(name, obs)) if name and obs else (None, None)


class Event(object):
    """One VEVENT as read from the file (a series is still one Event)."""
    __slots__ = ("uid", "title", "place", "text", "categories", "start", "end", "duration", "allday", "zone",
                 "rule", "rdates", "exdates", "recurrence_id", "repeats_unexpanded", "calendar", "cancelled")

    def key(self, value):
        """Compare key for EXDATE, RECURRENCE-ID and UNTIL: date for all-day, UTC time otherwise."""
        return _key(value, self.zone, self.allday)


def _key(value, zone, allday):
    if allday:
        return value if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime) else value.date()
    if not isinstance(value, datetime.datetime):
        value = datetime.datetime.combine(value, datetime.time())
    return (zone or BERLIN).to_utc(value) if zone is not False else value


def _time_value(value, params, file_zones):
    """-> (value, zone): date with zone None; datetime wall time with its zone (Utc, a zone, or False = floating)."""
    t, kind = parse_time(value, params)
    if kind is None:
        return t, None
    if kind == "utc":
        return t, Utc()
    tzid = (params or {}).get("TZID")
    if not tzid:
        return t, False                       # floating: the same wall time everywhere, here German time
    return t, zone_for(tzid, file_zones) or BERLIN


def parse(text):
    """Reads a whole file. -> {'name': calendar name, 'events': [Event], 'skipped': n}. Raises IcalFehler if the text
    is no calendar."""
    if "BEGIN:VCALENDAR" not in text[:4096].upper():
        raise IcalFehler("Das ist keine Kalender-Datei (BEGIN:VCALENDAR fehlt).")
    root = _components(unfold(text))
    cals = [c for c in root["subs"] if c["name"] == "VCALENDAR"]
    events, skipped, name = [], 0, ""
    for cal in cals:
        name = name or unescape(_first(cal, "X-WR-CALNAME")[1] or "").strip()
        zones = {}
        for sub in cal["subs"]:
            if sub["name"] == "VTIMEZONE":
                n, z = _zone_from(sub)
                if n:
                    zones[n] = z
        for sub in cal["subs"]:
            if sub["name"] != "VEVENT":
                continue
            if len(events) >= MAX_EVENTS:
                skipped += 1
                continue
            try:
                e = _event(sub, zones)
            except (IcalFehler, ValueError, OverflowError):
                skipped += 1
                continue
            if e is None:
                skipped += 1
                continue
            e.calendar = name
            events.append(e)
    return {"name": name, "events": events, "skipped": skipped}


def _event(comp, zones):
    cancelled = (_first(comp, "STATUS")[1] or "").strip().upper() == "CANCELLED"
    if cancelled and _first(comp, "RECURRENCE-ID")[1] is None:
        return None                     # a cancelled single event; a cancelled occurrence of a series stays as a mark
    p, v = _first(comp, "DTSTART")
    if v is None:
        return None
    e = Event()
    e.cancelled = cancelled
    e.start, e.zone = _time_value(v, p, zones)
    e.allday = e.zone is None
    e.uid = (_first(comp, "UID")[1] or "").strip()
    e.title = unescape(_first(comp, "SUMMARY")[1] or "").strip() or "(ohne Titel)"
    e.place = unescape(_first(comp, "LOCATION")[1] or "").strip()
    e.text = unescape(_first(comp, "DESCRIPTION")[1] or "").strip()
    e.categories = []
    for n, pp, vv in comp["props"]:
        if n == "CATEGORIES":
            e.categories.extend(split_list(vv))
    e.end, e.duration = None, None
    p, v = _first(comp, "DTEND")
    if v is not None:
        end, ez = _time_value(v, p, zones)
        if e.allday:
            e.duration = (end if not isinstance(end, datetime.datetime) else end.date()) - e.start
        else:
            if not isinstance(end, datetime.datetime):
                end = datetime.datetime.combine(end, datetime.time())
            # an end in another zone: the length is what counts
            e.duration = _key(end, ez if ez is not None else e.zone, False) - _key(e.start, e.zone, False) \
                if ez is not False and e.zone is not False else end - e.start
    else:
        p, v = _first(comp, "DURATION")
        if v is not None:
            e.duration = parse_duration(v)
    if e.duration is None or e.duration < datetime.timedelta(0):
        e.duration = DAY if e.allday else datetime.timedelta(0)
    if e.allday and e.duration < DAY:
        e.duration = DAY
    e.rule, e.repeats_unexpanded = None, False
    p, v = _first(comp, "RRULE")
    if v:
        rule = parse_rule(v)
        until = rule.pop("UNTIL", None)
        if rule_supported(rule):
            if until:
                try:
                    u, kind = parse_time(until)
                    if kind is None and not e.allday:      # a date as end of a timed series: the whole day counts
                        u = datetime.datetime.combine(u, datetime.time(23, 59, 59))
                    rule["_until_key"] = _key(u, Utc() if kind == "utc" else e.zone, e.allday)
                except IcalFehler:
                    pass
            e.rule = rule
        else:
            e.repeats_unexpanded = True
    e.rdates, e.exdates = [], set()
    for n, pp, vv in comp["props"]:
        if n not in ("RDATE", "EXDATE") or (pp or {}).get("VALUE", "").upper() == "PERIOD":
            continue
        for x in vv.split(","):
            try:
                t, z = _time_value(x, pp, zones)
            except IcalFehler:
                continue
            if n == "EXDATE":
                e.exdates.add(_key(t, z, e.allday))
            else:
                if e.allday and isinstance(t, datetime.datetime):
                    t = t.date()
                elif not e.allday and not isinstance(t, datetime.datetime):
                    t = datetime.datetime.combine(t, e.start.time())
                # an RDATE in another zone: as wall time of the event's zone
                if not e.allday and z is not e.zone and z is not False and e.zone not in (False, None):
                    u = _key(t, z, False)
                    t = u + e.zone.offset(u)
                e.rdates.append(t)
    p, v = _first(comp, "RECURRENCE-ID")
    e.recurrence_id = None
    if v is not None:
        t, z = _time_value(v, p, zones)
        e.recurrence_id = _key(t, z, e.allday)
    return e


# ------------------------------------------------------------------ occurrences in a window
def _local(value, zone):
    """Wall time of the event -> German time (naive)."""
    if zone is False:
        return value
    return berlin((zone or BERLIN).to_utc(value))


def _series_starts(e, start, end):
    """Starts (wall time of the event; dates for all-day events) of a series that may touch [start, end)."""
    if e.allday:
        w0 = datetime.datetime.combine(start.date() - datetime.timedelta(days=e.duration.days + 1), datetime.time())
        w1 = datetime.datetime.combine(end.date() + DAY, datetime.time())
        base = datetime.datetime.combine(e.start, datetime.time())
    else:
        margin = datetime.timedelta(days=2)                 # zones differ by a few hours at most
        w0, w1, base = start - e.duration - margin, end + margin, e.start
    starts = []
    if e.rule:
        rule = dict(e.rule)
        until_key = rule.pop("_until_key", None)
        for occ in _expand(rule, base, w0, w1):
            s = occ.date() if e.allday else occ
            if until_key is not None and _key(s, e.zone, e.allday) > until_key:
                break
            if occ >= w0:
                starts.append(s)
    for s in [e.start] + e.rdates:                          # DTSTART always counts as the first occurrence
        if s not in starts:
            starts.append(s)
    return starts


def occurrences(events, start, end):
    """All occurrences that overlap [start, end) (German time, naive datetimes), sorted.
    Each one: dict(event=Event, start, end, allday, repeats). For all-day events start/end are dates (end exclusive)."""
    series = {e.uid for e in events if e.recurrence_id is None and e.uid and (e.rule or e.rdates)}
    changed = {}                                            # uid -> {original key: changed Event}
    for e in events:
        if e.recurrence_id is not None and e.uid in series:
            changed.setdefault(e.uid, {})[e.recurrence_id] = e
    out = []
    for e in events:
        if (e.recurrence_id is not None and e.uid in series) or e.cancelled:
            continue                                        # shown through its series / cancelled
        if not (e.rule or e.rdates):
            _add(out, e, e.start, start, end, e.repeats_unexpanded)
            continue
        mine = changed.get(e.uid, {})
        for s in _series_starts(e, start, end):
            k = _key(s, e.zone, e.allday)
            if k not in e.exdates and k not in mine:
                _add(out, e, s, start, end, True)
        for ov in mine.values():                            # changed single events, wherever they were moved to
            if not ov.cancelled and ov.recurrence_id not in e.exdates:
                _add(out, ov, ov.start, start, end, True)
    out.sort(key=lambda x: (_sort_key(x["start"]), x["event"].title.lower()))
    return out


def _sort_key(v):
    return v if isinstance(v, datetime.datetime) else datetime.datetime.combine(v, datetime.time())


def _add(out, e, s, start, end, repeats):
    if e.allday:
        d0 = s if not isinstance(s, datetime.datetime) else s.date()
        d1 = d0 + datetime.timedelta(days=max(1, e.duration.days))
        last = end.date() + (DAY if end.time() > datetime.time() else datetime.timedelta(0))
        if d0 < last and d1 > start.date():
            out.append({"event": e, "start": d0, "end": d1, "allday": True, "repeats": repeats})
        return
    if not isinstance(s, datetime.datetime):
        s = datetime.datetime.combine(s, e.start.time())
    s_local = _local(s, e.zone)
    e_local = _local(s + e.duration, e.zone) if e.duration else s_local
    if s_local < end and (e_local > start or (e_local == s_local and s_local >= start)):
        out.append({"event": e, "start": s_local, "end": e_local, "allday": False, "repeats": repeats})
