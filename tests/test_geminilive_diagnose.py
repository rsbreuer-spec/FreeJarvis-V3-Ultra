"""Diagnostic log of the wake word path: the plugin route that writes daten/logs/weckwort.log, and the browser side
(run with node)."""
import io
import os
import shutil
import subprocess
import time
import unittest
import urllib.error
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis import app as app_mod
from jarvis.agenten import werkzeuge
from jarvis.kern import plugins as plugins_mod
from jarvis.kern import sicherheit
from test_geminilive import _modul

NODE = shutil.which("node")
PFAD = "/api/plugin/geminilive/diagnose"
UHR = 1700000000123


def eintrag(name="test", **d):
    return {"t": 1234, "u": UHR, "e": name, "d": d}


class Route(ServerTest):
    module = ("system", "ki", "kosten", "gedaechtnis", "websuche")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        cls.vorher = set(werkzeuge.REGISTER)
        orig = app_mod.App.__init__

        def init(self, daten_ordner=None, module=None, plugins=None):
            orig(self, daten_ordner, module=module, plugins=True)
        geladen = [({"id": "geminilive", "name": "Gemini Live"}, cls.m)]
        with mock.patch.object(plugins_mod.Plugins, "module_laden", return_value=geladen), \
                mock.patch.object(app_mod.App, "__init__", init):
            super(Route, cls).setUpClass()

    @classmethod
    def tearDownClass(cls):
        super(Route, cls).tearDownClass()
        sicherheit.CONNECT_ERLAUBT.pop("/plugins/geminilive/", None)
        for seite in ("/", "/index.html"):
            sicherheit.CONNECT_SEITEN.pop(seite, None)
        for name in set(werkzeuge.REGISTER) - cls.vorher:
            del werkzeuge.REGISTER[name]

    def setzen(self, **w):
        fehler, _ = self.app.einstellungen.aendern(w)
        self.assertFalse(fehler)

    def setUp(self):
        self.setzen(geminilive_weckwort_log=True, gemini_key="", strikt_lokal=False)
        shutil.rmtree(os.path.join(self.daten, "logs"), ignore_errors=True)
        self.datei = os.path.join(self.daten, "logs", "weckwort.log")

    def zeilen(self, datei=None):
        with open(datei or self.datei, encoding="utf-8") as f:
            return f.read().splitlines()

    def senden(self, eintraege, seite="ab12", **kw):
        return self.post(PFAD, {"seite": seite, "eintraege": eintraege}, **kw)


    def test_haengt_zeilen_an(self):
        s, _, j = self.senden([eintrag("treffer", score=0.912, schwelle=0.5, grund="läuft schon", ok=False)])
        self.assertEqual((s, j), (200, {"ok": True, "an": True, "geschrieben": 1}))
        self.senden([eintrag("zweiter")])
        erste, zweite = self.zeilen()
        uhr = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(UHR // 1000)) + ".123"
        self.assertEqual(erste, uhr + '  +    1234 ms  [ab12]  treffer  score=0.912  schwelle=0.5  '
                                      'grund="läuft schon"  ok=nein')
        self.assertTrue(zweite.endswith("  zweiter"))

    def test_keine_geheimnisse_und_nichts_grosses(self):
        self.setzen(gemini_key="AIzaSehrGeheim1234567890abcdefghijklmn")
        s, _, j = self.senden([eintrag(
            "x\ny", a="key AIzaSehrGeheim1234567890abcdefghijklmn", b="auth_tokens/kurzes-token-123",
            c="wss://x?access_token=abc123def456&y=1", d="zeile1\nzeile2 zeile3", e="A" * 5000,
            pcm=[1, 2, 3], tief={"a": 1}, nichts=None)], seite="s\ne\nit" * 9)
        self.assertEqual(s, 200, j)
        zeilen = self.zeilen()
        self.assertEqual(len(zeilen), 1, "one entry stays one line")
        for nie in ("SehrGeheim", "kurzes-token", "abc123def456", "pcm", "tief", "nichts", "A" * 201):
            self.assertNotIn(nie, zeilen[0])
        self.assertIn("zeile1 zeile2 zeile3", zeilen[0])
        self.assertIn("A" * 200, zeilen[0])
        self.assertLess(len(zeilen[0]), 800)

    def test_ungueltige_eintraege(self):
        for falsch in (None, "text", {}, [eintrag()] * 101):
            s, _, _ = self.senden(falsch)
            self.assertEqual(s, 400, str(falsch)[:40])
        s, _, j = self.senden([1, "a", {}, {"e": "ohne Uhr"}, {"e": "x", "u": "gestern"}, {"e": "x", "u": 1e18},
                               {"e": 5, "u": UHR}, {"e": "ohne t", "u": UHR, "d": [1]}])
        self.assertEqual((s, j["geschrieben"]), (200, 1))
        self.assertEqual(len(self.zeilen()), 1)
        self.assertIn("+       - ms  [ab12]  ohne t", self.zeilen()[0])
        s, _, t = self.roh("POST", PFAD, kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=b'{"eintraege": [{"e": "x", "u": NaN, "d": {"a": Infinity}}]}')
        self.assertEqual(s, 200, t)
        self.assertEqual(len(self.zeilen()), 1)

    def test_groesse_begrenzt_und_rotiert(self):
        self.assertEqual(self.m.LOG_GRENZE, 1_000_000)
        with mock.patch.object(self.m, "LOG_GRENZE", 2000):
            for i in range(30):
                self.senden([eintrag("runde-%02d" % i, text="x" * 150)])
        self.assertLessEqual(os.path.getsize(self.datei), 2000)
        self.assertLessEqual(os.path.getsize(self.datei + ".1"), 2000)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.datei))), ["weckwort.log", "weckwort.log.1"])
        self.assertIn("runde-29", self.zeilen()[-1])

    def test_nur_eigene_seite(self):
        koerper = b'{"eintraege": []}'
        for kopf in ({"Content-Type": "application/json"},
                     {"Content-Type": "application/json", "X-Jarvis": "1", "Origin": "https://evil.example"}):
            self.assertEqual(self.roh("POST", PFAD, kopf=kopf, koerper=koerper)[0], 403)
        self.assertEqual(self.get(PFAD)[0], 405)
        self.assertFalse(os.path.exists(self.datei))

    def test_abschaltbar(self):
        option = self.app.einstellungen.optionen["geminilive_weckwort_log"]
        self.assertEqual((option.standard, option.gruppe), (True, "geminilive"))
        self.assertIs(self.get("/api/plugin/geminilive/status")[2]["diagnose"], True)
        self.setzen(geminilive_weckwort_log=False)
        self.assertIs(self.get("/api/plugin/geminilive/status")[2]["diagnose"], False)
        s, _, j = self.senden([eintrag()])
        self.assertEqual((s, j), (200, {"ok": True, "an": False}))
        self.setzen(gemini_key="AIza-geheim")
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz"}):
            self.assertEqual(self.post("/api/plugin/geminilive/start", {})[0], 200)
        self.assertFalse(os.path.exists(self.datei))

    def test_server_misst_den_tokenabruf(self):
        self.post("/api/plugin/geminilive/start", {})                            # no key
        self.setzen(gemini_key="AIza-geheim")
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz-und-geheim"}):
            self.assertEqual(self.post("/api/plugin/geminilive/start", {})[0], 200)
        fehler = urllib.error.HTTPError(self.m.TOKEN_URL, 503, "x", {},
                                        io.BytesIO(b'{"error": {"message": "unavailable"}}'))
        with mock.patch.object(self.m.netz, "json_anfrage", side_effect=fehler):
            self.assertEqual(self.post("/api/plugin/geminilive/start", {})[0], 502)
        text = "\n".join(self.zeilen())
        for teil in ("[srv]  server.start-abgelehnt", "server.token-von-google  google_ms=", "erhalten=ja",
                     "server.start-antwort  gesamt_ms=", "server.token-fehler  google_ms=", "unavailable"):
            self.assertIn(teil, text)
        self.assertNotIn("kurz-und-geheim", text)
        self.assertNotIn("AIza-geheim", text)

    def test_unschreibbares_log_stoert_keinen_anruf(self):
        self.setzen(gemini_key="AIza-geheim")
        with mock.patch.object(self.m.Diagnose, "schreiben", side_effect=OSError("voll")), \
                mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz"}), \
                mock.patch.object(self.m.protokoll, "fehler"):
            self.assertEqual(self.post("/api/plugin/geminilive/start", {})[0], 200)


@unittest.skipUnless(NODE, "node ist nicht installiert")
class ImBrowser(unittest.TestCase):
    def test_log_im_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "weckwort_log.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 10, ausgabe)


if __name__ == "__main__":
    unittest.main()
