# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Which chat message is worth thinking about (setting "denken" = auto)?

A small model is fast and good enough for talk and plain facts, but unreliable at arithmetic, prices, code and weighing
a plan without thinking first (werkzeuge/widerspruch_bericht.md). This is a plain word list for exactly those four
cases. It errs on the side of thinking: a wrong "yes" costs a few seconds, a wrong "no" a wrong answer.
"""
import re

_MONATE = "januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember"
# Clock times and dates are digits without anything to calculate.
ZEIT_DATUM = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*uhr(?:\s+\d{1,2}\b)?|\b\d{1,2}:\d{2}\b|\b\d{1,2}\.\s?\d{1,2}\.(?:\d{2,4}\b)?"
    r"|\b\d{1,2}\.\s*(?:%s)(?:\s+\d{4})?" % _MONATE, re.I)
_ZAHLWORT = (r"(?:eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|hundert|tausend|"
             r"\w+(?:zehn|zig|ßig|hundert|tausend))")

MUSTER = [
    ("Rechnen", (
        r"(?<![a-zäöüß\d])\d",                      # any number, but not names like "A4" or "S21"
        r"%|prozent|rechne|rechnung|\bsumme\b|durchschnitt|wurzel aus|geteilt durch|\bhälfte\b",
        r"\bwie\s?viel(?!\s*uhr)",
        r"\b%s\s+(?:mal|plus|minus)\s+%s\b" % (_ZAHLWORT, _ZAHLWORT),     # "sag mal" is no multiplication
    )),
    ("Geld", (
        r"€|\beuros?\b|\beur\b|\bcent\b|preis|kalkul|\bmwst\b|mehrwertsteuer|umsatz|\bsteuer(?:n|satz)?\b",
        r"\bnetto|\bbrutto|\bgewinn|verlust|\bmarge|rohertrag|wareneinsatz|deckungsbeitrag|kosten\b|\bkostet\b",
        r"budget|rabatt|gehalt\b|stundenlohn|\bmiete\b|\bpacht\b|\bzins",
    )),
    ("Code", (
        r"```|\bdef \w+\s*\(|\bclass \w+\s*[(:{]|\bimport \w+|\breturn\b|\bfor \w+ in\b|\bfunction\b|=>",
        r"\w+\(\)|\bprint\(|\w+\.\w+\(|\bselect\b.+\bfrom\b|traceback|exception\b|syntax",
        r"\bcode\b|quellcode|programmcode|skript|\bscript\b|\bfunktion\b|\bbugs?\b|debugg|\bschleife\b",
        r"\bpython\b|javascript|typescript|\bsql\b|\bregex\b|\bnpm\b|\bgit\b|datenbank|deploy|ungetestet",
    )),
    ("Entscheidung", (
        r"\bsoll(?:te)?\s+(?:ich|man|wir)\b|\bsollen\s+wir\b|\blohn(?:t|en)\b|rentier",
        r"plan\b|pläne\b|\bplanen?\b|\bplan(?:st|t)\b|geplant|\binvest|kredit(?!karte)|darlehen|finanzier|leasing",
        r"entscheid|überleg|(?:gute|schlechte|starke) idee|starker plan|was hältst du|was würdest du|oder lieber",
        r"risik|riskant|strategie|kündig|\bvertrag\b|unterschreib|empfiehl|empfehl|abraten",
        r"\bich\b.{0,40}\btrotzdem\b",
    )),
]
_REGELN = [(name, re.compile("|".join(teile), re.I)) for name, teile in MUSTER]


def anlass(text):
    """Name of the first reason to think about this message, "" if there is none."""
    t = ZEIT_DATUM.sub(" ", text or "")
    return next((name for name, rx in _REGELN if rx.search(t)), "")
