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
    module = ("system", "kosten", "gesicht", "chat")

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
        self.an.modus_setzen("waechter", "knopf")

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

    def test_ohne_gespeicherten_zustand_privat(self):
        os.remove(self.an.pfad)
        neu = self.m.Anwesenheit(self.app)
        self.assertEqual((neu.modus, neu.nr), ("privat", 0))

    def test_zustand_bleibt_ueber_neustarts(self):
        for modus in ("waechter", "privat"):
            _, _, j = self.post("/api/plugin/anwesenheit/modus", {"modus": modus})
            self.assertEqual((j["ok"], j["modus"], j["grund"]), (True, modus, "knopf"))
            neu = self.m.Anwesenheit(self.app)                      # as after a restart of Jarvis
            self.assertEqual((neu.modus, neu.nr), (modus, j["nr"]))
            neu.gesehen_melden("Ralph")                             # writing the sightings keeps the state
            self.assertEqual(self.m.Anwesenheit(self.app).modus, modus)

    def test_jede_aenderung_zaehlt(self):
        a = self.an.modus_setzen("privat", "knopf")
        b = self.an.modus_setzen("privat", "sprache")
        self.assertGreater(b["nr"], a["nr"])
        _, _, j = self.get("/api/plugin/anwesenheit/modus")
        self.assertEqual((j["modus"], j["nr"], j["grund"]), ("privat", b["nr"], "sprache"))

    def test_modus_route_prueft(self):
        s, _, _ = self.post("/api/plugin/anwesenheit/modus", {"modus": "an"})
        self.assertEqual(s, 400)
        self.app.einstellungen.aendern({"anwesenheit_an": False})
        s, _, _ = self.post("/api/plugin/anwesenheit/modus", {"modus": "waechter"})
        self.assertEqual(s, 409)
        s, _, _ = self.post("/api/plugin/anwesenheit/modus", {"modus": "privat"})
        self.assertEqual(s, 200)

    def test_privat_heisst_der_waechter_schaut_nicht(self):
        self.an.modus_setzen("privat", "knopf")
        s, _, _ = self.post("/api/plugin/anwesenheit/gesehen", {"name": "Ralph"})
        self.assertEqual(s, 409)
        self.assertEqual(self.an.gesehen, {})
        _, _, j = self.get("/api/plugin/anwesenheit/status")
        self.assertEqual((j["modus"], j["da"]), ("privat", True))    # the wake word must not go deaf

    def test_sprachbefehle(self):
        erwartet = {
            "waechter": ["Wächter an", "Jarvis, Wächter an!", "Hey Jarvis, schalte den Wächter bitte ein.",
                         "Raumwächter an", "Raum-Wächter einschalten", "Mach den Wächter an", "Privatmodus aus",
                         "Starte den Wächter", "Wächter an, Jarvis", "Kannst du den Wächter einschalten?"],
            "privat": ["Privatmodus", "Privat-Modus an", "Jarvis, Privatmodus.", "Wächter aus", "Geh in den Privatmodus",
                       "Schalt mal den Wächter aus", "Schalte den Privatmodus ein", "Wächtermodus aus",
                       # spoken to Live on 01.12. and not understood before
                       "Ahm, stell den Wächter aus.", "Ich möchte, dass du deine Wächter ausstellst.",
                       "Ähm, also Privatmodus an"],
            None: ["Wächter nicht an", "Ist der Wächter an?", "Systemwächter aus", "Was macht der Privatmodus?",
                   "Wächter an und Licht aus", "Erzähl mir vom Wächter", "Licht aus", "privat", "",
                   "Ähm, der Wächter ist aus, oder?", "Ich möchte wissen, ob der Wächter aus ist"],
        }
        for modus, saetze in erwartet.items():
            for satz in saetze:
                self.assertEqual(self.m.sprachbefehl(satz), modus, satz)

    def test_befehl_schaltet_und_antwortet(self):
        self.app.einstellungen.aendern({"gesicht_an": True})
        self.assertEqual(self.an.befehl("Privatmodus"), "Privatmodus ist an.")
        self.assertEqual((self.an.modus, self.an.grund), ("privat", "sprache"))
        self.assertEqual(self.an.befehl("Wächter an"), "Wächter ist an.")
        self.assertEqual(self.an.modus, "waechter")
        self.assertIsNone(self.an.befehl("Wie spät ist es?"))
        self.an.modus_setzen("privat", "knopf")
        self.app.einstellungen.aendern({"anwesenheit_an": False})
        self.assertIn("in den Einstellungen aus", self.an.befehl("Wächter an"))
        self.assertEqual(self.an.modus, "privat")

    def test_chat_befehl_nur_an_diesem_pc(self):
        from jarvis.module import chat
        self.app.einstellungen.aendern({"gesicht_an": True})
        gespraeche = chat.Gespraeche(self.app)
        for am_pc, modus in ((True, "privat"), (False, "waechter")):
            self.an.modus_setzen("waechter", "knopf")
            ereignisse = []
            with mock.patch.object(chat.anbieter, "modell_waehlen", side_effect=RuntimeError("no AI in this test")):
                try:
                    chat.gespraech_fuehren(self.app, gespraeche, gespraeche.neu(), "Privatmodus", False,
                                           ereignisse.append, am_pc=am_pc)
                except RuntimeError:
                    pass
            self.assertEqual(self.an.modus, modus, am_pc)
            self.assertEqual(any(e.get("text") == "Privatmodus ist an." for e in ereignisse), am_pc)

    def test_werkzeug_nur_fuer_den_nutzer_am_pc(self):
        from jarvis.agenten.werkzeuge import REGISTER, WerkzeugFehler
        from types import SimpleNamespace as Lage
        w = REGISTER["raumkamera"]
        self.app.einstellungen.aendern({"gesicht_an": True})
        am_pc = Lage(app=self.app, nutzer_am_pc=True, fremd=False)
        # the tool in REGISTER belongs to whichever app loaded the plugin first: it asks the context's app
        self.assertTrue(w.verfuegbar(am_pc))
        for sonst in (Lage(app=self.app, fremd=False), Lage(app=self.app, nutzer_am_pc=False, fremd=False)):
            self.assertFalse(w.verfuegbar(sonst))                    # missions, bots, workflows, paired devices
            self.assertRaises(WerkzeugFehler, w.funktion, sonst, {"modus": "waechter"})
        self.an.modus_setzen("privat", "knopf")
        am_pc.fremd = True
        self.assertRaises(WerkzeugFehler, w.funktion, am_pc, {"modus": "waechter"})
        self.assertEqual(self.an.modus, "privat")
        am_pc.fremd = False
        self.assertEqual(w.funktion(am_pc, {"modus": "Wächter"}), "Wächter ist an.")
        self.assertEqual(w.funktion(am_pc, {"modus": "privat"}), "Privatmodus ist an.")
        self.assertRaises(WerkzeugFehler, w.funktion, am_pc, {"modus": "aus"})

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
