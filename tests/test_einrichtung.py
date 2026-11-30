"""Setup assistant (jarvis/module/einrichtung.py): real state detection, progress storage, prefill, phone view."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import helfer
from helfer import ServerTest

from jarvis.app import App, STANDARD_MODULE
from jarvis.kern import sicherheit
from jarvis.kern.http import Anfrage, JarvisFehler
from jarvis.module import einrichtung as e

MODULE = ("system", "ki", "kosten", "gesicht", "sehen", "einrichtung")
GEHEIM = "AIza-test-schluessel-1234567890"


def datei(*teile):
    pfad = os.path.join(*teile)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write("x")
    return pfad


class Vorschlaege(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jarvis-einrichtung-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_konfig_des_dienstes_wird_gelesen(self):
        k = e.konfig_lesen(os.path.join(helfer.WURZEL, "dienst", "jarvis-config.ps1"))
        self.assertTrue(k["BonsaiProgramm"].endswith("llama-server.exe"))
        self.assertTrue(k["BonsaiModell"].endswith(".gguf"))
        self.assertEqual(k["BonsaiPort"], "8080")
        self.assertEqual(e.konfig_lesen(os.path.join(self.tmp, "fehlt.ps1")), {})

    def test_pfade_nur_wenn_die_dateien_da_sind(self):
        prog = os.path.join(self.tmp, "llama-server.exe")
        modell = os.path.join(self.tmp, "m.gguf")
        konfig = {"BonsaiProgramm": prog, "BonsaiModell": modell}
        self.assertEqual(e.vorschlag_ki(konfig), {"lokalki_programm": "", "lokalki_modell": ""})
        datei(prog)
        self.assertEqual(e.vorschlag_ki(konfig), {"lokalki_programm": prog, "lokalki_modell": ""})
        datei(modell)
        self.assertEqual(e.vorschlag_ki(konfig), {"lokalki_programm": prog, "lokalki_modell": modell})
        self.assertEqual(e.vorschlag_ki({}), {"lokalki_programm": "", "lokalki_modell": ""})

    def test_nur_llama_server_und_gguf(self):
        fremd = datei(self.tmp, "anderes.exe")
        self.assertEqual(e.vorschlag_ki({"BonsaiProgramm": fremd, "BonsaiModell": fremd}),
                         {"lokalki_programm": "", "lokalki_modell": ""})

    def test_ordner_nur_wenn_vorhanden(self):
        da = os.path.join(self.tmp, "da")
        os.makedirs(da)
        self.assertEqual(e.vorschlag_ordner((da, os.path.join(self.tmp, "weg"))), [da])
        with mock.patch.object(e, "PROJEKT_ORDNER", (da,)):
            self.assertEqual(e.vorschlag_ordner(), [da])

    def test_port(self):
        self.assertEqual(e.bonsai_port({"lokalki_port": 9000}, {"BonsaiPort": "8081"}), 9000)
        self.assertEqual(e.bonsai_port({}, {"BonsaiPort": "8081"}), 8081)
        self.assertEqual(e.bonsai_port({}, {"BonsaiPort": "999999"}), 8080)


class BonsaiZustand(unittest.TestCase):
    def test_bereit_laedt_aus(self):
        code = [200]

        class Griff(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(code[0] if self.path == "/health" else 404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Griff)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            self.assertEqual(e.bonsai_zustand(port), "bereit")
            code[0] = 503
            self.assertEqual(e.bonsai_zustand(port), "laedt")
            code[0] = 500
            self.assertEqual(e.bonsai_zustand(port), "aus")
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(e.bonsai_zustand(port), "aus")


class Fortschritt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jarvis-einrichtung-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pfad = os.path.join(self.tmp, "einrichtung.json")
        self.f = e.Fortschritt(self.pfad)

    def test_leer(self):
        self.assertEqual(self.f.lesen(), {"schritte": {}, "fertig": False, "fertig_am": ""})
        self.assertFalse(os.path.exists(self.pfad), "Reading creates nothing")

    def test_merken_vergessen_und_neu_laden(self):
        self.f.schritt("kamera", "uebersprungen")
        self.f.schritt("live", "erledigt")
        self.f.abschliessen(True)
        d = e.Fortschritt(self.pfad).lesen()
        self.assertEqual(d["schritte"], {"kamera": "uebersprungen", "live": "erledigt"})
        self.assertTrue(d["fertig"] and d["fertig_am"])
        self.f.schritt("kamera", "offen")
        self.f.abschliessen(False)
        d = self.f.lesen()
        self.assertEqual(d["schritte"], {"live": "erledigt"})
        self.assertEqual((d["fertig"], d["fertig_am"]), (False, ""))

    def test_ungueltiges(self):
        for sid, status in (("nix", "offen"), ("live", "kaputt"), ("schluessel", "erledigt")):
            with self.assertRaises(ValueError):
                self.f.schritt(sid, status)

    def test_fremder_inhalt_wird_verworfen(self):
        with open(self.pfad, "w", encoding="utf-8") as f:
            json.dump({"schritte": {"live": "erledigt", "boese": "erledigt", "stimme": 7}, "fertig": "ja"}, f)
        self.assertEqual(self.f.lesen(), {"schritte": {"live": "erledigt"}, "fertig": False, "fertig_am": ""})

    def test_echter_zustand_gewinnt(self):
        self.assertEqual(e.schritt_status("kosten", True, "uebersprungen"), "erledigt")
        self.assertEqual(e.schritt_status("kosten", False, "uebersprungen"), "uebersprungen")
        self.assertEqual(e.schritt_status("live", False, "erledigt"), "erledigt")
        self.assertEqual(e.schritt_status("kosten", False, "erledigt"), "offen")
        self.assertEqual(e.schritt_status("kosten", None, None), "offen")


class Routen(ServerTest):
    module = MODULE

    def setUp(self):
        p = mock.patch.object(e, "bonsai_zustand", return_value="aus")
        self.bonsai = p.start()
        self.addCleanup(p.stop)
        self.app.einstellungen.aendern({"kosten_limit": 0.0, "gemini_key": ""})
        for sid in e.SCHRITTE:
            self.post("/api/einrichtung/schritt", {"schritt": sid, "status": "offen"})
        self.post("/api/einrichtung/abschliessen", {"fertig": False})

    def holen(self):
        s, _, j = self.get("/api/einrichtung")
        self.assertEqual(s, 200, j)
        return {x["id"]: x["status"] for x in j["schritte"]}, j

    def test_im_standard_und_alle_schritte_offen(self):
        self.assertIn("einrichtung", STANDARD_MODULE)
        status, j = self.holen()
        self.assertEqual(tuple(status), e.SCHRITTE)
        self.assertEqual(set(status.values()), {"offen"})
        self.assertTrue(j["am_pc"])
        self.assertFalse(j["fertig"])

    def test_erkennt_den_echten_zustand_ohne_schluessel_zu_zeigen(self):
        self.bonsai.return_value = "bereit"
        s, _, _ = self.post("/api/einstellungen", {"werte": {"kosten_limit": 10, "gemini_key": GEHEIM}})
        self.assertEqual(s, 200)
        status, j = self.holen()
        for sid in ("jarvis", "kosten", "schluessel"):
            self.assertEqual(status[sid], "erledigt", sid)
        self.assertTrue(j["daten"]["schluessel"]["gemini"])
        text = json.dumps(j)
        self.assertNotIn(GEHEIM, text)
        self.assertNotIn(GEHEIM[-4:], text)

    def test_fortschritt_ueber_die_schnittstelle(self):
        s, _, _ = self.post("/api/einrichtung/schritt", {"schritt": "kosten", "status": "uebersprungen"})
        self.assertEqual(s, 200)
        self.assertEqual(self.holen()[0]["kosten"], "uebersprungen")
        self.assertTrue(os.path.isfile(os.path.join(self.daten, "einrichtung.json")))
        self.post("/api/einrichtung/abschliessen", {"fertig": True})
        _, _, j = self.get("/api/einrichtung/stand")
        self.assertTrue(j["fertig"] and j["am_pc"] and j["instanz"])

    def test_falsche_eingaben(self):
        for daten in ({}, {"schritt": "kosten", "status": "erledigt"}, {"schritt": ["x"], "status": "offen"},
                      {"schritt": "nix", "status": "offen"}):
            s, _, _ = self.post("/api/einrichtung/schritt", daten)
            self.assertEqual(s, 400, daten)
        s, _, _ = self.post("/api/einrichtung/abschliessen", {"fertig": "ja"})
        self.assertEqual(s, 400)

    def test_schreiben_nur_mit_kopfzeile(self):
        s, _, _ = self.roh("POST", "/api/einrichtung/abschliessen", kopf={"Content-Type": "application/json"},
                           koerper=b'{"fertig": true}')
        self.assertEqual(s, 403)

    def handy(self, methode, pfad, daten=None):
        geraet = {"id": "0" * 16, "name": "Handy", "rechte": ["einstellungen"]}
        a = Anfrage(methode, pfad, {}, daten or {}, {}, self.app, geraet=geraet, heimnetz=True)
        return self.app.routen[(methode, pfad)](a)

    def test_handy_sieht_nur_unbedenkliches(self):
        j = self.handy("GET", "/api/einrichtung")
        self.assertEqual(tuple(x["id"] for x in j["schritte"]), e.HANDY_SCHRITTE)
        self.assertEqual(set(j["daten"]), {"jarvis", "live", "handy"})
        self.assertFalse(j["am_pc"])
        self.assertFalse(self.handy("GET", "/api/einrichtung/stand")["am_pc"])
        for pfad, daten in (("/api/einrichtung/schritt", {"schritt": "live", "status": "erledigt"}),
                            ("/api/einrichtung/abschliessen", {"fertig": True})):
            with self.assertRaises(JarvisFehler) as f:
                self.handy("POST", pfad, daten)
            self.assertEqual(f.exception.code, 403)


class MitPlugins(unittest.TestCase):
    """The four real plugins: first switched off, then on but not restarted, then loaded."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jarvis-einrichtung-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        vorher = dict(sicherheit.CONNECT_ERLAUBT)
        seiten = dict(sicherheit.CONNECT_SEITEN)

        def zurueck():
            sicherheit.CONNECT_ERLAUBT.clear()
            sicherheit.CONNECT_ERLAUBT.update(vorher)
            sicherheit.CONNECT_SEITEN.clear()
            sicherheit.CONNECT_SEITEN.update(seiten)
        self.addCleanup(zurueck)
        self.projekte = os.path.join(self.tmp, "projekte")
        for name in ("Eins", "Zwei", "_alt"):
            os.makedirs(os.path.join(self.projekte, name))
        self.prog = datei(self.tmp, "ki", "llama-server.exe")
        self.modell = datei(self.tmp, "ki", "bonsai.gguf")
        konfig = os.path.join(self.tmp, "konfig.ps1")
        with open(konfig, "w", encoding="utf-8") as f:
            f.write("$JarvisKonfig = @{\n    BonsaiProgramm = '%s'\n    BonsaiModell = '%s'\n    BonsaiPort = 8099\n}\n"
                    % (self.prog, self.modell))
        for ziel, wert in (("KONFIG", konfig), ("PROJEKT_ORDNER", (self.projekte, os.path.join(self.tmp, "weg"))),
                           ("bonsai_zustand", lambda port: "aus")):
            p = mock.patch.object(e, ziel, wert)
            p.start()
            self.addCleanup(p.stop)
        os.makedirs(os.path.join(self.tmp, "daten"))

    def neue_app(self):
        return App(os.path.join(self.tmp, "daten"), module=MODULE, plugins=True)

    @staticmethod
    def stand(app):
        j = app.routen[("GET", "/api/einrichtung")](Anfrage("GET", "/api/einrichtung", {}, {}, {}, app))
        return {x["id"]: x["status"] for x in j["schritte"]}, j["daten"]

    def test_vom_ausschalten_bis_erledigt(self):
        app = self.neue_app()
        status, daten = self.stand(app)
        self.assertEqual(status["plugins"], "offen")
        self.assertEqual([p["id"] for p in daten["plugins"]["liste"]], list(e.PLUGINS))
        self.assertFalse(daten["plugins"]["neustart_noetig"])
        self.assertFalse(daten["kischalter"]["geladen"])
        self.assertFalse(daten["projekte"]["geladen"])

        for pid in e.PLUGINS:
            app.plugins.schalten(pid, True, bestaetigt=True)
        status, daten = self.stand(app)
        self.assertEqual(status["plugins"], "offen", "enabled but not loaded yet")
        self.assertTrue(daten["plugins"]["neustart_noetig"])

        app = self.neue_app()                                   # restart
        status, daten = self.stand(app)
        self.assertEqual(status["plugins"], "erledigt", daten["plugins"])
        self.assertEqual(daten["jarvis"]["port"], 8080, "the saved setting wins over the config script")
        self.assertEqual(daten["kischalter"]["vorschlag"],
                         {"lokalki_programm": self.prog, "lokalki_modell": self.modell})
        self.assertEqual(status["kischalter"], "offen")
        self.assertEqual(daten["projekte"]["vorschlag"], [self.projekte])
        self.assertEqual((daten["projekte"]["anzahl"], daten["projekte"]["vorschlag_anzahl"]), (0, 2))

        fehler, _ = app.einstellungen.aendern({
            "lokalki_programm": self.prog, "lokalki_modell": self.modell, "claudecode_ordner": self.projekte,
            "sehen_an": True, "gesicht_an": True, "anwesenheit_an": True})
        self.assertEqual(fehler, {})
        status, daten = self.stand(app)
        self.assertEqual((status["kischalter"], status["projekte"]), ("erledigt", "erledigt"))
        self.assertEqual(daten["projekte"]["anzahl"], 2)
        self.assertEqual(status["kamera"], "offen", "no face taught yet")
        app.dienste["gesicht"].anlernen("Test", [0.1] * 128)
        self.assertEqual(self.stand(app)[0]["kamera"], "erledigt")

    def test_assistent_nutzt_nur_vorhandene_einstellungen(self):
        for pid in e.PLUGINS:
            App(os.path.join(self.tmp, "daten"), module=MODULE, plugins=True).plugins.schalten(pid, True, True)
        app = App(os.path.join(self.tmp, "daten"), module=STANDARD_MODULE, plugins=True)
        with open(os.path.join(helfer.WURZEL, "web", "app", "einrichtung.js"), encoding="utf-8") as f:
            js = f.read()
        schluessel = ("lokalki_programm", "lokalki_modell", "lokalki_cloud_anbieter", "lokalki_cloud_modell",
                      "gemini_key", "openrouter_key", "claudecode_ordner", "mikro", "weckwort_an", "weckwort",
                      "kosten_limit", "geminilive_kostenlos", "sehen_an", "gesicht_an", "anwesenheit_an")
        for k in schluessel:
            self.assertIn(k, js)
            self.assertIn(k, app.einstellungen.optionen)


@unittest.skipUnless(shutil.which("node"), "node ist nicht installiert")
class KameraSchritt(unittest.TestCase):
    def test_kamerawahl_und_drei_winkel(self):
        """The camera step in a stand-in browser: camera choice, guided capture, Jarvis not reachable."""
        r = subprocess.run([shutil.which("node"), os.path.join(helfer.WURZEL, "tests", "einrichtung_kamera.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
