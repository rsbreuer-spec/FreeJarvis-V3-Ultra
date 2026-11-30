"""Anwesenheit plugin: greet once per pause, unknown faces, absence frees the GPU via lokalki."""
import datetime
import importlib.util
import os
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
                                        "anwesenheit_briefing": False, "anwesenheit_unbekannte": "still",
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
        self.assertEqual(self.an.gesehen_melden(None)["sagen"], "")
        self.app.einstellungen.aendern({"anwesenheit_unbekannte": "hallo"})
        self.assertEqual(self.an.gesehen_melden(None)["sagen"], "Hallo.")
        self.assertEqual(self.an.gesehen_melden(None)["sagen"], "")          # at most every 10 minutes
        self.assertNotIn(None, self.an.gesehen)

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


if __name__ == "__main__":
    unittest.main()
