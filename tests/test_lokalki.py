"""KI-Schalter plugin (plugins/lokalki): free the GPU -> cloud model, load local -> back to llama-server."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.kern import netz
from jarvis.kern import plugins as plugins_mod

PLUGIN = os.path.join(WURZEL, "plugins", "lokalki", "modul.py")


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_lokalki_test", PLUGIN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _Server(object):
    """Fake llama-server behind netz.anfrage; records which paths were asked."""

    def __init__(self):
        self.schlaeft, self.metrics, self.zaehler, self.arbeitet, self.belegt = False, True, 10, 0, 1234
        self.pfade = []

    def anfrage(self, url, erlaubt=None, **kw):
        pfad = "/" + url.split("/", 3)[3]
        self.pfade.append(pfad)
        assert erlaubt == (netz.PC,), erlaubt
        if pfad == "/props":
            d = {"default_generation_settings": {"n_ctx": 65536}, "is_sleeping": self.schlaeft}
        elif pfad == "/metrics":
            if not self.metrics:
                raise OSError("501")
            return 200, {}, ("# TYPE x counter\nllamacpp:prompt_tokens_total %d\nllamacpp:tokens_predicted_total 5\n"
                             "llamacpp:requests_processing %d\n" % (self.zaehler, self.arbeitet)).encode()
        else:
            d = [{"id": 0, "n_ctx": 65536, "n_prompt_tokens": self.belegt}]
        return 200, {}, json.dumps(d).encode()


class KontextTest(unittest.TestCase):
    """/slots keeps the llama-server awake, so it is only asked after new activity."""

    def setUp(self):
        self.m, self.server, self.merker = _modul(), _Server(), {}
        p = mock.patch.object(self.m.netz, "anfrage", side_effect=self.server.anfrage)
        p.start()
        self.addCleanup(p.stop)

    def frage(self):
        self.server.pfade = []
        return self.m.kontext(8099, self.merker)

    def test_slots_nur_nach_aktivitaet(self):
        self.assertEqual(self.frage()["belegt"], 1234)
        self.assertIn("/slots", self.server.pfade)
        self.assertEqual(self.frage()["belegt"], 1234)
        self.assertNotIn("/slots", self.server.pfade)
        self.server.zaehler, self.server.belegt = 20, 4000
        self.assertEqual(self.frage()["belegt"], 4000)
        self.server.arbeitet, self.server.belegt = 1, 4100
        self.assertEqual(self.frage()["belegt"], 4100)

    def test_schlafender_server_wird_nicht_geweckt(self):
        self.server.schlaeft = True
        self.assertEqual(self.frage(), {"belegt": 0, "max": 65536, "schlaeft": True})
        self.assertEqual(self.server.pfade, ["/props"])

    def test_ohne_metrics_keine_slots(self):
        self.server.metrics = False
        self.assertEqual(self.frage(), {"belegt": None, "max": 65536, "schlaeft": False})
        self.assertNotIn("/slots", self.server.pfade)

    def test_server_aus(self):
        with mock.patch.object(self.m.netz, "anfrage", side_effect=OSError("refused")):
            self.assertIsNone(self.m.kontext(8099, self.merker))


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

    def test_bild_modul_wird_angehaengt(self):
        mmproj = os.path.join(self.ordner, "modell-mmproj.gguf")
        open(mmproj, "w").close()
        self.addCleanup(self.app.einstellungen.aendern, {"lokalki_bildmodul": "", "lokalki_argumente": self.m.STANDARD_ARGS})
        for pfad, eigene in (("", self.m.STANDARD_ARGS), ('"%s"' % mmproj, "--mmproj-offload")):
            self.app.einstellungen.aendern({"lokalki_bildmodul": pfad, "lokalki_argumente": eigene})
            with mock.patch.object(self.m, "prozesse", return_value=[]), \
                    mock.patch.object(self.m.subprocess, "Popen") as popen, mock.patch.object(self.m, "gpu", return_value=None):
                s, _, j = self.post("/api/plugin/lokalki/laden", {})
            self.assertEqual(s, 200, j)
            befehl = popen.call_args[0][0]
            if not pfad:
                self.assertNotIn("--mmproj", befehl)
                self.assertNotIn("--no-mmproj-offload", befehl)
        ab = befehl.index("--mmproj")
        self.assertEqual(befehl[ab:], ["--mmproj", mmproj, "--no-mmproj-offload", "--image-max-tokens", "1024",
                                       "--mmproj-offload"], "own options come last and win")

    def test_fehlendes_bild_modul_wird_gemeldet(self):
        self.addCleanup(self.app.einstellungen.aendern, {"lokalki_bildmodul": ""})
        self.app.einstellungen.aendern({"lokalki_bildmodul": os.path.join(self.ordner, "gibtsnicht.gguf")})
        with mock.patch.object(self.m.subprocess, "Popen") as popen:
            s, _, j = self.post("/api/plugin/lokalki/laden", {})
        self.assertEqual(s, 409)
        self.assertIn("Bild-Modul", j["fehler"])
        popen.assert_not_called()

    def test_status_zeigt_kontext(self):
        with mock.patch.object(self.m, "prozesse", return_value=[{"pid": 42, "ram_mb": 700}]), \
                mock.patch.object(self.m, "bereit", return_value=True), mock.patch.object(self.m, "gpu", return_value=None), \
                mock.patch.object(self.m.netz, "anfrage", side_effect=_Server().anfrage):
            s, _, j = self.get("/api/plugin/lokalki/status")
        self.assertEqual(s, 200, j)
        self.assertEqual(j["kontext"], {"belegt": 1234, "max": 65536, "schlaeft": False})

    def test_status_ohne_server_ohne_kontext(self):
        with mock.patch.object(self.m, "prozesse", return_value=[]), mock.patch.object(self.m, "gpu", return_value=None), \
                mock.patch.object(self.m, "kontext") as kontext:
            s, _, j = self.get("/api/plugin/lokalki/status")
        self.assertEqual(s, 200, j)
        self.assertIsNone(j["kontext"])
        kontext.assert_not_called()

    def test_status_meldet_knappen_grafikspeicher(self):
        grenze = self.m.GPU_KNAPP_MB
        for g, erwartet in (({"belegt_mb": 3900, "gesamt_mb": 16311}, (12411, False)),
                            ({"belegt_mb": 16311 - grenze, "gesamt_mb": 16311}, (grenze, False)),
                            ({"belegt_mb": 16311 - grenze + 1, "gesamt_mb": 16311}, (grenze - 1, True)),
                            (None, (None, False))):
            with mock.patch.object(self.m, "prozesse", return_value=[]), mock.patch.object(self.m, "gpu", return_value=g):
                s, _, j = self.get("/api/plugin/lokalki/status")
            self.assertEqual(s, 200, j)
            self.assertEqual((j["gpu_frei_mb"], j["gpu_knapp"]), erwartet, g)
            self.assertEqual(j["gpu"], g)

    def test_fremdes_programm_wird_nie_gestartet(self):
        boese = os.path.join(self.ordner, "cmd.exe")
        open(boese, "w").close()
        self.app.einstellungen.aendern({"lokalki_programm": boese})
        with mock.patch.object(self.m.subprocess, "Popen") as popen:
            s, _, j = self.post("/api/plugin/lokalki/laden", {})
        self.assertEqual(s, 409)
        popen.assert_not_called()
        self.assertEqual(self.m.prozesse(boese), [])

    # ------------------------------------------------------------------ Bonsai-Harness (no process is really started)
    # POST /api/plugin/lokalki/wecken: one tiny request wakes a sleeping llama-server, nothing else is touched

    def wecken(self, schlaeft=False, bereit=True, laeuft=True):
        server = _Server()
        server.schlaeft = schlaeft

        gestartet = []

        class Faden(object):                    # the wake-up runs after the answer, here instead of in a thread
            def __init__(self, target, args, **kw):
                self.target, self.args = target, args

            def start(self):
                gestartet.append(self)
        with mock.patch.object(self.m, "prozesse", return_value=[{"pid": 42, "ram_mb": 700}] if laeuft else []), \
                mock.patch.object(self.m, "bereit", return_value=bereit), mock.patch.object(self.m, "gpu", return_value=None), \
                mock.patch.object(self.m.netz, "anfrage", side_effect=server.anfrage), \
                mock.patch.object(self.m, "threading", types.SimpleNamespace(Thread=Faden)), mock.patch.object(self.m, "aufwaermen") as warm:
            s, _, j = self.post("/api/plugin/lokalki/wecken", {})
            for f in gestartet:
                f.target(*f.args)
            if gestartet:
                _, _, nachher = self.get("/api/plugin/lokalki/status")
                self.assertFalse(nachher["weckt"], "done: the status no longer says it wakes")
        self.assertEqual(s, 200, j)
        return j, warm

    def test_schlafender_server_wird_geweckt(self):
        j, warm = self.wecken(schlaeft=True)
        self.assertTrue(j["schlief"])
        warm.assert_called_once()
        self.assertEqual(warm.call_args[0][0], "http://127.0.0.1:8099/v1")
        self.assertTrue(j["weckt"], "the wake-up runs in the background")

    def test_ladender_server_wird_geweckt(self):
        j, warm = self.wecken(bereit=False)
        self.assertTrue(j["schlief"])
        warm.assert_called_once()

    def test_wacher_server_bleibt_unberuehrt(self):
        j, warm = self.wecken()
        self.assertFalse(j["schlief"])
        warm.assert_not_called()

    def test_cloud_oder_gestoppt_wird_nie_geweckt(self):
        self.app.einstellungen.aendern({"anbieter": "gemini", "modell": ""})
        j, warm = self.wecken(schlaeft=True)
        self.assertFalse(j["schlief"])
        self.setUp()
        j, _ = self.wecken(laeuft=False, bereit=False)
        self.assertFalse(j["schlief"])
        warm.assert_not_called()

    def test_aufwaermen_fragt_einen_token(self):
        antwort = mock.MagicMock()
        antwort.__enter__.return_value.read.return_value = b"{}"
        with mock.patch.object(self.m.netz, "oeffnen", return_value=antwort) as oeffnen:
            self.m.aufwaermen("http://127.0.0.1:8099/v1", "bonsai-2.5-27b", "Du bist Jarvis.")
        url, erlaubt, body = oeffnen.call_args[0][:3]
        self.assertEqual(url, "http://127.0.0.1:8099/v1/chat/completions")
        self.assertEqual(erlaubt, (self.m.netz.PC,))
        self.assertEqual(body["max_tokens"], 1)
        self.assertEqual(body["messages"][0], {"role": "system", "content": "Du bist Jarvis."})

    def harness(self, daten, popen_fehler=None):
        with mock.patch.object(self.m.sys, "platform", "win32"), \
                mock.patch.object(self.m.subprocess, "Popen", side_effect=popen_fehler) as popen:
            s, _, j = self.post("/api/plugin/lokalki/harness", daten)
        return s, j, popen

    def test_harness_startet_nur_das_feste_skript(self):
        self.assertTrue(os.path.isfile(self.m.HARNESS_SKRIPT), self.m.HARNESS_SKRIPT)
        fremd = {"ordner": "C:\\", "skript": "boese.ps1", "args": ["-Command", "calc"]}
        for daten, extra in (({}, []), (dict(fremd, modus="code"), []), (dict(fremd, modus="chat"), ["-Chat"])):
            s, j, popen = self.harness(daten)
            self.assertEqual((s, j["ok"]), (200, True), j)
            popen.assert_called_once()
            befehl = popen.call_args[0][0]
            self.assertEqual(os.path.basename(befehl[0]).lower(), "powershell.exe")
            self.assertEqual(befehl[1:], ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", self.m.HARNESS_SKRIPT]
                             + extra)
            self.assertNotIn("shell", popen.call_args[1])

    def test_harness_lehnt_andere_modi_ab(self):
        for modus in ("-Chat", "chat; calc", "Code", ["chat"], {"a": 1}, 5):
            s, j, popen = self.harness({"modus": modus})
            self.assertEqual((s, j["ok"]), (400, False), (modus, j))
            popen.assert_not_called()

    def test_harness_fehler_wird_gemeldet(self):
        s, j, _ = self.harness({}, popen_fehler=OSError("nein"))
        self.assertEqual((s, j["ok"]), (409, False), j)
        with mock.patch.object(self.m, "HARNESS_SKRIPT", os.path.join(self.ordner, "fehlt.ps1")):
            s, j, popen = self.harness({})
        self.assertEqual(s, 409, j)
        popen.assert_not_called()

    def werkzeug_aufrufen(self, nachfragen=True, fremd=False, antwort=True, args=None, senden=None):
        """Runs the tool bonsai_harness_oeffnen; a human answers an approval request with `antwort`."""
        from jarvis.agenten.werkzeuge import REGISTER
        karten = []
        app = self.app

        def klick(ev):
            karten.append(ev)
            if ev.get("typ") == "freigabe":
                app.freigaben.antworten(ev["id"], antwort)

        class K(object):
            pass
        k = K()
        k.app, k.s, k.fremd, k.senden = app, {"pc_an": True, "pc_nachfragen": nachfragen}, fremd, senden or klick
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(subprocess, "Popen") as popen:
            text = REGISTER["bonsai_harness_oeffnen"].funktion(k, args or {})
        return text, karten, popen

    def test_harness_werkzeug_fragt_wie_die_pc_steuerung(self):
        text, karten, popen = self.werkzeug_aufrufen()
        self.assertTrue(text.startswith("ERFOLGREICH"), text)
        self.assertEqual((karten[0]["typ"], karten[0]["art"]), ("freigabe", "pc"))
        popen.assert_called_once()
        text, karten, popen = self.werkzeug_aufrufen(antwort=False)
        self.assertTrue(text.startswith("NICHT AUSGEFÜHRT"), text)
        popen.assert_not_called()
        text, karten, popen = self.werkzeug_aufrufen(nachfragen=False, args={"modus": "Chat"})
        self.assertEqual(karten, [])
        self.assertIn("-Chat", popen.call_args[0][0])
        # after foreign text (web page, file) a click is needed even if asking is switched off
        text, karten, popen = self.werkzeug_aufrufen(nachfragen=False, fremd=True, antwort=False)
        self.assertEqual(len(karten), 1)
        popen.assert_not_called()

    def test_harness_werkzeug_ohne_mensch_und_falscher_modus(self):
        from jarvis.agenten.werkzeuge import WerkzeugFehler

        def niemand(ev):
            pass
        niemand.ohne_mensch = True
        text, _, popen = self.werkzeug_aufrufen(senden=niemand)
        self.assertTrue(text.startswith("NICHT AUSGEFÜHRT"), text)
        popen.assert_not_called()
        with self.assertRaises(WerkzeugFehler):
            self.werkzeug_aufrufen(args={"modus": "calc"})

    def test_harness_werkzeug_nur_mit_pc_steuerung(self):
        from jarvis.agenten.werkzeuge import REGISTER
        w = REGISTER["bonsai_harness_oeffnen"]
        self.assertEqual(w.risiko, "pc")

        class K(object):
            def __init__(self, pc_an, dienst=True):
                self.s, self.app = {"pc_an": pc_an}, mock.Mock(dienste={"pc": object()} if dienst else {})
        self.assertTrue(w.verfuegbar(K(True)))
        self.assertFalse(w.verfuegbar(K(False)))
        self.assertFalse(w.verfuegbar(K(True, dienst=False)))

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
