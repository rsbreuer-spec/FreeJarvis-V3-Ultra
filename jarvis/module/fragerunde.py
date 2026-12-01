# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul fragerunde: Jarvis lernt seinen Nutzer im Gespräch kennen ("Fragerunde", "Quiz").

Ablauf einer Runde (drei Fragen, Einstellung „Fragen pro Runde“):
  1. "Fragerunde" (oder "Frag mich was", "Lern mich kennen") startet sie. "Quiz" / "Kennst du mich" startet das
     Kennst-du-mich-Quiz: Jarvis rät aus gespeicherten Notizen, eine Korrektur ersetzt die alte Notiz.
  2. Die KI stellt die Fragen in Jarvis' Ton. Das Programm gibt die Themen vor (Lücken im Gedächtnis zuerst) und
     sammelt, was die KI mit [merken: Thema | Satz | bis JJJJ-MM-TT | ersetzt: alter Satz] herauszieht. Gespeichert
     wird dabei noch nichts.
  3. Nach der letzten Frage (oder "Stopp") liest Jarvis vor, was er sich merken will, und fragt einmal: "Passt das?"
     "Ja" speichert alles, "nein" nichts, "ohne 2" oder "nur 1 und 3" einen Teil. Ein Ja mit Zusatz ("ja, aber ich
     arbeite auch an MPS") speichert nicht: die KI arbeitet den Zusatz in die Notizen ein, dann fragt Jarvis erneut.

Von sich aus (Einstellung „selten“) bietet Jarvis eine Runde nur am Ende einer gewöhnlichen Antwort an, wenn schon ein
paar Worte gewechselt wurden: höchstens einmal am Tag und dreimal in sieben Tagen, nur zwischen „von“ und „bis“ Uhr,
nach einem „Nein“ drei Tage nicht, nach drei „Nein“ hintereinander gar nicht mehr (dann nur noch auf Wunsch).

Zustand: die laufende Runde im Speicher (verfällt nach 15 Minuten Stille), Angebote in daten/fragerunde.json.
"""
import datetime
import os
import re
import threading
import time

from jarvis.kern import dateien
from jarvis.kern.einstellungen import Option
from jarvis.module.gedaechtnis import (VERBOTEN_RE, _norm, _worte, darf_in_cloud, gueltig, thema_trennen,
                                       zusatz_trennen)

NAME = "fragerunde"
TITEL = "Fragerunde"
G = "gedaechtnis"
OPTIONEN = [
    Option("fragerunde", "wahl", "selten", G, "Fragerunden",
           "Jarvis stellt dir ein paar Fragen, um dich besser kennenzulernen. Aus: nie. Auf Wunsch: nur wenn du "
           "„Fragerunde“ oder „Quiz“ sagst. Selten: dazu höchstens einmal am Tag ein Angebot am Ende einer Antwort.",
           wahl=["aus", "wunsch", "selten"], namen={"aus": "aus", "wunsch": "nur auf Wunsch", "selten": "selten"}),
    Option("fragerunde_fragen", "int", 3, G, "Fragen pro Runde", "So viele Fragen stellt Jarvis in einer Runde.",
           minimum=1, maximum=5),
    Option("fragerunde_von", "int", 9, G, "Angebote ab (Uhr)", "Vorher bietet Jarvis keine Fragerunde von sich aus an.",
           minimum=0, maximum=23),
    Option("fragerunde_bis", "int", 21, G, "Angebote bis (Uhr)", "Ab dieser Stunde bietet Jarvis keine Fragerunde mehr an.",
           minimum=1, maximum=24),
]

RUHE = 15 * 60                    # a round left alone this long is over
ANGEBOT_OFFEN = 10 * 60           # how long a "yes" still answers the offer
PAUSE_NACH_NEIN = 3 * 86400
PRO_WOCHE = 3
NEIN_GRENZE = 3                   # this many "no" in a row: only on request from then on
VERLAUF_MIN = 4                   # messages in the conversation before Jarvis offers anything
ALT_TAGE = 60                     # a project note this old gets a "still working on it?"

_W = r"[\s,.!?]*"
START_RE = re.compile(
    r"^(?:(?:hey|hallo|ok(?:ay)?)\s+)?(?:jarvis[\s,]+)?(?:bitte\s+)?(?:(?:starte?|mach(?:en)?(?:\s+wir)?|lass\s+uns)\s+"
    r"(?:mal\s+)?(?:eine?n?\s+|das\s+|die\s+)?)?"
    r"(fragerunde|frag\s+mich\s+(?:mal\s+)?(?:was|etwas|aus)|lern\s+mich\s+(?:besser\s+)?kennen|"
    r"kennst[\s-]+du[\s-]+mich(?:[\s-]*quiz)?|kennst-du-mich-quiz|quiz)"
    r"(?:\s+(?:machen|starten|spielen))?(?:\s+bitte)?" + _W + "$", re.I)
QUIZ_RE = re.compile(r"quiz|kennst", re.I)
STOPP_RE = re.compile(r"^(?:stopp?|halt|reicht|genug|aufhören|hör\s+auf|abbrechen|schluss|ende|das\s+reicht)\b", re.I)
JA_RE = re.compile(r"^(?:ja+|jo|jep|jap|yes|klar|gern|gerne|ok(?:ay)?|passt|genau|stimmt|richtig|korrekt|sicher|"
                   r"leg\s+los|los|perfekt|alles\s+(?:gut|richtig|klar)|speicher\w*|mach\s+(?:das|ruhig))\b", re.I)
NEIN_RE = re.compile(r"^(?:nein|nee|ne|nö|nicht\s+jetzt|jetzt\s+nicht|später|keine\s+zeit|lass\s+(?:mal|es)|"
                     r"lieber\s+nicht|nichts|verwerfen|vergiss\s+(?:es|das)|stimmt\s+nicht|falsch)\b", re.I)
WEG_RE = re.compile(r"\b(?:ohne|weg|nicht|lösch\w*|raus|außer|streich\w*|bis\s+auf)\b", re.I)
NUR_RE = re.compile(r"\bnur\b", re.I)
# Words a plain "yes" may consist of. Anything else after the yes is an addition or a correction.
NUR_JA = set(("ja jaa jo jep jap yes klar gern gerne ok okay passt so genau stimmt richtig korrekt sicher leg los "
              "perfekt alles gut super prima top schön danke dir dankeschön bitte jarvis mach das ruhig es ist "
              "speicher speichere speichern sehr auch").split())
ZAHLWORT = {"eins": 1, "erste": 1, "ersten": 1, "einen": 1, "zwei": 2, "zweite": 2, "zweiten": 2, "drei": 3, "dritte": 3,
            "dritten": 3, "vier": 4, "vierte": 4, "vierten": 4, "fünf": 5, "fünfte": 5, "fünften": 5}
ZAHL_WORT = {1: "eine", 2: "zwei", 3: "drei", 4: "vier", 5: "fünf"}

# Topic, what it is about (for the AI), an example question, and which note themes already cover it
THEMEN = (
    ("Jetzt", "woran er diese Woche arbeitet oder was gerade ansteht", "Woran sitzt du diese Woche am meisten?", ("jetzt",)),
    ("Hobbys", "was er in seiner Freizeit gern macht", "Was machst du, wenn der Rechner aus ist?",
     ("hobbys", "hobby", "freizeit")),
    ("Vorlieben", "Essen, Trinken, Musik und was er gar nicht mag", "Was isst oder trinkst du am liebsten?",
     ("vorlieben", "essen", "musik")),
    ("Ziele", "was er sich für dieses Jahr vorgenommen hat", "Was willst du dieses Jahr unbedingt noch schaffen?",
     ("ziele", "ziel")),
    ("Arbeitsweise", "wie Jarvis ihm am besten hilft und was er nie vorgeschlagen bekommen will",
     "Was soll ich dir nie vorschlagen?", ("arbeitsweise",)),
    ("Freude", "worauf er sich gerade freut", "Worauf freust du dich gerade?", ("freude",)),
)


def _zahlen(text):
    out = [int(z) for z in re.findall(r"\b([1-9])\b", text)]
    out += [n for w, n in ZAHLWORT.items() if re.search(r"\b%s\b" % w, text, re.I)]
    return sorted(set(out))


def nur_ja(text):
    """A plain yes ("Ja, passt so, danke") with nothing added to it."""
    return all(w in NUR_JA for w in re.findall(r"[^\W\d_]+", text.lower()))


def _merken_zeile(x):
    """A collected note as the AI would write it, so that it can rewrite it."""
    teile = [x["thema"] or "Notiz", x["text"]]
    if x.get("bis"):
        teile.append("bis " + x["bis"])
    if x.get("alt"):
        teile.append("ersetzt: " + x["alt"])
    return "[merken: %s]" % " | ".join(teile)


def _datum_de(iso):
    d = datetime.date.fromisoformat(iso)
    return "%d.%d." % (d.day, d.month)


class Fragerunde(object):
    def __init__(self, app):
        self.app = app
        self.pfad = os.path.join(app.daten, "fragerunde.json")
        self.sperre = threading.Lock()
        self.runde = None            # the round under way (one user, so one round)
        self.angebot_seit = 0.0      # when Jarvis last asked "two minutes for three questions?"

    # ------------------------------------------------------------------ stored offers
    def _stand(self):
        d = dateien.json_lesen(self.pfad, {})
        return d if isinstance(d, dict) else {}

    def _stand_aendern(self, fn):
        with self.sperre:
            d = self._stand()
            fn(d)
            dateien.json_schreiben(self.pfad, d)

    def nein_merken(self, jetzt=None):
        jetzt = jetzt or time.time()

        def f(d):
            d["nein_folge"] = int(d.get("nein_folge") or 0) + 1
            d["pause_bis"] = jetzt + PAUSE_NACH_NEIN
        self._stand_aendern(f)
        return int(self._stand().get("nein_folge") or 0) >= NEIN_GRENZE

    # ------------------------------------------------------------------ starting a round
    def _themen(self, s, ged, anzahl, heute):
        items = [i for i in ged.alle() if gueltig(i, heute)] if ged else []
        zuletzt = self._stand().get("letzte_themen") or []
        anzahl_je = {}
        for i in items:
            t = str(i.get("thema") or "").strip().lower()
            anzahl_je[t] = anzahl_je.get(t, 0) + 1
        frei = [t for t in THEMEN[1:]]
        frei.sort(key=lambda t: (t[0] in zuletzt, sum(anzahl_je.get(k, 0) for k in t[3])))   # gaps first, no repeats
        reihe = [{"titel": t[0], "worum": t[1], "beispiel": t[2]} for t in [THEMEN[0]] + frei]
        grenze = (datetime.date.fromisoformat(heute) - datetime.timedelta(days=ALT_TAGE)).isoformat()
        alt = [i for i in items if str(i.get("thema") or "").strip().lower() == "projekte"
               and str(i.get("datum") or "9") < grenze and darf_in_cloud(s, i)]
        if alt:                      # the oldest project note: is it still true?
            i = min(alt, key=lambda x: x.get("datum") or "")
            reihe.insert(1, {"titel": "Projekte", "worum": "ob diese Notiz noch stimmt: „%s“" % i["text"],
                             "beispiel": "Arbeitest du eigentlich noch an …?", "notiz": i["id"]})
        return reihe[:anzahl]

    def _quiz_notizen(self, s, ged, anzahl, heute):
        gequizt = self._stand().get("gequizt") or []
        kandidaten = [i for i in ged.alle() if gueltig(i, heute) and darf_in_cloud(s, i) and len(i["text"]) >= 12]
        kandidaten.sort(key=lambda i: (i["id"] in gequizt, i.get("datum") or ""))      # not asked lately, oldest first
        return [{"titel": i.get("thema") or "Notiz", "notiz": i["id"], "text": i["text"]} for i in kandidaten[:anzahl]]

    def starten(self, s, art, ged, heute=None):
        """None if it starts, else the answer why not."""
        heute = heute or datetime.date.today().isoformat()
        anzahl = int(s.get("fragerunde_fragen") or 3)
        if art == "quiz":
            fragen = self._quiz_notizen(s, ged, anzahl, heute) if ged else []
            if len(fragen) < 2:
                return "Für ein Quiz weiß ich noch zu wenig über dich. Sag „Fragerunde“, dann lerne ich erst etwas dazu."
        else:
            fragen = self._themen(s, ged, anzahl, heute)
        self.runde = {"art": art, "fragen": fragen, "gestellt": 0, "zug": "start", "gesammelt": [], "punkte": 0,
                      "phase": "fragen", "zeit": time.time(), "nachgefragt": False}

        def f(d):
            d["nein_folge"] = 0
            d["nur_wunsch"] = False
            if art == "quiz":
                d["gequizt"] = ([x["notiz"] for x in fragen] + list(d.get("gequizt") or []))[:60]
            else:
                d["letzte_themen"] = [x["titel"] for x in fragen]
        self._stand_aendern(f)
        return None

    # ------------------------------------------------------------------ what the chat asks
    def aktiv(self):
        r = self.runde
        if r and time.time() - r["zeit"] > RUHE:
            self.runde = r = None
        return r

    def eingang(self, s, text, ged, senden):
        """Called for every message before the AI. Returns the answer if the round handles it without AI (start
        refused, "stop", "yes" to the summary), "" if the AI goes on with the round, None if it is not about a round."""
        art = s.get("fragerunde") or "selten"
        r = self.aktiv()
        t = text.strip()
        if self.angebot_seit and time.time() - self.angebot_seit < ANGEBOT_OFFEN and not r:
            self.angebot_seit = 0.0
            if JA_RE.match(t) and len(t) <= 40 and not NEIN_RE.match(t):
                return self.starten(s, "fragen", ged) or ""
            if NEIN_RE.match(t):
                if self.nein_merken():
                    self._stand_aendern(lambda d: d.update(nur_wunsch=True))
                    return ("Verstanden, ich frage nicht mehr von mir aus. Wenn du Lust hast, sag einfach „Fragerunde“.")
                return "Alles klar, ich frage frühestens in drei Tagen wieder. Oder du sagst einfach „Fragerunde“."
        m = START_RE.match(t)
        if m:
            if art == "aus":
                return "Fragerunden sind in den Einstellungen ausgeschaltet (Gedächtnis, Fragerunden)."
            return self.starten(s, "quiz" if QUIZ_RE.search(m.group(1)) else "fragen", ged) or ""
        if not r:
            return None
        r["zeit"] = time.time()
        if r["phase"] == "bestaetigen":
            return self._bestaetigen(t, ged, senden)
        if STOPP_RE.match(t):
            return self._ende(vorzeitig=True)
        if r["art"] == "quiz" and JA_RE.match(t) and not NEIN_RE.match(t):
            r["punkte"] += 1
        r["zug"] = "antwort"
        return ""

    def anweisung(self, s, cloud, mem_ok):
        """The extra instruction for this turn of the AI, "" outside a round."""
        r = self.aktiv()
        if not r or not r.get("zug"):
            return ""
        heute = datetime.date.today().isoformat()
        quiz = r["art"] == "quiz"
        if quiz and cloud and not mem_ok:     # quiz claims come from the notes, and they may not go to this AI
            r["art"], quiz = "fragen", False
            r["fragen"] = self._themen(s, None, len(r["fragen"]), heute)
            vorspann = ("Sag kurz, dass das Quiz nur mit der Freigabe „Gedächtnis auch an Cloud-KI“ geht, und mach "
                        "stattdessen eine kleine Fragerunde. ")
        else:
            vorspann = ""
        if r["zug"] == "korrektur":
            return ("FRAGERUNDE (vom Nutzer gewünscht): Du hast vorgelesen, was du dir merken willst, und der Nutzer hat "
                    "zugestimmt, aber etwas ergänzt oder korrigiert: „%s“. Bisher gesammelt:\n%s\n"
                    "Reagiere in höchstens einem kurzen Satz. Hänge dann ganz am Ende die vollständige neue Liste an, je "
                    "Notiz genau eine Zeile im selben Format [merken: Thema | kurzer Satz in der dritten Person | bis "
                    "JJJJ-MM-TT | ersetzt: alter Satz] (bis und ersetzt nur, wenn sie schon dastanden oder nötig sind), "
                    "mit der Ergänzung eingearbeitet. Höchstens fünf Zeilen. Heute ist %s. Nie Passwörter, Kontodaten "
                    "oder Gesundheitsdaten. Stell keine Frage und fasse nichts zusammen, das macht das Programm. Diese "
                    "Zeilen werden nicht vorgelesen."
                    % (r.get("zusatz") or "", "\n".join(_merken_zeile(x) for x in r["gesammelt"]), heute))
        n, k = len(r["fragen"]), r["gestellt"]
        p = ["FRAGERUNDE (vom Nutzer gewünscht): Du lernst deinen Nutzer im Gespräch kennen. Locker, mit deinem Humor, "
             "nie aufdringlich, kurze Sätze. Immer nur eine Frage auf einmal."]
        if r["zug"] == "start":
            p.append(vorspann + ("Es ist ein Kennst-du-mich-Quiz mit %d Behauptungen. Kündige es in einem Satz an. "
                                 % n if quiz else "Kündige in einem Satz an, dass es %s schnelle Fragen werden und dass "
                                 "er mit „Stopp“ jederzeit aufhören kann. " % ZAHL_WORT.get(n, str(n))))
        else:
            p.append(("Der Nutzer hat gerade auf Behauptung %d geantwortet. Sagt er, sie stimmt, freu dich kurz. "
                      "Korrigiert er sie, bedank dich und hänge ganz am Ende genau eine Zeile an: [merken: Thema | "
                      "korrigierter Satz in der dritten Person]." % k) if quiz else
                     ("Der Nutzer hat gerade Frage %d beantwortet. Reagiere in höchstens einem Satz darauf. Steht in der "
                      "Antwort etwas Dauerhaftes oder gerade Wichtiges über ihn, hänge ganz am Ende je Fakt genau eine "
                      "Zeile an: [merken: Thema | kurzer Satz in der dritten Person]. Höchstens drei solche Zeilen."
                      % k))
            p.append("Gilt etwas nur bis zu einem Tag (diese Woche, bis Freitag), schreib: [merken: Thema | Satz | bis "
                     "JJJJ-MM-TT]. Heute ist %s. Widerspricht es einer Notiz aus deinem Gedächtnis, hänge an: "
                     "| ersetzt: der alte Satz genau wie im Gedächtnis. Nie Passwörter, Kontodaten oder Gesundheitsdaten. "
                     "Diese Zeilen werden nicht vorgelesen." % heute)
        if k < n:
            f = r["fragen"][k]
            p.append(("Stelle dann Behauptung %d: Rate auf Grundlage dieser Notiz eine Aussage über ihn, sprich ihn mit "
                      "du an und frag, ob sie stimmt. Notiz: „%s“" % (k + 1, f["text"])) if quiz else
                     ("Stelle dann Frage %d mit eigenen Worten. Thema: %s, es geht darum, %s. Zum Beispiel: „%s“"
                      % (k + 1, f["titel"], f["worum"], f["beispiel"])))
        else:
            p.append("Das war die letzte %s. Stell keine weitere Frage und fasse nichts zusammen, das macht das Programm."
                     % ("Behauptung" if quiz else "Frage"))
        return "\n".join(p)

    def nach_ki(self, merken, ged):
        """After the AI answered a round turn: collect its [merken: …] lines. Returns text to add to the answer
        ("" none), or None if this was no round turn (then the normal learning applies)."""
        r = self.aktiv()
        if not r or not r.get("zug"):
            return None
        zug, r["zug"] = r["zug"], None
        if zug == "korrektur":         # the whole list again, with the addition worked in; no lines: keep the old one
            if merken:
                alt, r["gesammelt"] = r["gesammelt"], []
                for roh in merken[:5]:
                    self._sammeln(roh, {}, ged)
                if not r["gesammelt"]:
                    r["gesammelt"] = alt
            return self._ende()
        if zug == "antwort":
            gefragt = r["fragen"][r["gestellt"] - 1] if r["gestellt"] else {}
            for roh in merken[:3]:
                self._sammeln(roh, gefragt, ged)
        if r["gestellt"] < len(r["fragen"]):
            r["gestellt"] += 1
            return ""
        return self._ende()

    def _sammeln(self, roh, gefragt, ged):
        thema, rest = thema_trennen(roh)
        text, bis, ersetzt = zusatz_trennen(rest)
        text = re.sub(r"\s+", " ", text).strip(" .,:;-")[:300]
        if len(text) < 3 or VERBOTEN_RE.search(text):
            return
        alt = None
        items = ged.alle() if ged else []
        if ersetzt:
            n = _norm(ersetzt)
            w = _worte(ersetzt)
            alt = next((i for i in items if _norm(i["text"]) == n), None)
            if not alt and w:          # nearly the same words: the AI shortened or reworded the old sentence
                beste = max(items, key=lambda i: len(w & _worte(i["text"])) / float(len(w | _worte(i["text"])) or 1),
                            default=None)
                if beste and len(w & _worte(beste["text"])) / float(len(w | _worte(beste["text"])) or 1) >= 0.6:
                    alt = beste
        if not alt and gefragt.get("notiz") and self.runde["art"] == "quiz":
            alt = next((i for i in items if i["id"] == gefragt["notiz"]), None)   # the claim he just corrected
        if alt and _norm(alt["text"]) == _norm(text):
            return                     # nothing new
        if any(_norm(x["text"]) == _norm(text) for x in self.runde["gesammelt"]):
            return
        self.runde["gesammelt"].append({"thema": thema or (alt or {}).get("thema") or gefragt.get("titel") or "",
                                        "text": text[0].upper() + text[1:], "bis": bis,
                                        "ersetzt": alt["id"] if alt else "", "alt": alt["text"] if alt else ""})

    def _ende(self, vorzeitig=False):
        r = self.runde
        teile = []
        if r["art"] == "quiz" and r["gestellt"]:
            teile.append("Ergebnis: %d von %d richtig." % (min(r["punkte"], r["gestellt"]), r["gestellt"]))
        if not r["gesammelt"]:
            self.runde = None
            teile.append("Alles klar, Runde beendet." if vorzeitig else
                         "Danke dir! Diesmal war nichts dabei, das ich mir neu merken muss.")
            return " ".join(teile)
        r["phase"] = "bestaetigen"
        zeilen = []
        for n, x in enumerate(r["gesammelt"], 1):
            z = "%d. %s" % (n, x["text"].rstrip("."))
            if x.get("alt"):
                z += " (statt bisher: %s)" % x["alt"].rstrip(".")
            if x.get("bis"):
                z += " (gilt bis %s)" % _datum_de(x["bis"])
            zeilen.append(z + ".")
        teile.append("Ich merke mir: " + " ".join(zeilen) + " Passt das? Sag „ja“, „nein“ oder zum Beispiel „ohne 2“.")
        return " ".join(teile)

    def _bestaetigen(self, t, ged, senden):
        r = self.runde
        zahlen = [z for z in _zahlen(t) if 1 <= z <= len(r["gesammelt"])]
        if zahlen and NUR_RE.search(t):
            behalten = zahlen
        elif zahlen and WEG_RE.search(t):
            behalten = [n for n in range(1, len(r["gesammelt"]) + 1) if n not in zahlen]
        elif zahlen and JA_RE.match(t) and not NEIN_RE.match(t):     # "ja, 1 und 3"
            behalten = zahlen
        elif JA_RE.match(t) and not NEIN_RE.match(t) and not zahlen and not nur_ja(t):
            r["zug"], r["zusatz"], r["nachgefragt"] = "korrektur", t[:500], False     # the AI works it in, then asks again
            return ""
        elif JA_RE.match(t) and not NEIN_RE.match(t) and not zahlen:
            behalten = list(range(1, len(r["gesammelt"]) + 1))
        elif NEIN_RE.match(t) and not zahlen:
            behalten = []
        elif not r["nachgefragt"]:
            r["nachgefragt"] = True
            return "Sag „ja“ zum Speichern, „nein“ zum Verwerfen oder zum Beispiel „ohne 2“ oder „nur 1 und 3“."
        else:
            self.runde = None           # he has moved on: keep nothing, answer the message normally
            return None
        self.runde = None
        gespeichert = 0
        for n in behalten:
            x = r["gesammelt"][n - 1]
            it = None
            if x["ersetzt"]:
                try:
                    it = ged.bearbeiten(x["ersetzt"], text=x["text"], thema=x["thema"], bis=x["bis"])
                except Exception:        # the old note was deleted meanwhile
                    it = None
            if it is None:
                it = ged.merken(x["text"], quelle="fragerunde", thema=x["thema"], bis=x["bis"])
            if it:
                gespeichert += 1
                senden({"t": "aktion", "typ": "gedaechtnis", "aktion": "gemerkt", "text": it["text"]})
        if not gespeichert:
            return "Okay, ich habe nichts gespeichert."
        return "Gespeichert, %s. Danke, jetzt kenne ich dich ein Stück besser." % (
            "eine Notiz" if gespeichert == 1 else "%d Notizen" % gespeichert)

    # ------------------------------------------------------------------ offering a round
    def angebot(self, s, nachrichten, jetzt=None):
        """The sentence to add to an ordinary answer, "" if Jarvis does not offer a round now."""
        jetzt = jetzt or time.time()
        if (s.get("fragerunde") or "selten") != "selten" or self.aktiv() or nachrichten < VERLAUF_MIN:
            return ""
        if self.angebot_seit and jetzt - self.angebot_seit < ANGEBOT_OFFEN:
            return ""
        stunde = datetime.datetime.fromtimestamp(jetzt).hour
        if not int(s.get("fragerunde_von") or 0) <= stunde < int(s.get("fragerunde_bis") or 24):
            return ""
        d = self._stand()
        if d.get("nur_wunsch") or jetzt < float(d.get("pause_bis") or 0):
            return ""
        angebote = [a for a in d.get("angebote") or [] if isinstance(a, (int, float)) and jetzt - a < 7 * 86400]
        heute = datetime.datetime.fromtimestamp(jetzt).date()
        if len(angebote) >= PRO_WOCHE or any(datetime.datetime.fromtimestamp(a).date() == heute for a in angebote):
            return ""
        self._stand_aendern(lambda x: x.update(angebote=angebote + [jetzt]))
        self.angebot_seit = jetzt
        n = int(s.get("fragerunde_fragen") or 3)
        return ("Übrigens: Hast du zwei Minuten für %s schnelle Frage%s? Ich will dich besser kennenlernen."
                % (ZAHL_WORT.get(n, str(n)), "" if n == 1 else "n"))


def einrichten(app):
    fr = Fragerunde(app)
    app.dienste["fragerunde"] = fr
