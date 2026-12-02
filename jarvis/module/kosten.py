# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul kosten: Verbrauch zählen, Monatslimit, Guthaben.

Alles, was du siehst und einträgst, ist in Euro. Die Anbieter rechnen in US-Dollar ab; Jarvis rechnet intern in
US-Dollar und rechnet mit dem eingestellten Kurs (euro_kurs) um.

Gezählt wird, was der Anbieter meldet. Meldet er nichts, wird geschätzt (3,5 Zeichen je Token) und so markiert.
Für Gemini gelten Googles Listenpreise (PREISE_GEMINI), im Gratis-Tarif (Einstellung „Kostenloser Tarif“) 0.
Lokale KI kostet nichts, wird aber zur Übersicht mitgezählt.
Ist ein Limit gesetzt, wird für ein Cloud-Modell ohne bekannten Preis nichts gesendet: sonst würde mit 0 gerechnet
und das Limit griffe nie.
Die Übersicht stellt daneben, was der Anbieter selbst gebucht hat (nur OpenRouter, siehe jarvis/ki/abrechnung.py).
Das Limit rechnet weiter mit der eigenen Zählung.
Stunde, Tag, Woche und Monat zählt Jarvis nach deutscher Zeit. OpenRouter grenzt nach UTC ab, deshalb zeigt die
Übersicht von dort nur „gesamt“ und „heute laut Anbieter (UTC)“ und mischt dessen Tageswert nie in eigene Summen.
"""
import datetime
import os
import re
import threading

from jarvis.ki import abrechnung
from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option

NAME = "kosten"
TITEL = "Kosten"
G = "kosten"
OPTIONEN = [
    Option("kosten_limit", "float", 0.0, G, "Monatslimit (Euro)",
           "Ist es erreicht, sendet Jarvis nichts mehr an eine Cloud-KI. 0 = kein Limit.", minimum=0.0, maximum=100000.0),
    Option("kosten_guthaben", "float", 0.0, G, "Guthaben beim Anbieter (Euro)",
           "Selbst eingetragen. Jarvis zieht ab jetzt den eigenen Verbrauch ab. 0 = unbekannt.",
           minimum=0.0, maximum=1000000.0),
    Option("kosten_preise", "text", "", G, "Eigene Preise",
           "Je Zeile: modellteil = eingabe / ausgabe (Euro je 1 Mio. Token). Geht vor den eingebauten Preisen. "
           "Beispiel: gemini-2.5-flash = 0.26 / 2.15", max_laenge=3000),
    Option("euro_kurs", "float", 0.86, G, "Umrechnung: 1 US-Dollar = … Euro",
           "Die Anbieter rechnen in US-Dollar ab. Jarvis zeigt alles in Euro und rechnet mit diesem Kurs um.",
           minimum=0.1, maximum=5.0),
]

# Listenpreise der Claude-API in US-Dollar je 1 Mio. Token (Eingabe, Ausgabe). Erster passender Namensteil gewinnt.
PREISE_STAND = "14.11.2026"
PREISE = [("fable-5-2", 8, 40), ("mythos-5-2", 8, 40), ("fable-5", 10, 50), ("mythos-5", 10, 50),
          ("opus-5-5", 4, 20), ("opus-5", 5, 25), ("opus-4-8", 5, 25), ("opus-4-7", 5, 25), ("opus-4-6", 5, 25),
          ("opus-4-5", 5, 25), ("opus-4", 15, 75), ("sonnet-5", 2, 10), ("sonnet-4", 3, 15), ("haiku-5-5", 0.10, 0.50),
          ("haiku-4-5", 1, 5)]
# Gemini, paid tier, US dollars per 1M tokens (input, output including thinking), source Google AI Studio. Exact model
# ids ("." written as "-"). Each entry: from which day the price holds; None: from then on Jarvis knows none.
PREISE_GEMINI_STAND = "01.12.2026"
PREISE_GEMINI = {
    "gemini-4-neon": (("", (3.00, 15.00)),),
    "gemini-4-hydrogen": (("", (1.50, 7.50)),),
    "gemini-4-carbon": (("", (2.00, 10.00)), ("2026-12-01", None)),
    "gemini-4-argon": (("", (2.00, 10.00)), ("2026-12-01", None)),
    "gemini-3-8-flash": (("", (0.75, 3.75)), ("2027-01-01", (1.50, 7.50))),
    "gemini-3-8-flash-tts": (("", (0.50, 9.00)), ("2027-01-01", (1.00, 18.00))),               # text in, audio out
    "gemini-3-8-flash-lite-tts": (("", (0.50, 6.00)), ("2027-01-01", (1.00, 12.00))),
    "gemini-3-1-flash-tts-preview": (("", (1.00, 20.00)),),
}
# gemini-3.8-live, US dollars per 1M tokens, by what Google counts separately
PREISE_LIVE = {"text_ein": 0.75, "audio_ein": 3.00, "bild_ein": 1.00, "text_aus": 4.50, "audio_aus": 12.00}
SUCHE_USD = 0.01
ZEITRAEUME = ("heute", "woche", "monat", "gesamt")
LEER = {"usd": 0.0, "anfragen": 0, "ein": 0, "aus": 0}
ANBIETER_NAMEN = {"openrouter": "OpenRouter", "gemini": "Gemini", "claude": "Claude", "openai": "ChatGPT",
                  "tavily": "Tavily"}
HINWEIS_GEMINI = ("Die echte Abrechnung steht nur in der Google-Cloud-Konsole unter „Abrechnung“. Sie abzurufen "
                  "bräuchte einen Cloud-Billing-Zugang mit Dienstkonto, den Jarvis nicht einrichtet.")
HINWEIS_CLAUDE = ("Abrechnung nicht abrufbar: Anthropic verlangt dafür einen Admin-Zugang einer Organisation. "
                  "Selbst nachsehen: platform.claude.com")


def berlin(utc):
    """German time (Europe/Berlin) for a naive UTC time. Windows ships no data for zoneinfo, so the EU rule is written
    out: summer time from the last Sunday of March to the last Sunday of October, switching at 01:00 UTC."""
    def letzter_sonntag(monat):
        ende = datetime.datetime(utc.year, monat, 31, 1)
        return ende - datetime.timedelta(days=(ende.weekday() + 1) % 7)
    return utc + datetime.timedelta(hours=2 if letzter_sonntag(3) <= utc < letzter_sonntag(10) else 1)


def jetzt():
    return berlin(datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))


def gemini_preis(modell, tag):
    """(input, output) in US dollars per 1M tokens on that day ("YYYY-MM-DD"), None if unknown."""
    name = str(modell or "").lower().replace(".", "-").split("/")[-1]
    gilt = [preis for ab, preis in PREISE_GEMINI.get(name, ()) if ab <= tag]
    return gilt[-1] if gilt else None


def _zahl(n):
    return format(int(n), ",d").replace(",", ".")


def _geld(v, zeichen):
    if 0 < v < 0.005:
        return "< 0,01 " + zeichen
    return ("%.2f" % v).replace(".", ",") + " " + zeichen


def cache_faktor(modell):
    name = (modell or "").lower().replace(".", "-")
    if any(t in name for t in ("fable-5-2", "mythos-5-2", "fable-5-1", "mythos-5-1")):
        return 0.025
    if any(t in name for t in ("opus-5-5", "sonnet-5-5")):
        return 0.05
    return 0.1


class Kosten(object):
    def __init__(self, app):
        self.app = app
        self.pfad = os.path.join(app.daten, "kosten.json")
        self.sperre = threading.Lock()
        d = dateien.json_lesen(self.pfad, {})
        d = d if isinstance(d, dict) else {}
        self.tage = d.get("tage") if isinstance(d.get("tage"), dict) else {}
        self.stunden = d.get("stunden") if isinstance(d.get("stunden"), dict) else {}   # "YYYY-MM-DDTHH" -> usd (cloud)
        self.ab = str(d.get("ab") or "")
        try:
            self.seitdem = float(d.get("seitdem") or 0)
        except (TypeError, ValueError):
            self.seitdem = 0.0
        self.guthaben_alt = app.einstellungen.wert("kosten_guthaben")
        self.openrouter = abrechnung.OpenRouterVerbrauch()

    def _speichern(self):
        for tag in sorted(self.tage)[:-400]:
            del self.tage[tag]
        for std in sorted(self.stunden)[:-24 * 35]:
            del self.stunden[std]
        dateien.json_schreiben(self.pfad, {"tage": self.tage, "stunden": self.stunden, "ab": self.ab,
                                           "seitdem": self.seitdem})

    def _stunde_buchen(self, usd, cloud):
        if cloud and usd:
            k = jetzt().strftime("%Y-%m-%dT%H")
            self.stunden[k] = round(self.stunden.get(k, 0.0) + usd, 6)

    # ------------------------------------------------------------------ Euro (Anzeige) und US-Dollar (intern)
    def kurs(self):
        try:
            return max(0.1, float(self.app.einstellungen.wert("euro_kurs") or 0.86))
        except (TypeError, ValueError):
            return 0.86

    def eur(self, usd):
        return round(float(usd or 0) * self.kurs(), 6)

    def usd_von(self, eur):
        return float(eur or 0) / self.kurs()

    def _doppelt(self, usd):
        """An amount the provider reports in US dollars: Euro first, the dollars behind it."""
        return "%s (%s)" % (_geld(self.eur(usd), "€"), _geld(usd, "$"))

    def limit_usd(self):
        return self.usd_von(self.app.einstellungen.wert("kosten_limit") or 0)

    def preis(self, anbieter, modell):
        """US-Dollar je 1 Mio. Token (Eingabe, Ausgabe) oder None. Eigene Preise stehen in Euro."""
        name = (modell or "").lower().replace(".", "-")
        for zeile in (self.app.einstellungen.wert("kosten_preise") or "").splitlines():
            m = re.match(r"\s*([^=]+?)\s*=\s*([\d.,]+)\s*/\s*([\d.,]+)", zeile)
            if m and m.group(1).lower().replace(".", "-") in name:
                try:
                    return (self.usd_von(float(m.group(2).replace(",", "."))),
                            self.usd_von(float(m.group(3).replace(",", "."))))
                except ValueError:
                    continue
        if anbieter == "gemini":
            if self.app.einstellungen.alle().get("geminilive_kostenlos"):   # None without the plugin: tariff unknown
                return 0.0, 0.0
            return gemini_preis(modell, jetzt().date().isoformat())
        if anbieter == "claude":
            for teil, ein, aus in PREISE:
                if teil in name:
                    return ein, aus
        if anbieter == "openrouter":
            from jarvis.ki import anbieter as anb
            return anb.openrouter_preis(modell)
        return None

    def _monat_usd(self):
        monat = jetzt().strftime("%Y-%m")
        return sum(e.get("usd", 0) for tag, es in self.tage.items() if tag.startswith(monat)
                   for e in es.values() if not e.get("lokal"))

    def monat_usd(self):
        with self.sperre:
            return self._monat_usd()

    def buchen_fest(self, anbieter, modell, usd, cloud, ein=0, aus=0):
        """A price worked out by the caller (e.g. a picture, or a Live call with its own token prices)."""
        with self.sperre:
            self._guthaben_pruefen()
            tag = self.tage.setdefault(jetzt().date().isoformat(), {})
            e = tag.setdefault("%s|%s" % (anbieter, modell), {"ein": 0, "aus": 0, "anfragen": 0, "suchen": 0, "usd": 0.0})
            e["anfragen"] += 1
            e["ein"] += ein
            e["aus"] += aus
            e["usd"] = round(e["usd"] + usd, 6)
            e["lokal"] = not cloud
            self.seitdem = round(self.seitdem + usd, 6)
            self._stunde_buchen(usd, cloud)
            self._speichern()
        return usd

    def sperre_grund(self, anbieter, modell):
        """Leerer Text = darf senden. Sonst die Begründung, warum nicht."""
        limit = float(self.app.einstellungen.wert("kosten_limit") or 0)
        if not limit:
            return ""
        if self.preis(anbieter, modell) is None:
            return ("Kostenlimit ist gesetzt, für das Modell %s kennt Jarvis aber keinen Preis. So könnte das Limit "
                    "nicht greifen, deshalb habe ich nichts gesendet. Trag den Preis unter Kosten, Eigene Preise ein "
                    "(zum Beispiel: modellname = 1.10 / 8.60, in Euro) oder setze das Limit auf 0." % modell)
        with self.sperre:
            usd = self._monat_usd()
        if usd >= self.usd_von(limit):
            return ("Kostenlimit erreicht: Diesen Monat sind rund %.2f Euro für Cloud-KI angefallen, dein Limit "
                    "liegt bei %.2f Euro. Ich habe nichts gesendet." % (self.eur(usd), limit))
        return ""

    def buchen(self, anbieter, modell, z, cloud):
        ein, aus, suchen = int(z.get("ein") or 0), int(z.get("aus") or 0), int(z.get("suchen") or 0)
        cw, cr = int(z.get("cache_schreiben") or 0), int(z.get("cache_lesen") or 0)
        if not ein and not aus:
            return 0.0
        pr = self.preis(anbieter, modell) if cloud else (0, 0)
        usd = 0.0
        if pr:
            normal = max(0, ein - cw - cr)
            usd = (normal * pr[0] + cw * pr[0] * 1.25 + cr * pr[0] * cache_faktor(modell) + aus * pr[1]) / 1e6 \
                + suchen * SUCHE_USD
        with self.sperre:
            self._guthaben_pruefen()
            tag = self.tage.setdefault(jetzt().date().isoformat(), {})
            e = tag.setdefault("%s|%s" % (anbieter, modell), {"ein": 0, "aus": 0, "anfragen": 0, "suchen": 0, "usd": 0.0})
            e["ein"] += ein
            e["aus"] += aus
            e["anfragen"] += 1
            e["suchen"] += suchen
            if cr:
                e["cache"] = e.get("cache", 0) + cr
            e["usd"] = round(e["usd"] + usd, 6)
            e["lokal"] = not cloud
            if z.get("geschaetzt"):
                e["geschaetzt"] = True
            if cloud and not pr:
                e["ohne_preis"] = True
            self.seitdem = round(self.seitdem + usd, 6)
            self._stunde_buchen(usd, cloud)
            self._speichern()
        return usd

    def _guthaben_pruefen(self):
        """Neues Guthaben eingetragen: ab jetzt wird davon abgezogen."""
        g = self.app.einstellungen.wert("kosten_guthaben")
        if g != self.guthaben_alt:
            self.guthaben_alt = g
            self.ab = jetzt().strftime("%d.%m.%Y %H:%M")
            self.seitdem = 0.0

    def stand(self):
        nun = jetzt()
        d0 = nun.date()
        heute, monat = d0.isoformat(), d0.strftime("%Y-%m")

        def leer():
            return {"ein": 0, "aus": 0, "anfragen": 0, "suchen": 0, "usd": 0.0}
        h, m, lokal, modelle, ohne, gesch = leer(), leer(), leer(), {}, set(), False
        with self.sperre:
            self._guthaben_pruefen()
            for tag, eintraege in self.tage.items():
                if not tag.startswith(monat):
                    continue
                for name, e in eintraege.items():
                    ziele = [lokal] if e.get("lokal") else [m] + ([h] if tag == heute else [])
                    for zl in ziele:
                        for k in zl:
                            zl[k] += e.get(k, 0)
                    if not e.get("lokal"):
                        mo = modelle.setdefault(name.split("|", 1)[-1], leer())
                        for k in mo:
                            mo[k] += e.get(k, 0)
                        gesch = gesch or bool(e.get("geschaetzt"))
                        if e.get("ohne_preis"):
                            ohne.add(name.split("|", 1)[-1])
            seitdem, ab = self.seitdem, self.ab
            stunde_usd = self.stunden.get(nun.strftime("%Y-%m-%dT%H"), 0.0)
            heute_stunden = [self.stunden.get("%sT%02d" % (heute, s), 0.0) for s in range(24)]

            def tag_usd(t):
                return sum(e.get("usd", 0) for e in self.tage.get(t, {}).values() if not e.get("lokal"))
            woche_usd = sum(tag_usd((d0 - datetime.timedelta(days=i)).isoformat()) for i in range(d0.weekday() + 1))
            verlauf = [((d0 - datetime.timedelta(days=i)).isoformat(), tag_usd((d0 - datetime.timedelta(days=i)).isoformat()))
                       for i in range(13, -1, -1)]
        limit = float(self.app.einstellungen.wert("kosten_limit") or 0)          # Euro
        gut = float(self.app.einstellungen.wert("kosten_guthaben") or 0)         # Euro
        for e in [h, m, lokal] + list(modelle.values()):
            e["eur"] = self.eur(e["usd"])
        return {"heute": h, "monat": m, "lokal": lokal, "limit": limit, "guthaben": gut, "ab": ab, "waehrung": "EUR",
                "stunde": {"eur": self.eur(stunde_usd)}, "woche": {"eur": self.eur(woche_usd)},
                "stunden_heute": [self.eur(v) for v in heute_stunden],
                "verlauf": [{"tag": t, "eur": self.eur(v)} for t, v in verlauf],
                "kurs": self.kurs(), "rest": round(gut - self.eur(seitdem), 4) if gut else None,
                "seitdem": round(self.eur(seitdem), 4),
                "modelle": sorted((dict(v, name=k) for k, v in modelle.items()), key=lambda x: -x["usd"])[:6],
                "ohne_preis": sorted(ohne), "geschaetzt": gesch, "preise_stand": PREISE_STAND,
                "gesperrt": bool(limit and m["usd"] >= self.usd_von(limit))}

    # ------------------------------------------------------------------ per provider: billed by them, counted by Jarvis
    def _zaehlung(self):
        """Jarvis' own cloud count per provider: {id: {period: {"usd", "anfragen", "ein", "aus"}}}, German dates."""
        d0 = jetzt().date()
        heute, monat = d0.isoformat(), d0.strftime("%Y-%m")
        montag = (d0 - datetime.timedelta(days=d0.weekday())).isoformat()
        out = {}
        with self.sperre:
            for tag, eintraege in self.tage.items():
                passt = (tag == heute, montag <= tag <= heute, tag.startswith(monat), True)
                for name, e in eintraege.items():
                    if e.get("lokal"):
                        continue
                    z = out.setdefault(name.split("|", 1)[0], {p: dict(LEER) for p in ZEITRAEUME})
                    for zeitraum, drin in zip(ZEITRAEUME, passt):
                        if drin:
                            for feld in LEER:
                                z[zeitraum][feld] += e.get(feld, 0)
        return out

    def _openrouter_zeilen(self, abruf, geschaetzt):
        """Headline, visible lines, explanation (tooltip) and what OpenRouter booked (or None). Only "total" and "today"
        are taken over: week and month there start at midnight UTC and would contradict Jarvis' German dates."""
        w, fehler = abruf["werte"], abruf["fehler"]
        schaetzung = "Von Jarvis geschätzt: heute %s · gesamt %s" % (
            _geld(geschaetzt["heute"], "€"), _geld(geschaetzt["gesamt"], "€"))
        if not w:
            return "OpenRouter (laut Abrechnung): gerade nicht abrufbar. %s" % fehler, [schaetzung], [], None
        titel = "OpenRouter (laut Abrechnung): %s gesamt · heute laut Anbieter (UTC) %s" % (
            self._doppelt(w["gesamt"]), self._doppelt(w["heute"]))
        zeilen = [schaetzung]
        info = ["Nur dieser Schlüssel. Stand %s Uhr." % w["zeit"],
                "Der Tag beginnt bei OpenRouter um Mitternacht UTC, also um 1 Uhr deutscher Zeit (Sommerzeit: 2 Uhr)."]
        usd = {"gesamt": w["gesamt"], "heute_utc": w["heute"], "limit": w["limit"], "rest": w["rest"]}
        if w["limit"] is not None and w["rest"] is not None:
            je = {"daily": " (je Tag)", "weekly": " (je Woche)", "monthly": " (je Monat)"}.get(w["limit_reset"], "")
            zeilen.append("Rest am Schlüssel: %s von %s%s" % (self._doppelt(w["rest"]), self._doppelt(w["limit"]), je))
        else:
            zeilen.append("Kein Limit am Schlüssel.")
        info.append("Das Kontoguthaben steht auf openrouter.ai/settings/credits (die Abfrage braucht einen "
                    "Verwaltungsschlüssel).")
        if fehler:
            zeilen.append("Stand %s Uhr, neuer Abruf fehlgeschlagen: %s" % (w["zeit"], fehler))
        eur = {n: None if v is None else self.eur(v) for n, v in usd.items()}
        return titel, zeilen, info, {"eur": eur, "usd": usd, "stand": w["zeit"]}

    def uebersicht(self, neu=False):
        """stand() plus one entry per provider and the sums. Today, week and month are Jarvis' count (German dates);
        the total takes what the provider booked where known."""
        s = self.app.einstellungen.alle()
        zaehlung = self._zaehlung()
        abruf = self.openrouter.stand(s, neu)
        gratis = s.get("geminilive_kostenlos")                  # None: plugin not loaded, tariff unknown
        ids = ["openrouter", "gemini", "claude"]
        ids = [i for i in ids if i in zaehlung or s.get(i + "_key")] + sorted(set(zaehlung) - set(ids))
        summen = dict.fromkeys(ZEITRAEUME, 0.0)
        liste, gebucht = [], None                               # gebucht: what OpenRouter booked
        for i in ids:
            name = ANBIETER_NAMEN.get(i, i)
            z = zaehlung.get(i) or {p: dict(LEER) for p in ZEITRAEUME}
            geschaetzt = {p: self.eur(z[p]["usd"]) for p in ZEITRAEUME}
            anfragen = z["heute"]["anfragen"]
            gilt, echt = geschaetzt, None
            titel = "%s (von Jarvis geschätzt): %s diesen Monat · heute %s" % (
                name, _geld(geschaetzt["monat"], "€"), _geld(geschaetzt["heute"], "€"))
            zeilen, info = [], ["Heute von Jarvis gezählte Anfragen: %d." % anfragen]
            if i == "openrouter" and abruf:
                titel, zeilen, info, echt = self._openrouter_zeilen(abruf, geschaetzt)
                if echt:
                    gebucht = echt
                    gilt = dict(geschaetzt, gesamt=echt["eur"]["gesamt"])
            elif i == "gemini":
                titel = "Gemini (geschätzt aus Token-Zählung): %s diesen Monat · heute %s" % (
                    _geld(geschaetzt["monat"], "€"), _geld(geschaetzt["heute"], "€"))
                zeilen = ["Echte Abrechnung: Google-Cloud-Konsole, „Abrechnung“."]
                info = ["Heute gezählt: %d Buchungen, %s Token Eingabe, %s Token Ausgabe." % (
                    anfragen, _zahl(z["heute"]["ein"]), _zahl(z["heute"]["aus"])),
                    "Gerechnet mit Googles Listenpreisen, Stand %s; eigene Preise gehen vor." % PREISE_GEMINI_STAND]
                if gratis:
                    gilt = dict.fromkeys(ZEITRAEUME, 0.0)
                    titel = "Gemini: 0 € im Gratis-Tarif · Anfragen heute: %d" % anfragen
                    info = ["Gratis laut deiner Einstellung „Kostenloser Tarif“. Gezählt sind die Anfragen, die "
                            "Jarvis bucht, ohne Live-Gespräche und ohne Wert je Minute.",
                            "Das Tageskontingent setzt Google um Mitternacht Pazifik-Zeit zurück (hier meist 9 Uhr)."]
                info.append(HINWEIS_GEMINI)
            elif i == "claude":
                zeilen = ["Abrechnung nur mit Admin-Zugang abrufbar."]
                info.append(HINWEIS_CLAUDE)
            for p in ZEITRAEUME:
                summen[p] += gilt[p]
            liste.append({"id": i, "name": name, "titel": titel, "zeilen": zeilen, "info": info, "echt": echt,
                          "geschaetzt": geschaetzt, "anfragen_heute": anfragen})
        summen = {p: round(v, 6) for p, v in summen.items()}
        abgerechnet = gebucht["eur"]["gesamt"] if gebucht else 0.0
        summen.update(abrechnung=bool(gebucht), usd=gebucht["usd"]["gesamt"] if gebucht else None,
                      rest_geschaetzt=round(summen["gesamt"] - abgerechnet, 6))     # the part of the total that is estimated
        d = dict(self.stand(), anbieter=liste, summen=summen)
        live = self.app.dienste.get("live_kosten")            # plugin geminilive: calls of the last seven days
        if live:
            try:
                d["live"] = live()
            except Exception as e:                            # the overview must not break with it
                protokoll.fehler("Live-Kosten: %s" % e)
        kette = self.app.dienste.get("kette_kosten")          # chain conversations of the last seven days
        if kette:
            try:
                d["kette"] = kette()
            except Exception as e:
                protokoll.fehler("Ketten-Kosten: %s" % e)
        return d


def einrichten(app):
    k = Kosten(app)
    app.dienste["kosten"] = k
    app.route("GET", "/api/kosten", lambda a: dict(k.uebersicht(a.query.get("neu") == "1"), ok=True))
