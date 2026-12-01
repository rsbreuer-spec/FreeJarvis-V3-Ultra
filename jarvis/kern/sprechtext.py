# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Makes German text speakable for a local voice (Piper): no markdown or links, dates, times and units written out,
a few names spelled the way they sound.

Ported and trimmed from rsbreuer-spec's own TTS server (jarvis-local/piper-server.py).
"""
import re

PRONOUNCE = {"Vaihingen": "Faihingen", "RBE": "Er Be E"}

_ONES = ("null", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
         "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn")
_TENS = ("", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig")
_MONTHS = ("", "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember")
_ORDINALS = {1: "erst", 3: "dritt", 7: "siebt", 8: "acht"}
# after these words a date stands in the dative ("am neunundzwanzigsten Juli")
_DATIVE = {"am", "vom", "zum", "beim", "seit", "bis", "ab", "nach", "vor", "zwischen", "dem", "den"}
# after these words "2.9.17" is certainly not a date
_NOT_A_DATE = {"v", "ver", "version", "release", "build", "nr", "nummer"}

# order matters: km/h before km, otherwise "/h" is left over
_UNITS = tuple((re.compile(p), r) for p, r in (
    (r"°\s*C\b", " Grad Celsius"),
    (r"°\s*F\b", " Grad Fahrenheit"),
    (r"(\d)\s*°(?!\s*[CF])", r"\1 Grad"),
    (r"\bkm/h\b", "Kilometer pro Stunde"),
    (r"\bm/s\b", "Meter pro Sekunde"),
    (r"\bl/m²", "Liter pro Quadratmeter"),
    (r"\bhPa\b", "Hektopascal"),
    (r"(\d)\s*%", r"\1 Prozent"),
    (r"(\d)\s*€", r"\1 Euro"),
    (r"(\d)\s*km\b", r"\1 Kilometer"),
    (r"(\d)\s*cm\b", r"\1 Zentimeter"),
    (r"(\d)\s*mm\b", r"\1 Millimeter"),
    (r"(\d)\s*kg\b", r"\1 Kilogramm"),
))


def _number(n):
    """0-999999 as a German word; a trailing one stays "ein" ("ein Uhr", "einundzwanzig")."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, one = divmod(n, 10)
        return _TENS[tens] if not one else _ONES[one] + "und" + _TENS[tens]
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        return _ONES[hundreds] + "hundert" + (_number(rest) if rest else "")
    if n < 1000000:
        thousands, rest = divmod(n, 1000)
        return _number(thousands) + "tausend" + (_number(rest) if rest else "")
    return str(n)


def _counted(n):
    word = _number(n)
    return word + "s" if word.endswith("ein") else word


def _year(n):
    if 1100 <= n < 2000:                      # spoken in hundreds: "neunzehnhundertneunundneunzig"
        hundreds, rest = divmod(n, 100)
        return _number(hundreds) + "hundert" + (_counted(rest) if rest else "")
    return _counted(n)


def _day(n, text, pos):
    stem = _ORDINALS.get(n) or (_ONES[n] + "t" if n < 20 else _number(n) + "st")
    return stem + ("en" if _word_before(text, pos) in _DATIVE else "e")


def _word_before(text, pos):
    parts = text[:pos].rstrip().rsplit(None, 1)
    return parts[-1].lower().strip(",;:.") if parts else ""


def _dates(text):
    def numeric(m):
        day, month, year = int(m.group(1)), int(m.group(2)), m.group(3)
        # "Version 2.9.17" looks exactly like day.month.year
        if not (1 <= day <= 31 and 1 <= month <= 12) or _word_before(m.string, m.start()) in _NOT_A_DATE:
            return m.group(0)
        spoken = _day(day, m.string, m.start()) + " " + _MONTHS[month]
        if not year:
            # "Treffen am 3.5." ends a sentence: keep the full stop
            return spoken + ("." if not m.string[m.end():].strip() else "")
        return spoken + " " + _year(int(year) + (2000 if len(year) == 2 else 0))

    # 29.07.2026, 29.7.26, 29.07. - the lookahead keeps four part version numbers (1.2.3.4) out
    text = re.sub(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?(?!\.?\d)", numeric, text)
    # 29. Juli
    text = re.sub(r"\b(\d{1,2})\.\s+(" + "|".join(_MONTHS[1:]) + r")\b",
                  lambda m: (_day(int(m.group(1)), m.string, m.start()) + " " + m.group(2))
                  if 1 <= int(m.group(1)) <= 31 else m.group(0), text)

    def clock(m):
        hour, minute = int(m.group(1)), int(m.group(2))
        if hour > 24 or minute > 59:
            return m.group(0)
        return _number(hour) + " Uhr" + (" " + _counted(minute) if minute else "")

    # 14:30 (Uhr) -> "vierzehn Uhr dreißig"
    return re.sub(r"(?<![\d:])(\d{1,2}):(\d{2})(?![\d:])(\s*Uhr\b)?", clock, text)


def ohne_zeichen(text):
    """Only what no voice should read out goes: thinking, code blocks, markdown, link addresses, emoji."""
    t = str(text or "")
    t = re.sub(r"<think>[\s\S]*?</think>|```[\s\S]*?```", " ", t, flags=re.I)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", t)
    t = re.sub(r"https?://\S+", "Link", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"[*_`#>|]+", " ", t)
    t = re.sub(u"[\U0001F000-\U0001FAFF☀-➿️]+", " ", t)          # emoji are read out by name otherwise
    return re.sub(r"\s+", " ", t).strip()


def sprechtext(text):
    """The text the way it should be heard. May be empty (e.g. only a code block)."""
    t = ohne_zeichen(text)
    for pattern, spoken in _UNITS:
        t = pattern.sub(spoken, t)
    t = _dates(t)
    for written, spoken in PRONOUNCE.items():
        t = re.sub(r"\b%s\b" % re.escape(written), spoken, t)
    return re.sub(r"\s+", " ", t).strip()
