# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul kosten: Verbrauch zählen, Monatslimit, Guthaben.

Alles, was du siehst und einträgst, ist in Euro. Die Anbieter rechnen in US-Dollar ab; Jarvis rechnet intern in
US-Dollar und rechnet mit dem eingestellten Kurs (euro_kurs) um.

Gezählt wird, was der Anbieter meldet. Meldet er nichts, wird geschätzt (3,5 Zeichen je Token) und so markiert.
Lokale KI kostet nichts, wird aber zur Übersicht mitgezählt.
Ist ein Limit gesetzt, wird für ein Cloud-Modell ohne bekannten Preis nichts gesendet: sonst würde mit 0 gerechnet
und das Limit griffe nie.
Die Übersicht stellt daneben, was der Anbieter selbst gebucht hat (nur OpenRouter, siehe jarvis/ki/abrechnung.py).
Das Limit rechnet weiter mit der eigenen Zählung.
"""
import datetime
import os
import re
import threading

from jarvis.ki import abrechnung
from jarvis.kern import dateien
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
SUCHE_USD = 0.01
ZEITRAEUME = ("heute", "woche", "monat", "gesamt")
ANBIETER_NAMEN = {"openrouter": "OpenRouter", "gemini": "Gemini", "claude": "Claude", "openai": "ChatGPT",
                  "tavily": "Tavily"}
HINWEIS_GEMINI = ("Google liefert ohne Cloud-Billing-Zugang keine Abrechnung. Selbst nachsehen: "
                  "aistudio.google.com/usage")
HINWEIS_CLAUDE = ("Abrechnung nicht abrufbar: Anthropic verlangt dafür einen Admin-Zugang einer Organisation. "
                  "Selbst nachsehen: platform.claude.com")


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
            k = datetime.datetime.now().strftime("%Y-%m-%dT%H")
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
        if anbieter == "claude":
            for teil, ein, aus in PREISE:
                if teil in name:
                    return ein, aus
        if anbieter == "openrouter":
            from jarvis.ki import anbieter as anb
            return anb.openrouter_preis(modell)
        return None

    def _monat_usd(self):
        monat = datetime.date.today().strftime("%Y-%m")
        return sum(e.get("usd", 0) for tag, es in self.tage.items() if tag.startswith(monat)
                   for e in es.values() if not e.get("lokal"))

    def monat_usd(self):
        with self.sperre:
            return self._monat_usd()

    def buchen_fest(self, anbieter, modell, usd, cloud):
        """Fester Preis statt Token (z. B. ein Bild)."""
        with self.sperre:
            self._guthaben_pruefen()
            tag = self.tage.setdefault(datetime.date.today().isoformat(), {})
            e = tag.setdefault("%s|%s" % (anbieter, modell), {"ein": 0, "aus": 0, "anfragen": 0, "suchen": 0, "usd": 0.0})
            e["anfragen"] += 1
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
            tag = self.tage.setdefault(datetime.date.today().isoformat(), {})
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
            self.ab = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
            self.seitdem = 0.0

    def stand(self):
        heute, monat = datetime.date.today().isoformat(), datetime.date.today().strftime("%Y-%m")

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
            jetzt = datetime.datetime.now()
            stunde_usd = self.stunden.get(jetzt.strftime("%Y-%m-%dT%H"), 0.0)
            heute_stunden = [self.stunden.get("%sT%02d" % (heute, s), 0.0) for s in range(24)]

            def tag_usd(t):
                return sum(e.get("usd", 0) for e in self.tage.get(t, {}).values() if not e.get("lokal"))
            d0 = datetime.date.today()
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
        """Jarvis' own cloud count per provider: {id: {period: {"usd", "anfragen"}}}, local dates."""
        d0 = datetime.date.today()
        heute, monat = d0.isoformat(), d0.strftime("%Y-%m")
        montag = (d0 - datetime.timedelta(days=d0.weekday())).isoformat()
        out = {}
        with self.sperre:
            for tag, eintraege in self.tage.items():
                passt = (tag == heute, montag <= tag <= heute, tag.startswith(monat), True)
                for name, e in eintraege.items():
                    if e.get("lokal"):
                        continue
                    z = out.setdefault(name.split("|", 1)[0], {p: {"usd": 0.0, "anfragen": 0} for p in ZEITRAEUME})
                    for zeitraum, drin in zip(ZEITRAEUME, passt):
                        if drin:
                            z[zeitraum]["usd"] += e.get("usd", 0)
                            z[zeitraum]["anfragen"] += e.get("anfragen", 0)
        return out

    def _openrouter_zeilen(self, abruf, geschaetzt):
        """Headline, visible lines, explanation (tooltip) and the billed numbers in US dollars (or None)."""
        w, fehler = abruf["werte"], abruf["fehler"]
        schaetzung = "Von Jarvis geschätzt: heute %s · gesamt %s" % (
            _geld(geschaetzt["heute"], "€"), _geld(geschaetzt["gesamt"], "€"))
        if not w:
            return "OpenRouter (laut Abrechnung): gerade nicht abrufbar. %s" % fehler, [schaetzung], [], None
        dollar = {p: _geld(w[p], "$") for p in ZEITRAEUME}
        titel = "OpenRouter (laut Abrechnung): %s gesamt · heute %s" % (dollar["gesamt"], dollar["heute"])
        zeilen = ["Woche %s · Monat %s" % (dollar["woche"], dollar["monat"]), schaetzung]
        info = ["Gesamt ≈ %s." % _geld(self.eur(w["gesamt"]), "€"),
                "Nur dieser Schlüssel. Tag, Woche und Monat nach UTC. Stand %s Uhr." % w["zeit"]]
        if w["limit"] is not None and w["rest"] is not None:
            je = {"daily": " (je Tag)", "weekly": " (je Woche)", "monthly": " (je Monat)"}.get(w["limit_reset"], "")
            zeilen.append("Rest am Schlüssel: %s von %s%s" % (_geld(w["rest"], "$"), _geld(w["limit"], "$"), je))
        else:
            zeilen.append("Kein Limit am Schlüssel.")
        info.append("Das Kontoguthaben steht auf openrouter.ai/settings/credits (die Abfrage braucht einen "
                    "Verwaltungsschlüssel).")
        if fehler:
            zeilen.append("Stand %s Uhr, neuer Abruf fehlgeschlagen: %s" % (w["zeit"], fehler))
        return titel, zeilen, info, w

    def uebersicht(self, neu=False):
        """stand() plus one entry per provider and the sums: billed numbers where known, else Jarvis' count."""
        s = self.app.einstellungen.alle()
        zaehlung = self._zaehlung()
        abruf = self.openrouter.stand(s, neu)
        gratis = s.get("geminilive_kostenlos")                  # None: plugin not loaded, tariff unknown
        ids = ["openrouter", "gemini", "claude"]
        ids = [i for i in ids if i in zaehlung or s.get(i + "_key")] + sorted(set(zaehlung) - set(ids))
        summen = dict.fromkeys(ZEITRAEUME, 0.0)
        liste, abrechnung_dabei = [], False
        for i in ids:
            name = ANBIETER_NAMEN.get(i, i)
            z = zaehlung.get(i) or {p: {"usd": 0.0, "anfragen": 0} for p in ZEITRAEUME}
            geschaetzt = {p: self.eur(z[p]["usd"]) for p in ZEITRAEUME}
            anfragen = z["heute"]["anfragen"]
            gilt, echt = geschaetzt, None
            titel = "%s (von Jarvis geschätzt): %s diesen Monat · heute %s" % (
                name, _geld(geschaetzt["monat"], "€"), _geld(geschaetzt["heute"], "€"))
            zeilen, info = [], ["Heute von Jarvis gezählte Anfragen: %d." % anfragen]
            if i == "openrouter" and abruf:
                titel, zeilen, info, w = self._openrouter_zeilen(abruf, geschaetzt)
                if w:
                    echt = {"usd": {p: w[p] for p in ZEITRAEUME}, "limit": w["limit"], "rest": w["rest"],
                            "stand": w["zeit"]}
                    gilt, abrechnung_dabei = {p: self.eur(w[p]) for p in ZEITRAEUME}, True
            elif i == "gemini":
                zeilen = ["Google liefert keine Abrechnung."]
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
        return dict(self.stand(), anbieter=liste,
                    summen=dict({p: round(v, 6) for p, v in summen.items()}, abrechnung=abrechnung_dabei))


def einrichten(app):
    k = Kosten(app)
    app.dienste["kosten"] = k
    app.route("GET", "/api/kosten", lambda a: dict(k.uebersicht(a.query.get("neu") == "1"), ok=True))
