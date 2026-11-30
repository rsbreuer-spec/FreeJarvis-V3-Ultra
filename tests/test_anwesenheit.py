"""Anwesenheit plugin: greet once per pause, unknown faces, absence frees the GPU via lokalki."""
import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import time
import unittest
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.kern import plugins as plugins_mod

PLUGIN = os.path.join(WURZEL, "plugins", "anwesenheit", "modul.py")


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_anwesenheit_test", PLUGIN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class AnwesenheitTest(ServerTest):
    module = ("system", "kosten")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        manifest = {"id": "anwesenheit", "name": "Anwesenheit"}
        with mock.patch.object(plugins_mod.Plugins, "module_laden", return_value=[(manifest, cls.m)]):
            from jarvis import app as app_mod
            orig = app_mod.App.__init__

            def init(self, daten_ordner=None, module=None, plugins=None):
                orig(self, daten_ordner, module=module, plugins=True)
            with mock.patch.object(app_mod.App, "__init__", init):
                super(AnwesenheitTest, cls).setUpClass()

    def setUp(self):
        self.app.einstellungen.aendern({"anwesenheit_an": True, "anwesenheit_pause_stunden": 3.0,
                                        "anwesenheit_briefing": False,
                                        "anwesenheit_ki_schalter": False, "anwesenheit_weg_minuten": 30})
        self.an = self.app.dienste["anwesenheit"]
        self.an.gesehen.clear()
        self.an.da = False
        self.an.unbekannt_zuletzt = 0

    def test_aus_heisst_nichts(self):
        self.app.einstellungen.aendern({"anwesenheit_an": False})
        s, _, _ = self.post("/api/plugin/anwesenheit/gesehen", {"name": "Ralph"})
        self.assertEqual(s, 409)

    def test_einmal_begruessen_dann_ruhe(self):
        _, _, j = self.post("/api/plugin/anwesenheit/gesehen", {"name": "Ralph"})
        self.assertIn("Ralph", j["sagen"])
        _, _, j = self.post("/api/plugin/anwesenheit/gesehen", {"name": "Ralph"})
        self.assertEqual(j["sagen"], "")
        # after the pause it greets again
        r = self.an.gesehen_melden("Ralph", jetzt=time.time() + 4 * 3600)
        self.assertIn("Ralph", r["sagen"])

    def test_tageszeit(self):
        self.assertEqual(self.m.tageszeit(8), "Guten Morgen")
        self.assertEqual(self.m.tageszeit(20), "Guten Abend")
        abends = datetime.datetime(2026, 12, 1, 20, 0).timestamp()
        self.assertTrue(self.an.gesehen_melden("Ralph", jetzt=abends)["sagen"].startswith("Guten Abend, Ralph"))

    def test_unbekannte(self):
        frage = "Hallo! Ich bin Jarvis. Kennen wir uns schon?"
        t0 = time.time()
        # a single unmatched face says nothing: only the browser's decision after its search does
        self.assertEqual(self.an.gesehen_melden(None, jetzt=t0)["sagen"], "")
        self.assertEqual(self.an.gesehen_melden(None, jetzt=t0, unbekannt=True)["sagen"], frage)
        self.assertEqual(self.an.gesehen_melden(None, jetzt=t0 + 599, unbekannt=True)["sagen"], "")   # every 10 minutes
        self.assertEqual(self.an.gesehen_melden(None, jetzt=t0 + 601, unbekannt=True)["sagen"], frage)
        self.assertEqual(self.an.gesehen, {})
        self.assertNotIn("anwesenheit_unbekannte", self.app.einstellungen.optionen)

    def test_keine_frage_kurz_nach_einem_bekannten(self):
        t0 = time.time()
        self.an.gesehen_melden("Ralph", jetzt=t0)
        self.assertEqual(self.an.gesehen_melden(None, jetzt=t0 + 300, unbekannt=True)["sagen"], "")
        self.assertIn("Kennen wir uns", self.an.gesehen_melden(None, jetzt=t0 + 601, unbekannt=True)["sagen"])

    def test_unbekannt_ueber_die_route(self):
        for koerper in ({"name": ""}, {"name": "", "unbekannt": "ja"}):
            _, _, j = self.post("/api/plugin/anwesenheit/gesehen", koerper)
            self.assertEqual(j["sagen"], "", koerper)
        _, _, j = self.post("/api/plugin/anwesenheit/gesehen", {"name": "", "unbekannt": True})
        self.assertIn("Kennen wir uns schon?", j["sagen"])
        self.assertFalse(os.path.exists(os.path.join(self.app.daten, "gesichter.json")), "nothing is ever taught")

    def test_abwesenheit_gibt_grafikkarte_frei(self):
        aufrufe = []
        self.app.dienste["lokalki"] = {"freigeben": lambda: aufrufe.append("frei"), "laden": lambda: aufrufe.append("laden")}
        try:
            self.app.einstellungen.aendern({"anwesenheit_ki_schalter": True})
            t0 = time.time()
            self.an.gesehen_melden("Ralph", jetzt=t0)
            self.assertFalse(self.an.pruefen(jetzt=t0 + 10 * 60))
            self.assertTrue(self.an.pruefen(jetzt=t0 + 31 * 60))
            self.assertFalse(self.an.da)
            time.sleep(0.2)
            self.assertEqual(aufrufe, ["laden", "frei"])
        finally:
            del self.app.dienste["lokalki"]

    def test_briefing_mit_kosten(self):
        self.app.einstellungen.aendern({"anwesenheit_briefing": True})
        self.app.dienste["kosten"].buchen_fest("gemini", "x", 0.5, True)
        r = self.an.gesehen_melden("Ralph")
        self.assertIn("Euro für Cloud-KI", r["sagen"])


NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class WaechterLogTest(unittest.TestCase):
    def test_waechter_schreibt_ins_diagnose_log(self):
        """waechter.js in a stand-in browser; every entry must pass the server of the wake word log unshortened."""
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "waechter.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        eintraege = json.loads(r.stdout.strip().splitlines()[-1])
        spec = importlib.util.spec_from_file_location(
            "jarvis_plugin_geminilive_waechter_test", os.path.join(WURZEL, "plugins", "geminilive", "modul.py"))
        gl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gl)
        self.assertGreater(len(eintraege), 20)
        for e in eintraege:
            zeile = gl.log_zeile("test", e)
            for name, wert in e["d"].items():
                if wert is not None:
                    self.assertIn("  %s=" % name, zeile, e["e"])


if __name__ == "__main__":
    unittest.main()
