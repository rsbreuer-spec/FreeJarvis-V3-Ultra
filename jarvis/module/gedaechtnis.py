# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul gedaechtnis: „Merk dir …“, „Vergiss …“ und was die KI selbst lernt. Bleibt standardmäßig auf dem PC.

Jede Notiz hat ein Thema (1–2 Wörter, z. B. Autokauf, Familie, Technik). Daraus entsteht später das „Gehirn“.

Selbst-Lernen (Einstellung „Lernen“):
  vorschlag    (Standard) Erzählst du etwas Dauerhaftes über dich, schlägt Jarvis eine Notiz vor. Gespeichert wird
               erst, wenn du zustimmst. Schützt auch davor, dass fremder Text (Webseite, Mail) heimlich etwas
               ins Gedächtnis schreibt.
  automatisch  Jarvis speichert sofort und zeigt es an (wie in 2.1).
  aus          Jarvis lernt nichts selbst, nur „Merk dir …“.

Ablage: daten/gedaechtnis.json, höchstens 300 Einträge. Eine Notiz kann ein „gilt bis“ haben (Feld bis, JJJJ-MM-TT):
danach bekommt sie keine KI mehr, in der Liste bleibt sie, bis du sie änderst oder löschst.

Was eine KI davon bekommt (fuer_ki): immer ein Kurzprofil, dazu alles oder – wenn das zu viel ist – die Notizen, die
zur Frage passen, aufgefüllt mit den neuesten. Cloud-KI nur mit „Gedächtnis auch an Cloud-KI“ und ohne Privates.
"""
import datetime
import math
import os
import re
import threading
import time
import uuid

from jarvis.ki import privat
from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "gedaechtnis"
TITEL = "Gedächtnis"
G = "gedaechtnis"
OPTIONEN = [
    Option("auto_merken", "bool", True, G, "Selbst dazulernen",
           "Erzählst du etwas Dauerhaftes über dich, schlägt Jarvis eine Notiz vor (siehe „Lernen“)."),
    Option("lern_modus", "wahl", "vorschlag", G, "Lernen",
           "vorschlag: erst nach deiner Zustimmung speichern. automatisch: sofort speichern. aus: nur „Merk dir …“.",
           wahl=["vorschlag", "automatisch", "aus"], namen={"vorschlag": "mit Rückfrage", "automatisch": "automatisch", "aus": "aus"}),
    Option("gedaechtnis_cloud", "bool", False, "datenschutz", "Gedächtnis auch an Cloud-KI",
           "Aus: Das Gedächtnis bekommt nur die lokale KI."),
]
MAX = 300
VORSCHLAG_ZEIT = 3600
MERK_RE = re.compile(r"^\s*(?:bitte\s+)?(?:merk(?:e)?\s+dir|speicher(?:e)?|notier(?:e)?)\s*(?:bitte\s+)?[:,]?\s*(.+)$", re.I)
VERGISS_RE = re.compile(r"^\s*(?:bitte\s+)?(?:vergiss|lösch(?:e)?\s+(?:die\s+)?notiz(?:\s+über)?)\s+(?:bitte\s+)?(.+)$", re.I)
ID_RE = re.compile(r"^[0-9a-f]{8}$")
BEZUG_RE = re.compile(r"^\s*(?:bitte\s+)?(?:das|dies|dieses|diesen|diese|es|den|die|ihn|sie|ihm|ihr|das\s+hier|"
                      r"den\s+ort|diesen\s+ort|die\s+adresse|die\s+nummer)(?:\s+bitte)?\s*[.!?]*\s*$", re.I)
# Was nie ins Gedächtnis darf, auch nicht auf Vorschlag (die KI soll es gar nicht erst anbieten)
VERBOTEN_RE = re.compile(r"passwort|kennwort|password|\bpin\b|\btan\b|api[- ]?key|schlüssel|sk-[a-z0-9]|iban|kreditkarte",
                         re.I)


def _norm(t):
    return re.sub(r"[^a-z0-9äöüß ]", "", t.lower()).strip()


# ------------------------------------------------------------------ what an AI gets
PROFIL_MAX = 1500                    # characters of the short profile
LOKAL_MAX = 12000                    # a local OpenAI-compatible server (long context) gets everything up to this size
# Themes that describe the user, most important first, with how many notes each may put into the profile
PROFIL_THEMEN = (("person", 3), ("wohnort", 2), ("vorlieben", 3), ("firma", 2), ("projekte", 2), ("kunden", 1),
                 ("ziele", 1), ("arbeitsweise", 2))
WOHNT_RE = re.compile(r"\bwohn(?:t|e|ort|haft)\b", re.I)
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_STOPP = frozenset(
    "ich du er sie es wir ihr mein meine meinen meinem meiner dein deine deinen der die das den dem des ein eine einen "
    "einem einer und oder aber ist sind bin bist war waren wie was wer wen wem wo wann warum wieso welche welcher "
    "welches welchen mit von vom zu zum zur im in am an auf fuer ueber bei aus nach mir mich dir dich uns sich nicht "
    "kein keine auch noch schon mal bitte hat habe haben hast gibt kann kannst koennen weiss weisst sag sage sagen "
    "erzaehl denn doch so da dann nur jetzt heute alles etwas viel mehr".split())


def zeile(it):
    return "- %s%s (%s%s)" % ("[%s] " % it["thema"] if it.get("thema") else "", it["text"], it.get("datum", ""),
                              ", gilt bis %s" % it["bis"] if it.get("bis") else "")


DATUM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def datum_pruefen(wert):
    """'2026-12-05' if that is a real date, else ''."""
    wert = str(wert or "").strip()
    if not DATUM_RE.match(wert):
        return ""
    try:
        return datetime.date.fromisoformat(wert).isoformat()
    except ValueError:
        return ""


def gueltig(it, heute=None):
    """False once the day in "bis" (valid until) has passed: such a note no longer goes to any AI."""
    return not it.get("bis") or it["bis"] >= (heute or datetime.date.today().isoformat())


def zusatz_trennen(text):
    """'Er hat Freitag Messe | bis 2026-12-05 | ersetzt: Er hat keine Termine' -> (satz, bis, ersetzt).
    The AI may add both parts to a [merken: …] line; anything else after a | stays part of the sentence."""
    teile = [t.strip() for t in str(text or "").split("|")]
    satz, bis, ersetzt = [teile[0]], "", ""
    for t in teile[1:]:
        m = re.match(r"(?i)^(?:gilt\s+)?bis\s*:?\s*(\S+)$", t)
        e = re.match(r"(?i)^(?:ersetzt|statt)\s*:?\s*(.+)$", t)
        if m and datum_pruefen(m.group(1)):
            bis = datum_pruefen(m.group(1))
        elif e:
            ersetzt = e.group(1).strip(" „“\"")
        else:
            satz.append(t)
    return " | ".join(x for x in satz if x), bis, ersetzt


def _worte(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower().translate(_UMLAUTE))
            if len(w) > 1 and w not in _STOPP}


def _aehnlich(a, b):
    """1 same word, 0.6 related (German endings and compounds: "wohne/wohnt", "wunsch/songwunsch"), else 0."""
    if a == b:
        return 1.0
    kurz, lang = sorted((a, b), key=len)
    if len(kurz) < 4:
        return 0.0
    gleich = len(os.path.commonprefix((a, b)))
    verwandt = lang.startswith(kurz) or (len(kurz) >= 5 and kurz in lang) or \
        gleich >= 5 or (gleich >= 4 and gleich >= len(kurz) - 1)
    return 0.6 if verwandt else 0.0


def darf_in_cloud(s, it):
    """May this note go to a cloud AI? Credentials and notes marked as private never. While the privacy switch
    (privat_weiche) is on, neither does anything it recognises as private. A help, no guarantee."""
    felder = (str(it.get("thema") or ""), it["text"])
    if VERBOTEN_RE.search(" ".join(felder)):
        return False
    gruende = [g for f in felder for g in privat.erkennen(f, s.get("privat_woerter"))]
    return not ("als privat markiert" in gruende or (gruende and s.get("privat_weiche")))


def passend(items, frage, ohne=""):
    """The notes that share words with the question, best first (rare words count more, newer wins a tie).
    ohne: words that say nothing, e.g. the user's name."""
    gesucht = _worte(frage) - _worte(ohne)
    if not gesucht:
        return []
    worte = [_worte("%s %s" % (i.get("thema") or "", i["text"])) for i in items]
    punkte = [0.0] * len(items)
    for g in gesucht:
        treffer = [max([_aehnlich(g, w) for w in ws] or [0.0]) for ws in worte]
        haeufig = sum(1 for t in treffer if t)
        if haeufig:
            gewicht = math.log(1.0 + len(items) / float(haeufig))
            punkte = [p + gewicht * t for p, t in zip(punkte, treffer)]
    return [items[n] for n in sorted((n for n, p in enumerate(punkte) if p), key=lambda n: (-punkte[n], -n))]


def _fuellen(kandidaten, grenze):
    """The candidates, in their order, that still fit into `grenze` characters (a long one does not block the rest)."""
    out, ids = [], set()
    for it in kandidaten:
        laenge = len(zeile(it)) + 1
        if id(it) not in ids and laenge <= grenze:
            grenze -= laenge
            ids.add(id(it))
            out.append(it)
    return out


def profil_notizen(items, grenze=PROFIL_MAX):
    """The notes that say who the user is: first one of every theme, then a second one, and so on."""
    je = [[i for i in items if WOHNT_RE.search(i["text"])][::-1][:1]]
    for thema, hoechstens in PROFIL_THEMEN:
        je.append([i for i in items if str(i.get("thema") or "").strip().lower() == thema][::-1][:hoechstens])
    reihe = [liste[n] for n in range(max(len(x) for x in je)) for liste in je if n < len(liste)]
    return _fuellen(reihe, grenze)


def merk_text(t):
    """'dass ich am Freitag Zahnarzt habe' -> 'ich habe am Freitag Zahnarzt'."""
    t = t.strip(" .!?")
    m = re.match(r"(?i)(?:dass|das)\s+(.*)", t)
    if m:
        w = m.group(1).split()
        if len(w) >= 3:
            n = 2 if w[0].lower() in ("mein", "meine", "meinem", "meinen", "meiner", "dein", "deine", "unser", "unsere") else 1
            w = w[:n] + [w[-1]] + w[n:-1]
        t = " ".join(w)
    return t


def thema_trennen(roh):
    """'Autokauf | Er sucht einen Kombi' -> ('Autokauf', 'Er sucht einen Kombi'). Ohne Thema: ('', roh)."""
    links, trenner, rechts = str(roh or "").partition("|")
    if trenner and 1 <= len(links.strip()) <= 28 and rechts.strip():
        return re.sub(r"[^\wäöüÄÖÜß \-]", "", links).strip()[:28], rechts.strip()
    return "", str(roh or "").strip()


class Gedaechtnis(object):
    def __init__(self, daten):
        self.pfad = os.path.join(daten, "gedaechtnis.json")
        self.sperre = threading.Lock()
        self.vorschlaege = {}

    def alle(self):
        d = dateien.json_lesen(self.pfad, [])
        return [i for i in d if isinstance(i, dict) and isinstance(i.get("text"), str)] if isinstance(d, list) else []

    def merken(self, text, quelle="nutzer", thema="", bis=""):
        """bis: last day the note holds ('2026-12-05'), empty for good."""
        text = re.sub(r"\s+", " ", str(text or "")).strip(" .,:;-")[:300]
        if len(text) < 3:
            return None
        with self.sperre:
            items = self.alle()
            n = _norm(text)
            for it in items:
                if _norm(it["text"]) == n:
                    return it
            it = {"id": uuid.uuid4().hex[:8], "text": text[0].upper() + text[1:],
                  "datum": datetime.date.today().isoformat(), "quelle": quelle, "thema": (thema or "")[:28]}
            if datum_pruefen(bis):
                it["bis"] = datum_pruefen(bis)
            items.append(it)
            dateien.json_schreiben(self.pfad, items[-MAX:])
            return it

    def bearbeiten(self, mid, text=None, thema=None, bis=None):
        """bis: None leaves it, "" removes it, a date sets it."""
        with self.sperre:
            items = self.alle()
            for it in items:
                if it.get("id") == mid:
                    if text is not None:
                        t = re.sub(r"\s+", " ", str(text)).strip()[:300]
                        if len(t) < 3:
                            raise JarvisFehler(400, "Text zu kurz.")
                        it["text"] = t
                    if thema is not None:
                        it["thema"] = re.sub(r"[^\wäöüÄÖÜß \-]", "", str(thema)).strip()[:28]
                    if bis is not None:
                        if str(bis).strip() and not datum_pruefen(bis):
                            raise JarvisFehler(400, "Ungültiges Datum (JJJJ-MM-TT).")
                        it.pop("bis", None)
                        if datum_pruefen(bis):
                            it["bis"] = datum_pruefen(bis)
                    dateien.json_schreiben(self.pfad, items)
                    return it
        raise JarvisFehler(404, "Notiz nicht gefunden.")

    def loeschen(self, mid=None, stichwort=None):
        with self.sperre:
            items = self.alle()
            if mid:
                bleibt = [i for i in items if i.get("id") != mid]
            else:
                woerter = [w for w in _norm(stichwort or "").split() if len(w) > 2]
                if not woerter:
                    return 0
                bleibt = [i for i in items if not all(w in _norm(i["text"]) for w in woerter)]
            dateien.json_schreiben(self.pfad, bleibt)
            return len(items) - len(bleibt)

    def themen(self):
        out = {}
        for it in self.alle():
            out.setdefault(it.get("thema") or "ohne Thema", []).append(it)
        return out

    def fuer_ki(self, s, anbieter, cloud, frage="", grenze=None):
        """The memory for the prompt of one AI, as (fest, passend), or None if this AI may not get it. fest stays the
        same from question to question (profile, or everything if it fits), passend depends on the question.
        anbieter and cloud describe the AI that answers. grenze: characters for the notes beyond the profile."""
        if cloud and not s.get("gedaechtnis_cloud"):
            return None
        items = [i for i in self.alle() if gueltig(i) and (not cloud or darf_in_cloud(s, i))]
        if not items:
            return "", ""
        if grenze is None:
            # Ollama and cloud AIs: a small context window or money per token
            grenze = LOKAL_MAX if anbieter == "openai" and not cloud else 1500 if s.get("sparmodus") else 4000
        profil = profil_notizen(items)
        drin = {id(i) for i in profil}
        rest = [i for i in items if id(i) not in drin]
        kopf = []
        if s.get("nutzer"):
            kopf.append("- Name: %s" % s["nutzer"])
            if s.get("ort"):
                kopf.append("- Wohnort bzw. Ort laut Einstellungen: %s" % s["ort"])
        fest = "Kurzprofil deines Nutzers (fragt er, wer er ist oder was du über ihn weißt, antworte daraus):\n" + \
            "\n".join(kopf + [zeile(i) for i in profil])
        if sum(len(zeile(i)) + 1 for i in rest) <= grenze:
            if rest:
                fest += "\nWeitere Notizen:\n" + "\n".join(zeile(i) for i in rest)
            return fest, ""
        wahl = {id(i) for i in _fuellen(passend(rest, frage, s.get("nutzer") or "") + rest[::-1], grenze)}
        return fest, "\n".join(zeile(i) for i in rest if id(i) in wahl)

    def nachschlagen(self, s, suche="", grenze=3000, cloud=False):
        """For the tool gedaechtnis_lesen: the notes that fit the search words, then the newest."""
        items = [i for i in self.alle() if gueltig(i) and (not cloud or darf_in_cloud(s, i))]
        wahl = _fuellen(passend(items, suche, s.get("nutzer") or "") + items[::-1], grenze)
        drin = {id(i) for i in wahl}
        return "\n".join(zeile(i) for i in (wahl if suche else items) if id(i) in drin)

    def text(self, grenze=4000):
        zeilen, groesse = [], 0
        for it in reversed(self.alle()):
            z = zeile(it)
            groesse += len(z)
            if groesse > grenze:
                break
            zeilen.append(z)
        return "\n".join(reversed(zeilen))

    # ------------------------------------------------------------------ Lernen aus dem Gespräch
    def lernen(self, roh, modus, senden):
        """Eine Steuerzeile [merken: Thema | Satz] der KI verarbeiten, je nach Lern-Modus."""
        thema, text = thema_trennen(roh)
        text, bis, _ = zusatz_trennen(text)
        if modus == "aus" or len(text) < 3 or VERBOTEN_RE.search(text):
            return None
        if modus == "automatisch":
            it = self.merken(text, quelle="ki", thema=thema, bis=bis)
            if it:
                senden({"t": "aktion", "typ": "gedaechtnis", "aktion": "gelernt", "text": it["text"], "thema": it["thema"]})
            return it
        vid = uuid.uuid4().hex[:8]
        with self.sperre:
            jetzt = time.time()
            for k in [k for k, v in self.vorschlaege.items() if jetzt - v["zeit"] > VORSCHLAG_ZEIT]:
                del self.vorschlaege[k]
            if len(self.vorschlaege) >= 50:
                return None
            self.vorschlaege[vid] = {"text": text[:300], "thema": thema, "bis": bis, "zeit": jetzt}
        senden({"t": "aktion", "typ": "lernvorschlag", "id": vid, "text": text[:300], "thema": thema})
        return vid

    def vorschlag_beantworten(self, vid, ok):
        with self.sperre:
            v = self.vorschlaege.pop(vid, None)
        if not v:
            raise JarvisFehler(404, "Vorschlag nicht gefunden oder abgelaufen.")
        return self.merken(v["text"], quelle="ki", thema=v["thema"], bis=v.get("bis", "")) if ok else None

    def befehl(self, text):
        """Erkennt 'Merk dir …' und 'Vergiss …'. Gibt (antwort, ereignis) zurück oder None."""
        m = MERK_RE.match(text)
        if m and BEZUG_RE.match(m.group(1)):
            return None                 # "Merk dir das": what "das" is, only the AI knows from the conversation
        if m:
            thema, rest = thema_trennen(m.group(1))
            it = self.merken(merk_text(rest), thema=thema)
            if it:
                return "Gemerkt: " + it["text"] + ".", {"t": "aktion", "typ": "gedaechtnis", "aktion": "gemerkt",
                                                         "text": it["text"]}
        m = VERGISS_RE.match(text)
        if m:
            n = self.loeschen(stichwort=m.group(1))
            return ("Erledigt, %d Notiz%s gelöscht." % (n, "" if n == 1 else "en")) if n else \
                "Dazu habe ich nichts gespeichert.", {"t": "aktion", "typ": "gedaechtnis", "aktion": "vergessen", "anzahl": n}
        return None


def einrichten(app):
    g = Gedaechtnis(app.daten)
    app.dienste["gedaechtnis"] = g

    def kennung(a, feld="id"):
        mid = a.daten.get(feld)
        if not isinstance(mid, str) or not ID_RE.match(mid):
            raise JarvisFehler(400, "Ungültige Kennung.")
        return mid

    def merken(a):
        it = g.merken(a.daten.get("text"), thema=str(a.daten.get("thema") or ""))
        if not it:
            raise JarvisFehler(400, "Text zu kurz.")
        return {"ok": True, "eintrag": it}

    def bearbeiten(a):
        text, thema, bis = a.daten.get("text"), a.daten.get("thema"), a.daten.get("bis")
        if any(x is not None and not isinstance(x, str) for x in (text, thema, bis)):
            raise JarvisFehler(400, "Text, Thema und Datum müssen Text sein.")
        return {"ok": True, "eintrag": g.bearbeiten(kennung(a), text, thema, bis)}

    def vorschlag(a):
        it = g.vorschlag_beantworten(kennung(a), a.daten.get("ok") is True)
        return {"ok": True, "eintrag": it}

    app.route("GET", "/api/gedaechtnis", lambda a: {"ok": True, "eintraege": g.alle()})
    app.route("GET", "/api/gedaechtnis/themen", lambda a: {"ok": True, "themen": g.themen()})
    app.route("POST", "/api/gedaechtnis/merken", merken)
    app.route("POST", "/api/gedaechtnis/bearbeiten", bearbeiten)
    app.route("POST", "/api/gedaechtnis/vorschlag", vorschlag)
    app.route("POST", "/api/gedaechtnis/loeschen", lambda a: {"ok": True, "geloescht": g.loeschen(mid=kennung(a))})
