# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Weather for any place: sentence parsing, forecast days, the chat commands and the agent tool."""
import datetime
import shutil
import tempfile
import threading
import unittest
import urllib.parse
from unittest import mock

from test_chat import ChatBasis

from jarvis.agenten import schleife
from jarvis.module import befehle, wetter

SONNTAG = datetime.date(2026, 11, 29)


class Saetze(unittest.TestCase):
    def test_ort(self):
        for satz, ort in (("Wetter in München", "München"), ("wie ist das wetter in münchen morgen?", "münchen"),
                          ("Wetter in Vaihingen an der Enz am Samstag", "Vaihingen an der Enz"),
                          ("Regnet es in Frankfurt am Main?", "Frankfurt am Main"),
                          ("Wie wird für morgen das Wetter in Bad Homburg vor der Höhe", "Bad Homburg vor der Höhe"),
                          ("Brauche ich in Hamburg eine Jacke", "Hamburg"), ("Wetter für Weil der Stadt bitte", "Weil der Stadt"),
                          ("Wetter in 71665 Vaihingen", "71665 Vaihingen"), ("Wetter in New York heute Abend", "New York"),
                          ("Wetter in Den Haag", "Den Haag"), ("Regnet es in Ulm, was meinst du?", "Ulm")):
            self.assertEqual(wetter.ort_aus_satz(satz)[0], ort, satz)

    def test_kein_ort(self):
        for satz in ("Wie ist das Wetter?", "Brauche ich bei Regen eine Jacke?", "Wetter in den nächsten Tagen",
                     "Wie kalt ist es in zwei Stunden draußen", "Wetter in 3 Tagen", "Regnet es bei uns?",
                     "Wird es in der Nacht Schnee geben?", "Wie warm ist es in meinem Büro, Temperatur?"):
            self.assertEqual(wetter.ort_aus_satz(satz), ("", False), satz)

    def test_in_gilt_als_sicher(self):
        self.assertTrue(wetter.ort_aus_satz("Wetter in Ulm")[1])
        self.assertFalse(wetter.ort_aus_satz("Wetter für Ulm")[1])

    def test_tag_aus_satz(self):
        for satz, tag in (("Wetter morgen", "morgen"), ("Wie ist das Wetter heute Morgen", ""), ("Guten Morgen", ""),
                          ("Regnet es übermorgen?", "übermorgen"), ("Wetter morgen früh", "morgen"),
                          ("Wetter am Samstag", "samstag"), ("Wetter nächsten Montag", "nächsten montag"),
                          ("Regnet es am Montagmorgen", "montag"), ("Wie ist das Wetter?", "")):
            self.assertEqual(wetter.tag_aus_satz(satz), tag, satz)

    def test_mehrere_tage(self):
        for satz, tag in (("Soll es in den nächsten Tagen regnen?", "woche"), ("Wie warm wird es diese Woche?", "woche"),
                          ("Regnet es die nächsten drei Tage?", "woche"), ("Wetter für die nächsten 3 Tage", "woche"),
                          ("Wird es am Wochenende kalt?", "wochenende"), ("Wettervorhersage für Montag", "montag"),
                          ("Wettervorhersage für morgen", "morgen"), ("Wetter nächsten Montag", "nächsten montag")):
            self.assertEqual(wetter.tag_aus_satz(satz), tag, satz)
        for wort in ("woche", "Wochenende", "nächste Tage", "7 Tage", "Tage", "vorhersage"):
            self.assertTrue(wetter.zeitraum(wort), wort)
        for wort in ("", "heute", "morgen", "Samstag", "2026-12-01"):
            self.assertEqual(wetter.zeitraum(wort), "", wort)

    def test_regenfragen_werden_erkannt(self):
        for satz in ("Kannst du mir sagen, ob es in den nächsten Tagen in Vaihingen an der Enz regnen soll?",
                     "Wird es am Wochenende kalt?", "Brauche ich morgen einen Schirm?", "Wie warm wird es heute?",
                     "Gibt es Frost?", "Schneit es morgen?", "Ist es windig?", "Wie viel Niederschlag kommt?"):
            self.assertTrue(befehle.WETTER_RE.search(satz.lower()), satz)
        for satz in ("Mach den Bildschirm heller", "Was ist die Regel dafür?", "Wie wird es mit dem Projekt?",
                     "Erzähl mir was über warme Küche"):
            self.assertIsNone(befehle.WETTER_RE.search(satz.lower()), satz)

    def test_ort_aus_suchworten(self):
        for begriff, ort in (("Wetter Vaihingen an der Enz Vorhersage", "Vaihingen an der Enz"),
                             ("Regenwahrscheinlichkeit Frankfurt am Main morgen", "Frankfurt am Main"),
                             ("Wetter in Ulm am Wochenende", "Ulm"), ("Wetterbericht heute", ""),
                             ("Wettervorhersage 71665 Vaihingen an der Enz Dezember", "71665 Vaihingen an der Enz"),
                             ("München Wetter 7 Tage", "München")):
            self.assertEqual(wetter.ort_aus_suche(begriff), ort, begriff)

    def test_tag_versatz(self):
        for tag, erwartet in (("", (0, "")), (None, (0, "")), ("heute", (0, "")), ("Morgen", (1, "morgen")),
                              ("übermorgen", (2, "übermorgen")), ("montag", (1, "am Montag")),
                              ("Samstag", (6, "am Samstag")), ("sonnabend", (6, "am Samstag")), ("sonntag", (0, "")),
                              ("nächsten Sonntag", (7, "am Sonntag")), ("2026-12-01", (2, "am Dienstag"))):
            self.assertEqual(wetter.tag_versatz(tag, SONNTAG), erwartet, tag)
        for schlecht in ("irgendwann", "2026-12-24", "2026-11-01"):
            with self.assertRaises(ValueError, msg=schlecht):
                wetter.tag_versatz(schlecht, SONNTAG)

    def test_ort_befehl(self):
        for satz, ort in (("Stell den Wetter-Ort auf Ulm", "Ulm"), ("stelle bitte den wetterort auf münchen um", "münchen"),
                          ("Jarvis, ändere den Wetter Ort zu Frankfurt am Main!", "Frankfurt am Main"),
                          ("Wetterort auf Stuttgart ändern", "Stuttgart"),
                          ("Kannst du den Wetter-Ort auf Berlin stellen?", "Berlin")):
            self.assertEqual(wetter.ort_befehl(satz), ort, satz)
        for satz in ("Wie stelle ich den Wetter-Ort auf Ulm?", "Stell den Wetter-Ort nicht um",
                     "Stell den Timer auf 5 Minuten", "Wetter in Ulm"):
            self.assertIsNone(wetter.ort_befehl(satz), satz)


class Vorschau(unittest.TestCase):
    """Weather codes (WMO) and the short forecast for the widget."""

    def test_codes(self):
        for code, symbol in ((0, "sonne"), (1, "sonne"), (2, "wolkig"), (3, "bedeckt"), (45, "nebel"), (48, "nebel"),
                             (51, "regen"), (57, "regen"), (61, "regen"), (67, "regen"), (71, "schnee"), (77, "schnee"),
                             (80, "regen"), (82, "regen"), (85, "schnee"), (86, "schnee"), (95, "gewitter"),
                             (96, "gewitter"), (99, "gewitter"), (4, "wolkig"), (None, "wolkig")):
            self.assertEqual(wetter.symbol_fuer(code)[1], symbol, code)

    def test_nacht(self):
        self.assertEqual(wetter.symbol_fuer(0, False), ("klar", "mond"))
        self.assertEqual(wetter.symbol_fuer(1, False)[1], "mond")
        self.assertEqual(wetter.symbol_fuer(61, False)[1], "regen")

    def test_stunden(self):
        zeiten = ["2026-11-30T%02d:00" % h for h in range(12, 24)]
        stunden = {"time": zeiten, "temperature_2m": [4.6] * 3 + [None] + [2.2] * 8, "weather_code": [0] * 12,
                   "precipitation_probability": [10] * 5, "is_day": [1] * 4 + [0] * 8}
        out = wetter.stunden_vorschau(stunden, "2026-11-30T13:15", 4)
        self.assertEqual([s["zeit"] for s in out], ["14:00", "16:00", "17:00", "18:00"], "only coming hours with a value")
        self.assertEqual((out[0]["temp"], out[0]["hell"], out[0]["symbol"], out[0]["regen"]), (5, True, "sonne", 10))
        self.assertEqual((out[1]["temp"], out[1]["hell"], out[1]["symbol"]), (2, False, "mond"))
        self.assertIsNone(out[3]["regen"], "a short series is no error")
        self.assertEqual(len(wetter.stunden_vorschau(stunden, "")), wetter.STUNDEN)
        self.assertEqual(wetter.stunden_vorschau({}, "2026-11-30T13:15"), [])

    def test_tage(self):
        out = wetter.tage_vorschau({"time": ["2026-11-30", "2026-12-01"], "weather_code": [3, 95],
                                    "temperature_2m_max": [8.4, None], "temperature_2m_min": [1.6]})
        self.assertEqual((out[0]["code"], out[0]["symbol"], out[0]["tmax"], out[0]["tmin"]), (3, "bedeckt", 8, 2))
        self.assertEqual((out[1]["symbol"], out[1]["tmax"], out[1]["tmin"], out[1]["regen"]), ("gewitter", None, None, None))
        self.assertEqual(wetter.tage_vorschau({}), [])


class Abruf(ChatBasis):
    def setUp(self):
        ChatBasis.setUp(self)
        self.einstellen(ort="Vaihingen an der Enz", websuche=False)
        self.w = self.app.dienste["wetter"]
        self.befehle = self.app.dienste["befehle"]
        self.heute = datetime.date.today()
        self.orte = {"münchen": "München", "ulm": "Ulm", "vaihingen an der enz": "Vaihingen an der Enz",
                     "vaihingen": "Vaihingen", "berlin": "Berlin"}
        self.gesucht, self.abrufe = [], []
        alt = wetter.netz.json_anfrage
        self.addCleanup(setattr, wetter.netz, "json_anfrage", alt)

        def antwort(url, **kw):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if url.startswith(wetter.GEO_URL):
                name = q["name"][0]
                self.gesucht.append(name)
                fund = self.orte.get(name.lower())
                return {"results": [{"latitude": 48.1, "longitude": 11.5, "name": fund}]} if fund else {}
            self.abrufe.append(q)
            tage = [(self.heute + datetime.timedelta(days=i)).isoformat() for i in range(8)]
            stunden = ["%sT%02d:00" % (tage[0], h) for h in range(24)]
            return {"current": {"time": tage[0] + "T14:30", "temperature_2m": 7.4, "apparent_temperature": 4.1,
                                "weather_code": 3, "wind_speed_10m": 12, "is_day": 1},
                    "hourly": {"time": stunden, "temperature_2m": [6.0] * 24, "weather_code": [71] * 24,
                               "precipitation_probability": [30] * 24, "is_day": [1] * 17 + [0] * 7},
                    "daily": {"time": tage, "weather_code": [3] + [61] * 7, "temperature_2m_max": list(range(9, 17)),
                              "precipitation_sum": [0.2] + [2.4] * 7,
                              "temperature_2m_min": list(range(8)), "precipitation_probability_max": [40] + [80] * 7,
                              "wind_speed_10m_max": [20] * 8}}
        wetter.netz.json_anfrage = antwort

    def test_jetzt_wie_bisher_fuer_den_wohnort(self):
        r = self.w.jetzt()
        self.assertEqual((r["ort"], r["temp"], r["tmax"], r["tmin"], r["regen"]), ("Vaihingen an der Enz", 7, 9, 0, 40))
        self.assertNotIn("tage", r)
        self.assertEqual(self.abrufe[0]["forecast_days"], ["8"])

    def test_schnittstelle_mit_code_tag_und_vorschau(self):
        s, _, r = self.get("/api/wetter")
        self.assertEqual(s, 200)
        self.assertEqual((r["ok"], r["code"], r["hell"], r["symbol"]), (True, 3, True, "bedeckt"))
        self.assertNotIn("tag", r, "\"tag\" names the day of a forecast, not day or night")
        self.assertEqual([x["zeit"] for x in r["stunden"]][:3], ["15:00", "16:00", "17:00"])
        self.assertEqual((len(r["stunden"]), r["stunden"][2]["hell"], r["stunden"][2]["symbol"]), (8, False, "schnee"))
        self.assertEqual([t["datum"] for t in r["vorschau"]],
                         [(self.heute + datetime.timedelta(days=i)).isoformat() for i in (1, 2, 3)])
        self.assertEqual((r["vorschau"][0]["code"], r["vorschau"][0]["symbol"]), (61, "regen"))
        self.assertIn("is_day", self.abrufe[0]["hourly"][0])

    def test_anderer_ort_und_vorhersage(self):
        r = self.w.jetzt("München", "morgen")
        self.assertEqual((r["ort"], r["tag"], r["text"], r["tmax"], r["tmin"], r["regen"]),
                         ("München", "morgen", "leichter Regen", 10, 1, 80))
        self.assertEqual(r["datum"], (self.heute + datetime.timedelta(days=1)).isoformat())
        self.assertIn("Wettervorhersage für München morgen", wetter.satz(r))
        self.assertTrue(wetter.kurzsatz(r).startswith("In München morgen: leichter Regen, 1 bis 10 Grad."))
        self.assertEqual(self.w.jetzt("München")["temp"], 7)
        self.assertEqual(len(self.abrufe), 1, "one download serves today and the forecast")

    def test_postleitzahl_und_unbekannter_ort(self):
        self.assertEqual(self.w.jetzt("71665 Vaihingen")["ort"], "Vaihingen")
        self.assertEqual(self.gesucht, ["71665 Vaihingen", "Vaihingen"])
        r = self.w.jetzt("Xyzhausen")
        self.assertTrue(r["unbekannt"])
        self.assertIn("nicht gefunden", r["fehler"])
        self.assertIn("nicht abrufbar", wetter.satz(r))

    def test_befehl_wetter_in_ort(self):
        e = self.befehle.erkennen("Wetter in München", self.app.einstellungen.alle())
        self.assertEqual(e.aktionen[0]["typ"], "wetter")
        self.assertEqual(e.aktionen[0]["wetter"]["ort"], "München")
        self.assertEqual(e.kurz, "In München sind es 7 Grad, bedeckt. Heute 0 bis 9 Grad.")
        self.assertEqual(self.app.einstellungen.wert("ort"), "Vaihingen an der Enz")

    def test_befehl_vorhersage_ohne_temperatur_karte(self):
        e = self.befehle.erkennen("Regnet es morgen in Ulm?", self.app.einstellungen.alle())
        self.assertEqual(e.aktionen[0]["typ"], "wetter_vorschau")
        self.assertIn("In Ulm morgen", e.kurz)

    def test_befehl_fuer_ohne_ort_nimmt_den_wohnort(self):
        e = self.befehle.erkennen("Ist das Wetter gut für Gartenarbeit?", self.app.einstellungen.alle())
        self.assertEqual(e.aktionen[0]["wetter"]["ort"], "Vaihingen an der Enz")
        e = self.befehle.erkennen("Wetter in Xyzhausen", self.app.einstellungen.alle())
        self.assertIn("nicht gefunden", e.aktionen[0]["wetter"]["fehler"], "a named place is never swapped silently")

    def test_wetter_ort_umstellen(self):
        ev = self.chat("Stell den Wetter-Ort auf ulm")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Der Wetter-Ort ist jetzt Ulm.")
        self.assertEqual(self.app.einstellungen.wert("ort"), "Ulm")
        self.assertEqual(self.ki.an("/api/chat"), [], "no AI needed")
        ev = self.chat("Stell den Wetter-Ort auf Xyzhausen")
        self.assertIn("finde ich nicht", self.typ(ev, "fertig")[0]["text"])
        self.assertEqual(self.app.einstellungen.wert("ort"), "Ulm")

    def test_strikt_lokal(self):
        self.einstellen(strikt_lokal=True)
        self.assertIn("Strikt lokal", self.w.jetzt("München", "morgen")["fehler"])
        self.assertEqual((self.gesucht, self.abrufe), ([], []))
        self.assertEqual(self.w.ort_setzen("Ulm"), "Der Wetter-Ort ist jetzt Ulm.")
        self.assertEqual(self.gesucht, [])

    def test_vorhersage_ueber_mehrere_tage(self):
        r = self.w.jetzt("München", "woche")
        self.assertEqual((r["ort"], r["tag"], len(r["mehrere"])), ("München", "in den nächsten Tagen", 7))
        self.assertEqual([t["name"] for t in r["mehrere"][:2]], ["heute", "morgen"])
        text = wetter.satz(r)
        for teil in ("Wettervorhersage für München in den nächsten Tagen", "heute (", "morgen (",
                     "Regenwahrscheinlichkeit 80 Prozent", "2,4 mm Niederschlag", "eine Websuche ist dafür nicht nötig"):
            self.assertIn(teil, text)
        kurz = wetter.kurzsatz(r)
        self.assertIn("Niederschlag wahrscheinlich: morgen leichter Regen, 80 Prozent, 2,4 Millimeter", kurz)
        self.assertIn("Temperaturen von 0 bis 15 Grad", kurz)
        self.assertEqual(len(self.w.jetzt("München", "nächste 3 Tage")["mehrere"]), 4)
        ende = self.w.jetzt("München", "wochenende")["mehrere"]
        self.assertTrue(1 <= len(ende) <= 2)
        self.assertTrue(all(datetime.date.fromisoformat(t["datum"]).weekday() >= 5 for t in ende))
        self.assertIn("precipitation_sum", self.abrufe[0]["daily"][0])
        trocken = dict(r, mehrere=[dict(t, regen=10, menge=0.0) for t in r["mehrere"]])
        self.assertIn("eher trocken", wetter.kurzsatz(trocken))

    def test_die_frage_landet_beim_wetter_nicht_bei_der_suche(self):
        self.einstellen(websuche=True, sparmodus=False)
        with mock.patch.object(self.app.dienste["websuche"], "suchen") as suchen:
            self.chat("Kannst du mir sagen, ob es in den nächsten Tagen in Vaihingen an der Enz regnen soll?")
        suchen.assert_not_called()
        system = self.ki.an("/api/chat")[0]["body"]["messages"][0]["content"]
        self.assertIn("Wettervorhersage für Vaihingen an der Enz in den nächsten Tagen", system)
        self.assertIn("Für Wetter nie Webseiten suchen", system)

    def test_verlangte_wettersuche_wird_zur_vorhersage(self):
        self.einstellen(websuche=True, sparmodus=False)
        self.ki.folge = {"/api/chat": ["[suche: Wetter Vaihingen Enz Vorhersage]", "Morgen regnet es."]}
        with mock.patch.object(self.app.dienste["websuche"], "suchen") as suchen:
            ev = self.chat("Sag mir mal, wie das draussen so wird")
        suchen.assert_not_called()
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Morgen regnet es.")
        self.assertIn("Wetter von Open-Meteo statt Websuche", [e.get("text") for e in self.typ(ev, "aktion")])
        self.assertIn("Wettervorhersage für Vaihingen an der Enz",
                      self.ki.an("/api/chat")[1]["body"]["messages"][0]["content"])

    def test_andere_suchen_bleiben_suchen(self):
        for begriff in ("Wetterstation kaufen", "Regenjacke Preis", "Wetter Berlin letzte Woche",
                        "Backofen Temperatur Pizza", "Wetter Xyzhausen"):
            self.assertIsNone(self.w.statt_suche(begriff), begriff)

    def test_werkzeug_mit_ort_und_tag(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-test-wetter-")
        self.addCleanup(shutil.rmtree, ordner, ignore_errors=True)
        ktx = schleife.Kontext(self.app, self.app.einstellungen.alle(), lambda e: None, True, ordner)
        lauf = schleife.Lauf(self.app, ktx.s, "gemini", "x", ktx.senden, ktx, {}, threading.Event(), [])
        self.assertIn("Wetter in Vaihingen an der Enz jetzt", lauf.werkzeug(1, "wetter", {}, ""))
        self.assertIn("Wettervorhersage für München übermorgen",
                      lauf.werkzeug(2, "wetter", {"ort": "München", "tag": "übermorgen"}, ""))
        self.assertIn("nicht abrufbar", lauf.werkzeug(3, "wetter", {"tag": "in drei Jahren"}, ""))
        self.assertFalse(ktx.fremd)


if __name__ == "__main__":
    unittest.main()
