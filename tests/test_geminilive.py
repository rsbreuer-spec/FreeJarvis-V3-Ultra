"""Tests for the Gemini Live plugin (plugins/geminilive) and the per-page CSP extension in kern/sicherheit."""
import importlib.util
import os
import unittest
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.kern import plugins as plugins_mod
from jarvis.kern import sicherheit

PLUGIN = os.path.join(WURZEL, "plugins", "geminilive")


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_geminilive_test", os.path.join(PLUGIN, "modul.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class CspTest(unittest.TestCase):
    def tearDown(self):
        sicherheit.CONNECT_ERLAUBT.pop("/plugins/x/", None)

    def csp(self, pfad):
        return dict(sicherheit.schutz_kopf(pfad))["Content-Security-Policy"]

    def test_standard_unveraendert(self):
        self.assertEqual(sicherheit.schutz_kopf("/"), sicherheit.SCHUTZ_KOPF)

    def test_nur_eigene_seiten(self):
        sicherheit.CONNECT_ERLAUBT["/plugins/x/"] = ("wss://beispiel.test",)
        self.assertIn("connect-src 'self' wss://beispiel.test;", self.csp("/plugins/x/web/index.html"))
        self.assertIn("connect-src 'self';", self.csp("/plugins/y/web/index.html"))
        self.assertIn("connect-src 'self';", self.csp("/index.html"))

    def test_keine_pfad_tricks(self):
        sicherheit.CONNECT_ERLAUBT["/plugins/x/"] = ("wss://beispiel.test",)
        self.assertIn("connect-src 'self';", self.csp("/plugins/x/../../index.html"))
        self.assertIn("connect-src 'self';", self.csp("/plugins/x/%2e%2e/index.html"))


class GeminiLiveTest(ServerTest):
    module = ("system", "ki", "kosten")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        manifest = {"id": "geminilive", "name": "Gemini Live"}
        with mock.patch.object(plugins_mod.Plugins, "module_laden", return_value=[(manifest, cls.m)]):
            from jarvis import app as app_mod
            orig = app_mod.App.__init__

            def init(self, daten_ordner=None, module=None, plugins=None):
                orig(self, daten_ordner, module=module, plugins=True)
            with mock.patch.object(app_mod.App, "__init__", init):
                super(GeminiLiveTest, cls).setUpClass()

    @classmethod
    def tearDownClass(cls):
        super(GeminiLiveTest, cls).tearDownClass()
        sicherheit.CONNECT_ERLAUBT.pop("/plugins/geminilive/", None)

    def setzen(self, **w):
        fehler, _ = self.app.einstellungen.aendern(w)
        self.assertFalse(fehler)

    def setUp(self):
        self.setzen(gemini_key="", strikt_lokal=False, kosten_limit=0.0, geminilive_kostenlos=True)

    def test_ohne_schluessel_gesperrt(self):
        s, _, j = self.post("/api/plugin/geminilive/start", {})
        self.assertEqual(s, 409)
        self.assertIn("Schlüssel", j["fehler"])

    def test_strikt_lokal_gesperrt(self):
        self.setzen(gemini_key="AIza-geheim", strikt_lokal=True)
        with mock.patch.object(self.m.netz, "json_anfrage") as anfrage:
            s, _, j = self.post("/api/plugin/geminilive/start", {})
        self.assertEqual(s, 409)
        self.assertIn("Strikt lokal", j["fehler"])
        anfrage.assert_not_called()

    def test_token_ohne_schluessel_im_browser(self):
        self.setzen(gemini_key="AIza-geheim")
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz"}) as anfrage:
            s, r, j = self.post("/api/plugin/geminilive/start", {})
        self.assertEqual(s, 200, j)
        self.assertEqual(j["token"], "auth_tokens/kurz")
        self.assertNotIn("AIza-geheim", str(j))
        url, kw = anfrage.call_args[0][0], anfrage.call_args[1]
        self.assertEqual(url, self.m.TOKEN_URL)
        self.assertEqual(kw["kopf"], {"x-goog-api-key": "AIza-geheim"})
        self.assertEqual(kw["daten"]["uses"], 1)
        namen = [w["name"] for w in j["werkzeuge"]]
        self.assertIn("leinwand_zeigen", namen)
        self.assertNotIn("fertig", namen)
        for w in j["werkzeuge"]:
            self.assertNotIn('"type": "object"', str(w).replace("'", '"'))
        # the same session id is reused on reconnect
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/zwei"}):
            _, _, j2 = self.post("/api/plugin/geminilive/start", {"sitzung": j["sitzung"]})
        self.assertEqual(j2["sitzung"], j["sitzung"])

    def test_kostenlimit(self):
        self.setzen(gemini_key="AIza-geheim", kosten_limit=1.0)
        with mock.patch.object(self.app.dienste["kosten"], "monat_usd", return_value=5.0):
            s, _, j = self.post("/api/plugin/geminilive/start", {})
        self.assertEqual(s, 409)
        self.assertIn("Kostenlimit", j["fehler"])

    def test_werkzeug_in_sitzung(self):
        self.setzen(gemini_key="AIza-geheim")
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz"}):
            _, _, j = self.post("/api/plugin/geminilive/start", {})
        self.assertIn("arbeit_liste", [w["name"] for w in j["werkzeuge"]])
        s, _, t = self.roh("POST", "/api/plugin/geminilive/werkzeug",
                           kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=('{"sitzung": "%s", "name": "arbeit_liste", "args": {}}' % j["sitzung"]).encode())
        self.assertEqual(s, 200)
        zeilen = [__import__("json").loads(z) for z in t.splitlines() if z.strip()]
        self.assertEqual(zeilen[-1]["t"], "ergebnis")
        self.assertNotIn("FEHLER", zeilen[-1]["text"])

    def test_werkzeug_unbekannte_sitzung(self):
        s, _, _ = self.post("/api/plugin/geminilive/werkzeug", {"sitzung": "x", "name": "wetter", "args": {}})
        self.assertEqual(s, 400)

    def test_kosten_buchen(self):
        _, _, j = self.post("/api/plugin/geminilive/kosten", {"ein": 60, "aus": 60})
        self.assertEqual(j["usd"], 0)
        self.setzen(geminilive_kostenlos=False)
        _, _, j = self.post("/api/plugin/geminilive/kosten", {"ein": 60, "aus": 60, "bild": 99999})
        self.assertAlmostEqual(j["usd"], 0.023, places=6)

    def test_csp_auf_plugin_seite(self):
        s, r, _ = self.roh("GET", "/api/status")
        self.assertIn("connect-src 'self';", r.getheader("Content-Security-Policy"))
        self.assertIn("/plugins/geminilive/", sicherheit.CONNECT_ERLAUBT)


if __name__ == "__main__":
    unittest.main()
