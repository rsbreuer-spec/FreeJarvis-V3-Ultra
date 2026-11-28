"""KI-Schalter plugin (plugins/lokalki): free the GPU -> cloud model, load local -> back to llama-server."""
import importlib.util
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.kern import plugins as plugins_mod

PLUGIN = os.path.join(WURZEL, "plugins", "lokalki", "modul.py")


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_lokalki_test", PLUGIN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class LokalKiTest(ServerTest):
    module = ("system", "ki")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        cls.ordner = tempfile.mkdtemp(prefix="jarvis-lokalki-")
        cls.prog = os.path.join(cls.ordner, "llama-server.exe")
        cls.gguf = os.path.join(cls.ordner, "modell.gguf")
        for p in (cls.prog, cls.gguf):
            open(p, "w").close()
        manifest = {"id": "lokalki", "name": "KI-Schalter"}
        with mock.patch.object(plugins_mod.Plugins, "module_laden", return_value=[(manifest, cls.m)]):
            from jarvis import app as app_mod
            orig = app_mod.App.__init__

            def init(self, daten_ordner=None, module=None, plugins=None):
                orig(self, daten_ordner, module=module, plugins=True)
            with mock.patch.object(app_mod.App, "__init__", init):
                super(LokalKiTest, cls).setUpClass()

    @classmethod
    def tearDownClass(cls):
        super(LokalKiTest, cls).tearDownClass()
        shutil.rmtree(cls.ordner, True)

    def setUp(self):
        fehler, _ = self.app.einstellungen.aendern({
            "lokalki_programm": self.prog, "lokalki_modell": self.gguf, "lokalki_port": 8099,
            "lokalki_cloud_anbieter": "openrouter", "lokalki_cloud_modell": "google/gemini-2.5-flash",
            "anbieter": "openai", "openai_url": "http://127.0.0.1:8099/v1", "modell": "bonsai-2.5-27b"})
        self.assertFalse(fehler)

    def test_freigeben_stoppt_und_wechselt(self):
        with mock.patch.object(self.m, "prozesse", side_effect=[[{"pid": 42, "ram_mb": 700}], [], []]), \
                mock.patch.object(self.m.subprocess, "run") as run, mock.patch.object(self.m, "gpu", return_value=None), \
                mock.patch.object(self.m.time, "sleep"):
            s, _, j = self.post("/api/plugin/lokalki/freigeben", {})
        self.assertEqual(s, 200, j)
        self.assertEqual(j["beendet"], 1)
        self.assertIn("42", " ".join(str(x) for x in run.call_args[0][0]))
        self.assertEqual(self.app.einstellungen.wert("anbieter"), "openrouter")
        self.assertEqual(self.app.einstellungen.wert("modell"), "google/gemini-2.5-flash")
        self.assertFalse(j["aktiv"])

    def test_laden_startet_und_wechselt(self):
        self.app.einstellungen.aendern({"anbieter": "gemini", "modell": ""})
        with mock.patch.object(self.m, "prozesse", return_value=[]), \
                mock.patch.object(self.m.subprocess, "Popen") as popen, mock.patch.object(self.m, "gpu", return_value=None):
            s, _, j = self.post("/api/plugin/lokalki/laden", {})
        self.assertEqual(s, 200, j)
        befehl = popen.call_args[0][0]
        self.assertEqual(befehl[:3], [self.prog, "-m", self.gguf])
        self.assertIn("-lm", befehl)
        self.assertEqual(befehl[befehl.index("--host") + 1], "127.0.0.1")
        self.assertEqual(self.app.einstellungen.wert("anbieter"), "openai")
        self.assertEqual(self.app.einstellungen.wert("openai_url"), "http://127.0.0.1:8099/v1")

    def test_fremdes_programm_wird_nie_gestartet(self):
        boese = os.path.join(self.ordner, "cmd.exe")
        open(boese, "w").close()
        self.app.einstellungen.aendern({"lokalki_programm": boese})
        with mock.patch.object(self.m.subprocess, "Popen") as popen:
            s, _, j = self.post("/api/plugin/lokalki/laden", {})
        self.assertEqual(s, 409)
        popen.assert_not_called()
        self.assertEqual(self.m.prozesse(boese), [])

    def test_werkzeug_nur_mit_cloud_ki(self):
        from jarvis.agenten.werkzeuge import REGISTER
        w = REGISTER["ki_umschalten"]

        class K(object):
            def __init__(self, cloud):
                self.cloud, self.s = cloud, {"lokalki_programm": LokalKiTest.prog}
        self.assertTrue(w.verfuegbar(K(True)))
        self.assertFalse(w.verfuegbar(K(False)))


if __name__ == "__main__":
    unittest.main()
