# Kalender plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Plugin „Kalender“ in a real Jarvis: the setting with the secret address, reading the feed (from a pretend calendar
on this PC), the cache, honest errors that never show the address, „Strikt lokal“ and https, the tool `termine` (days
in a sentence, search, the answer text) and who gets it (never a cloud AI unless allowed), the routes for the widget.
Nothing reaches the internet."""
import datetime as dt
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import helfer
from helfer import WURZEL, ServerTest
from jarvis import VERSION
from jarvis.agenten.schleife import Kontext
from jarvis.agenten.werkzeuge import REGISTER, WerkzeugFehler
from jarvis.app import App
from jarvis.kern import plugins as plugins_mod

PLUGIN = os.path.join(WURZEL, "plugins", "kalender")
NODE = shutil.which("node")
GEHEIM = "a1b2c3d4e5f6geheim"            # stands for the secret part of a real address
D = dt.datetime

FEED = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//DE
X-WR-CALNAME:Ralph
BEGIN:VEVENT
UID:1
SUMMARY:Lieferung Uferbar
LOCATION:Vaihingen an der Enz
DTSTART:20261202T090000Z
DTEND:20261202T100000Z
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:Termin mit Daniel
DESCRIPTION:Baustelle besprechen. %s
CATEGORIES:MPS
DTSTART:20261210T140000Z
DURATION:PT1H
END:VEVENT
BEGIN:VEVENT
UID:3
SUMMARY:Training
DTSTART:20261201T170000Z
DURATION:PT90M
RRULE:FREQ=WEEKLY;BYDAY=TU
END:VEVENT
BEGIN:VEVENT
UID:4
SUMMARY:Urlaub
DTSTART;VALUE=DATE:20261204
DTEND;VALUE=DATE:20261207
END:VEVENT
BEGIN:VEVENT
UID:5
SUMMARY:Steuerberater
DTSTART:20261215T080000Z
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n") % ("x" * 400)


class ScheinKalender(object):
    """A calendar server on this PC: path -> (status, body, extra headers). Counts the requests."""
    def __init__(self):
        self.antworten, self.abrufe = {}, []
        schein = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                schein.abrufe.append(self.path)
                status, body, kopf = schein.antworten.get(self.path, (404, b"nicht da", {}))
                self.send_response(status)
                for k, v in kopf.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, pfad):
        return "http://127.0.0.1:%d%s" % (self.port, pfad)

    def stopp(self):
        self.srv.shutdown()
        self.srv.server_close()


def _app_mit_plugin(daten, module):
    plugins_mod.Plugins(daten, VERSION).schalten("kalender", True, True)
    return App(daten, module=module, plugins=True)


class Fall(ServerTest):
    module = ("system", "geraete")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="jarvis-kalender-")
        shutil.copytree(PLUGIN, os.path.join(cls.tmp, "plugins", "kalender"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        cls.umgebung = mock.patch.dict(os.environ, {"JARVIS_PLUGINS": os.path.join(cls.tmp, "plugins")})
        cls.umgebung.start()
        cls.schein = ScheinKalender()
        with mock.patch.object(helfer, "App", _app_mit_plugin):
            super().setUpClass()
        cls.k = cls.app.dienste["kalender"]
        cls.modul = cls.app.plugins.geladen["kalender"]["modul"]

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.schein.stopp()
        cls.umgebung.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.schein.antworten = {"/ical/" + GEHEIM + ".ics": (200, FEED.encode("utf-8"), {"Content-Type": "text/calendar"})}
        self.schein.abrufe = []
        self.k.cache.clear()
        self.k.now = lambda: D(2026, 12, 1, 9, 0)
        self.uhr = [1_000_000.0]
        self.k.clock = lambda: self.uhr[0]
        self.einstellen(kalender_an=True, kalender_quellen="Privat = " + self.schein.url("/ical/" + GEHEIM + ".ics"),
                        kalender_tage=14, kalender_cloud=False, strikt_lokal=False)

    def einstellen(self, **werte):
        fehler, _ = self.app.einstellungen.aendern(werte)
        self.assertFalse(fehler)

    def ktx(self, cloud=False):
        return Kontext(self.app, self.app.einstellungen.alle(), lambda *a: None, cloud, self.tmp)

    def frage(self, **a):
        return REGISTER["termine"].funktion(self.ktx(), {k: str(v) for k, v in a.items()})


class Einstellungen(Fall):
    def test_adresse_ist_geheim(self):
        o = self.app.einstellungen.optionen
        self.assertTrue(o["kalender_quellen"].geheim)
        self.assertFalse(o["kalender_an"].standard)
        self.assertFalse(o["kalender_cloud"].standard)
        self.assertEqual(o["kalender_cloud"].gruppe, "datenschutz")
        self.assertEqual(o["kalender_tage"].standard, 14)
        with open(os.path.join(self.daten, "einstellungen.json"), encoding="utf-8") as f:
            self.assertNotIn(GEHEIM, f.read())
        with open(os.path.join(self.daten, "schluessel.json"), encoding="utf-8") as f:
            self.assertIn(GEHEIM, f.read())
        self.assertNotIn(GEHEIM, json.dumps(self.app.einstellungen.oeffentlich()))
        s, _, j = self.get("/api/einstellungen")
        self.assertNotIn(GEHEIM, json.dumps(j))

    def test_quellen_lesen(self):
        q, p = self.modul.parse_sources("Privat = https://kalender.digital/a?x=1; RBE=webcal://kalender.digital/b\n"
                                        "https://example.org/c.ics;Privat = https://x.example/d;  ;kaputt")
        self.assertEqual(q, [("Privat", "https://kalender.digital/a?x=1"), ("RBE", "https://kalender.digital/b"),
                             ("Kalender", "https://example.org/c.ics"), ("Privat 2", "https://x.example/d")])
        self.assertEqual(len(p), 1)
        q, p = self.modul.parse_sources("Geheim = https://nutzer:pw@kalender.example/" + GEHEIM)
        self.assertEqual(q, [])
        self.assertNotIn(GEHEIM, " ".join(p))
        self.assertEqual(self.modul.parse_sources(""), ([], []))

    def test_plugin_ist_geladen(self):
        with open(os.path.join(PLUGIN, "plugin.json"), encoding="utf-8") as f:
            info = json.load(f)
        self.assertEqual(info["id"], "kalender")
        self.assertEqual(info["zentrale"], ["kalender.js"])
        self.assertIn("kalender", self.app.plugins.geladen)
        w = REGISTER["termine"]
        self.assertEqual(w.risiko, "lesen")
        self.assertTrue(w.fremd and w.nur_lokal)


class Abruf(Fall):
    def test_termine_im_widget(self):
        s, _, j = self.get("/api/plugin/kalender/termine")
        self.assertEqual(s, 200)
        self.assertTrue(j["an"])
        self.assertFalse(j["hinweis"])
        self.assertEqual(j["heute"], "2026-12-01")
        titel = [(t["titel"], t["start"]) for t in j["termine"]]
        self.assertEqual(titel, [("Training", "2026-12-01T18:00"), ("Lieferung Uferbar", "2026-12-02T10:00"),
                                 ("Urlaub", "2026-12-04"), ("Training", "2026-12-08T18:00"),
                                 ("Termin mit Daniel", "2026-12-10T15:00")])      # 14 days: the 15th is outside
        urlaub = next(t for t in j["termine"] if t["titel"] == "Urlaub")
        self.assertTrue(urlaub["ganztag"])
        self.assertEqual(urlaub["ende"], "2026-12-07")
        daniel = next(t for t in j["termine"] if t["titel"] == "Termin mit Daniel")
        self.assertEqual(daniel["unterkalender"], "MPS")
        self.assertNotIn("notiz", daniel)                       # the widget does not need the notes
        self.assertNotIn(GEHEIM, json.dumps(j))
        s, _, j = self.get("/api/plugin/kalender/termine?von=2026-12-10&tage=1")
        self.assertEqual([t["titel"] for t in j["termine"]], ["Termin mit Daniel"])
        self.assertEqual(self.get("/api/plugin/kalender/termine?von=morgen")[0], 400)

    def test_aus_und_ohne_adresse(self):
        self.einstellen(kalender_an=False)
        j = self.get("/api/plugin/kalender/termine")[2]
        self.assertFalse(j["an"])
        self.assertIn("aus", j["hinweis"])
        self.assertEqual(j["termine"], [])
        self.einstellen(kalender_an=True, kalender_quellen="")
        self.assertIn("Noch keine Kalender-Adresse", self.get("/api/plugin/kalender/termine")[2]["hinweis"])
        self.assertEqual(self.schein.abrufe, [])

    def test_zwischenspeicher_und_neu_laden(self):
        self.get("/api/plugin/kalender/termine")
        self.get("/api/plugin/kalender/termine")
        self.assertEqual(len(self.schein.abrufe), 1)
        self.uhr[0] += 601
        self.get("/api/plugin/kalender/termine")
        self.assertEqual(len(self.schein.abrufe), 2)
        s, _, j = self.post("/api/plugin/kalender/neu_laden", {})
        self.assertEqual(s, 200)
        self.assertEqual(len(self.schein.abrufe), 3)
        self.assertTrue(j["verbunden"])
        self.assertIn("Verbunden,", j["text"])
        self.assertIn("in den nächsten 30 Tagen", j["text"])
        self.assertNotIn(GEHEIM, json.dumps(j))

    def test_fehler_nennen_die_quelle_nicht_die_adresse(self):
        protokoll = []
        self.schein.antworten = {}
        with mock.patch.object(self.modul.protokoll, "fehler", lambda t, **kw: protokoll.append(t)):
            s, _, j = self.post("/api/plugin/kalender/neu_laden", {})
            self.assertFalse(j["verbunden"])
            self.assertIn("Quelle Privat: Fehler 404", j["text"])
            with self.assertRaises(WerkzeugFehler) as f:
                self.frage(von="morgen")
            self.assertIn("nicht erreichbar", str(f.exception))
            self.assertIn("Quelle Privat", str(f.exception))
            self.k.refresh(force=True)                       # the same problem again: logged once
        self.assertEqual(len(protokoll), 1)
        for text in [json.dumps(j), str(f.exception)] + protokoll:
            self.assertNotIn(GEHEIM, text)
            self.assertNotIn("127.0.0.1", text)

    def test_letzter_stand_bleibt_bei_fehler(self):
        self.assertIn("Lieferung Uferbar", self.frage(von="morgen"))
        self.schein.antworten = {}
        self.uhr[0] += 601
        text = self.frage(von="morgen")
        self.assertIn("Lieferung Uferbar", text)
        self.assertIn("Hinweis: Nicht erreichbar", text)

    def test_keine_kalenderdatei(self):
        self.schein.antworten = {"/ical/" + GEHEIM + ".ics": (200, b"<html>Anmelden</html>", {})}
        ok, text = self.k.check_text()
        self.assertFalse(ok)
        self.assertIn("keine Kalender-Datei", text)

    def test_umleitung_wird_nicht_verfolgt(self):
        ziel = self.schein.url("/anders/" + GEHEIM)
        self.schein.antworten = {"/ical/" + GEHEIM + ".ics": (302, b"", {"Location": ziel})}
        ok, text = self.k.check_text()
        self.assertFalse(ok)
        self.assertIn("Umleitungen", text)
        self.assertNotIn(GEHEIM, text)
        self.assertEqual(len(self.schein.abrufe), 1)

    def test_zu_gross(self):
        with mock.patch.object(self.modul, "MAX_BYTES", 100):
            ok, text = self.k.check_text()
        self.assertFalse(ok)
        self.assertIn("größer als 5 MB", text)

    def test_strikt_lokal_und_https(self):
        draussen = "Web = https://kalender.invalid/" + GEHEIM
        self.einstellen(kalender_quellen=draussen, strikt_lokal=True)
        ok, text = self.k.check_text()
        self.assertFalse(ok)
        self.assertIn("Strikt lokal", text)
        self.einstellen(kalender_quellen="Web = http://kalender.invalid/" + GEHEIM, strikt_lokal=False)
        ok, text = self.k.check_text()
        self.assertIn("https://", text)
        self.assertNotIn(GEHEIM, text)
        # a calendar on this PC also works with „Strikt lokal“
        self.einstellen(kalender_quellen="Privat = " + self.schein.url("/ical/" + GEHEIM + ".ics"), strikt_lokal=True)
        self.assertTrue(self.k.check_text()[0])

    def test_zwei_kalender(self):
        self.schein.antworten["/zwei.ics"] = (200, ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:x\r\nSUMMARY:Bandprobe\r\n"
                                                   "DTSTART:20261202T180000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n").encode(), {})
        self.einstellen(kalender_quellen="Privat = %s; RBE = %s" % (self.schein.url("/ical/" + GEHEIM + ".ics"),
                                                                    self.schein.url("/zwei.ics")))
        text = self.frage(von="morgen")
        self.assertIn("Lieferung Uferbar (Ort: Vaihingen an der Enz; Kalender: Privat)", text)
        self.assertIn("19:00 Bandprobe (Kalender: RBE)", text)
        j = self.get("/api/plugin/kalender/termine?tage=2")[2]
        self.assertEqual({t["quelle"]: t["farbe"] for t in j["termine"]}, {"Privat": 0, "RBE": 1})


class Werkzeug(Fall):
    def test_was_hab_ich_morgen(self):
        text = self.frage(von="morgen")
        self.assertEqual(text, "Termine Morgen (Mittwoch, 2.12.):\n- 10:00–11:00 Lieferung Uferbar (Ort: Vaihingen an der "
                               "Enz)")

    def test_heute_und_naechste_tage(self):
        text = self.frage()
        self.assertTrue(text.startswith("Termine Heute (Dienstag, 1.12.) bis Montag, 14.12.:\nHeute (Dienstag, 1.12.):\n"
                                        "- 18:00–19:30 Training"), text)
        self.assertIn("Freitag, 4.12.:\n- ganztägig bis Sonntag, 6.12. Urlaub", text)
        self.assertEqual(text.count("Training"), 2)

    def test_suche(self):
        text = self.frage(suche="daniel")
        self.assertIn("Donnerstag, 10.12.:\n- 15:00–16:00 Termin mit Daniel (Kalender: MPS; Notiz: Baustelle besprechen.", text)
        self.assertIn("…", text)                                     # the note is cut
        self.assertLess(len(text), 400)
        self.assertIn("keine Termine", self.frage(suche="Zahnarzt"))
        self.assertIn("Termin mit Daniel", self.frage(suche="baustelle"))       # notes are searched too

    def test_wochentag_und_datum(self):
        self.assertIn("Steuerberater", self.frage(von="15.12."))
        self.assertIn("9:00 Steuerberater", self.frage(von="dienstag", tage="21"))
        self.assertIn("Termine Freitag, 4.12.:\n- ganztägig bis Sonntag, 6.12. Urlaub", self.frage(von="Freitag"))
        self.assertIn("keine Termine", self.frage(von="übermorgen"))
        with self.assertRaises(WerkzeugFehler):
            self.frage(von="irgendwann")
        with self.assertRaises(WerkzeugFehler):
            self.frage(tage="viele")

    def test_feed_reicht_nicht_so_weit(self):
        text = self.frage(von="2027-03-02")
        self.assertIn("nur bis etwa 15.12.2026", text)
        self.assertIn("Training", text)                             # a series goes on nevertheless

    def test_nie_an_die_cloud_ohne_erlaubnis(self):
        w = REGISTER["termine"]
        self.assertTrue(w.verfuegbar(self.ktx(cloud=False)))
        self.assertFalse(w.verfuegbar(self.ktx(cloud=True)))
        self.einstellen(kalender_cloud=True)
        self.assertTrue(w.verfuegbar(self.ktx(cloud=True)))
        self.einstellen(kalender_an=False)
        self.assertFalse(w.verfuegbar(self.ktx(cloud=False)))

    def test_tage_aus_dem_satz(self):
        heute = dt.date(2026, 12, 1)                                # a Tuesday
        f = self.modul.day_from
        self.assertEqual(f("", heute), (heute, None))
        self.assertEqual(f("morgen", heute), (dt.date(2026, 12, 2), 1))
        self.assertEqual(f("Übermorgen", heute), (dt.date(2026, 12, 3), 1))
        self.assertEqual(f("uebermorgen", heute), (dt.date(2026, 12, 3), 1))
        self.assertEqual(f("am Freitag", heute), (dt.date(2026, 12, 4), 1))
        self.assertEqual(f("Dienstag", heute), (heute, 1))
        self.assertEqual(f("nächsten Dienstag", heute), (dt.date(2026, 12, 8), 1))
        self.assertEqual(f("mo", heute), (dt.date(2026, 12, 7), 1))
        self.assertEqual(f("wochenende", heute), (dt.date(2026, 12, 5), 2))
        self.assertEqual(f("nächste Woche", heute), (dt.date(2026, 12, 7), 7))
        self.assertEqual(f("24.12.", heute), (dt.date(2026, 12, 24), 1))
        self.assertEqual(f("24.1.", heute), (dt.date(2027, 1, 24), 1))
        self.assertEqual(f("3.2.27", heute), (dt.date(2027, 2, 3), 1))
        self.assertEqual(f("2027-02-03", heute), (dt.date(2027, 2, 3), 1))
        self.assertEqual(f("5. Januar", heute), (dt.date(2027, 1, 5), 1))
        self.assertEqual(f("10. dez", heute), (dt.date(2026, 12, 10), 1))
        for kaputt in ("31.2.", "irgendwann", "2026-13-01"):
            with self.assertRaises(self.modul.KalenderFehler):
                f(kaputt, heute)


@unittest.skipUnless(NODE, "node fehlt")
class Widget(unittest.TestCase):
    def test_skript_ist_gueltig_und_ohne_innerhtml(self):
        pfad = os.path.join(PLUGIN, "web", "kalender.js")
        r = subprocess.run([NODE, "--check", pfad], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(pfad, encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("kalender_quellen", js)              # the widget never touches the address


if __name__ == "__main__":
    unittest.main()
