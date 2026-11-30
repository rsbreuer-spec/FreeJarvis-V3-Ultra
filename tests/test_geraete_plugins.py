"""Plugins on paired devices: which plugin routes a phone may use (plugin.json "geraet_nutzung", "geraet_pc",
"geraet_ohne_pc"), restrictions inside Gemini Live tool calls and the Gemini Live page over the HTTPS listener."""
import http.client
import json
import os
import shutil
import ssl
import tempfile
import threading
import unittest
from unittest import mock

import helfer
from helfer import WURZEL
from test_heimnetz import HeimnetzBasis

from jarvis import VERSION
from jarvis.agenten import werkzeuge
from jarvis.app import App
from jarvis.kern import geraete, sicherheit
from jarvis.kern import plugins as plugins_mod

PLUGINS = ("geminilive", "lokalki", "anwesenheit")
GL = "/api/plugin/geminilive/"
AN = "/api/plugin/anwesenheit/"
KI = "/api/plugin/lokalki/"


def _app_mit_plugins(daten, module):
    pg = plugins_mod.Plugins(daten, VERSION)
    for pid in PLUGINS:
        pg.schalten(pid, True, True)
    return App(daten, module=module, plugins=True)


class GeraetePluginTest(HeimnetzBasis):
    """Loads the real plugins (a copy, so edits in the repository do not matter while the tests run)."""
    module = ("system", "geraete", "ki", "kosten", "homeassistant", "pc")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="jarvis-geraete-plugins-")
        for pid in PLUGINS:
            shutil.copytree(os.path.join(WURZEL, "plugins", pid), os.path.join(cls.tmp, "plugins", pid),
                            ignore=shutil.ignore_patterns("__pycache__"))
        cls.llama = os.path.join(cls.tmp, "llama-server.exe")
        open(cls.llama, "w").close()
        cls.umgebung = mock.patch.dict(os.environ, {"JARVIS_PLUGINS": os.path.join(cls.tmp, "plugins")})
        cls.umgebung.start()
        cls.vorher = set(werkzeuge.REGISTER)
        with mock.patch.object(helfer, "App", _app_mit_plugins):
            super(GeraetePluginTest, cls).setUpClass()
        cls.mods = {pid: cls.app.plugins.geladen[pid]["modul"] for pid in PLUGINS}

    @classmethod
    def tearDownClass(cls):
        super(GeraetePluginTest, cls).tearDownClass()
        for name in set(werkzeuge.REGISTER) - cls.vorher:
            del werkzeuge.REGISTER[name]
        sicherheit.CONNECT_ERLAUBT.pop("/plugins/geminilive/", None)
        cls.umgebung.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        super(GeraetePluginTest, self).setUp()
        self.app.geraete._liste = []
        self.app.plugins.vergessen()
        fehler, _ = self.app.einstellungen.aendern({
            "gemini_key": "AIza-geheim", "strikt_lokal": False, "kosten_limit": 0.0, "pc_an": True,
            "pc_nachfragen": True, "pc_programme": [{"name": "Rechner", "pfad": "calc.exe"}],
            "lokalki_programm": self.llama, "anbieter": "gemini", "anwesenheit_an": True,
            "anwesenheit_ki_schalter": False, "anwesenheit_briefing": False})
        self.assertFalse(fehler)
        # nothing in these tests may touch real processes or the network
        for ziel, name, wert in ((self.mods["lokalki"], "prozesse", []), (self.mods["lokalki"], "gpu", None),
                                 (self.mods["geminilive"].netz, "json_anfrage", {"name": "auth_tokens/kurz"})):
            p = mock.patch.object(ziel, name, return_value=wert)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(self.mods["lokalki"].time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def geraet(self, *rechte):
        return self.koppeln(rechte=list(rechte))[0]

    def senden(self, cookie, pfad, daten=None):
        return self.https("POST", pfad, daten=daten or {}, cookie=cookie)

    def schalten(self, pid, an):
        self.app.plugins.schalten(pid, an, True)

    # ------------------------------------------------------------------ routes
    def test_nutzung_ohne_rechte(self):
        handy = self.geraet()
        s, _, j = self.senden(handy, GL + "start")
        self.assertEqual((s, j.get("token")), (200, "auth_tokens/kurz"), j)
        self.assertEqual(self.senden(handy, GL + "werkzeug", {"sitzung": "x"})[0], 400)
        self.assertEqual(self.senden(handy, GL + "kosten")[0], 200)
        self.assertEqual(self.senden(handy, AN + "bewegung")[0], 200)
        self.assertEqual(self.senden(handy, AN + "gesehen", {"name": "Test"})[0], 200)

    def test_ki_schalter_braucht_pc_recht(self):
        for rechte in ((), ("haus",), ("einstellungen",)):
            cookie = self.geraet(*rechte)
            for pfad in (KI + "freigeben", KI + "laden"):
                self.assertEqual(self.senden(cookie, pfad)[0], 403, (rechte, pfad))
        self.assertEqual(self.app.einstellungen.wert("anbieter"), "gemini")
        pc = self.geraet("pc")
        s, _, j = self.senden(pc, KI + "freigeben")
        self.assertEqual((s, j["ok"]), (200, True), j)
        with mock.patch.object(self.mods["lokalki"], "starten", return_value="") as starten:
            self.assertEqual(self.senden(pc, KI + "laden")[0], 200)
        self.assertEqual(starten.call_args[0][0]["lokalki_programm"], self.llama)

    def test_harness_braucht_pc_recht(self):
        with mock.patch.object(self.mods["lokalki"], "harness_oeffnen", return_value="") as oeffnen:
            for rechte in ((), ("haus",), ("einstellungen",)):
                self.assertEqual(self.senden(self.geraet(*rechte), KI + "harness")[0], 403, rechte)
            oeffnen.assert_not_called()
            self.assertEqual(self.senden(self.geraet("pc"), KI + "harness", {"modus": "chat"})[0], 200)
        oeffnen.assert_called_once_with("chat")
        self.assertNotIn("bonsai_harness_oeffnen", self.werkzeug_starten(self.geraet())[1])
        self.assertIn("bonsai_harness_oeffnen", self.werkzeug_starten(self.geraet("pc"))[1])

    def test_andere_routen_bleiben_gesperrt(self):
        handy = self.geraet("pc", "haus")
        for pfad, daten in (("/api/einstellungen", {"werte": {"pc_an": True}}), (GL + "unbekannt", {}),
                            (GL + "start/", {}), ("/api/plugins/schalten", {"id": "lokalki", "an": False})):
            self.assertEqual(self.senden(handy, pfad, daten)[0], 403, pfad)

    def test_ohne_kopplung(self):
        self.assertEqual(self.senden(None, GL + "start")[0], 401)

    def test_inaktives_plugin(self):
        handy, admin = self.geraet(), self.geraet("einstellungen")
        for pid in PLUGINS:
            self.schalten(pid, False)
        try:
            for pfad in (GL + "start", GL + "werkzeug", GL + "kosten", AN + "gesehen", AN + "bewegung"):
                self.assertEqual(self.senden(handy, pfad)[0], 403, pfad)
            # the routes stay registered until the restart, so the "pc" requirement stays as well
            for pfad in (KI + "freigeben", KI + "laden"):
                self.assertEqual(self.senden(admin, pfad)[0], 403, pfad)
        finally:
            for pid in PLUGINS:
                self.schalten(pid, True)
        self.assertEqual(self.senden(handy, GL + "kosten")[0], 200)

    def test_geaendertes_plugin(self):
        handy = self.geraet()
        neu = os.path.join(self.tmp, "plugins", "geminilive", "neu.txt")
        open(neu, "w").close()
        try:
            self.app.plugins.vergessen()
            self.assertEqual(self.senden(handy, GL + "kosten")[0], 403)
        finally:
            os.remove(neu)
            self.app.plugins.vergessen()
        self.assertEqual(self.senden(handy, GL + "kosten")[0], 200)

    # ------------------------------------------------------------------ restrictions inside tool calls
    def werkzeug_starten(self, cookie):
        s, _, j = self.senden(cookie, GL + "start")
        self.assertEqual(s, 200, j)
        return j["sitzung"], [w["name"] for w in j["werkzeuge"]]

    def werkzeug_strom(self, cookie, sitzung, name, args):
        """Opens the streamed tool request and returns (connection, response)."""
        c = http.client.HTTPSConnection("127.0.0.1", self.heim.port, timeout=10,
                                        context=ssl.create_default_context(cafile=self.ca))
        c.request("POST", GL + "werkzeug", body=json.dumps({"sitzung": sitzung, "name": name, "args": args}).encode(),
                  headers={"Content-Type": "application/json", "X-Jarvis": "1", "Cookie": cookie})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        return c, r

    def ergebnis(self, cookie, sitzung, name, args):
        c, r = self.werkzeug_strom(cookie, sitzung, name, args)
        zeilen = [json.loads(z) for z in r.read().decode("utf-8").splitlines() if z.strip()]
        c.close()
        self.assertEqual(zeilen[-1]["t"], "ergebnis")
        return zeilen[-1]["text"]

    def test_werkzeuge_ohne_pc_recht(self):
        handy = self.geraet()
        sid, namen = self.werkzeug_starten(handy)
        self.assertNotIn("pc", namen)
        self.assertNotIn("ki_umschalten", namen)
        with mock.patch.object(self.app.dienste["pc"], "aktion") as aktion, \
                mock.patch.object(self.mods["lokalki"], "stoppen") as stoppen:
            self.assertIn("gibt es hier nicht", self.ergebnis(handy, sid, "pc", {"aktion": "programm", "ziel": "Rechner"}))
            self.assertIn("gibt es hier nicht", self.ergebnis(handy, sid, "ki_umschalten", {"ziel": "cloud"}))
        aktion.assert_not_called()
        stoppen.assert_not_called()

    def test_einschraenkung_gilt_im_strom(self):
        gesehen = []

        def probe(ktx, a):
            gesehen.append((ktx.s["pc_an"], ktx.s["lokalki_programm"], ktx.app.einstellungen.wert("pc_an"),
                            ktx.app.einstellungen.wert("lokalki_programm")))
            return "ok"
        werkzeuge.registrieren(werkzeuge.Werkzeug("probe_rechte", "Test", {}, probe))
        self.addCleanup(werkzeuge.REGISTER.pop, "probe_rechte")
        for cookie in (self.geraet(), self.geraet("pc")):
            sid, _ = self.werkzeug_starten(cookie)
            self.ergebnis(cookie, sid, "probe_rechte", {})
        self.assertEqual(gesehen, [(False, "", False, ""), (True, self.llama, True, self.llama)])

    def test_pc_werkzeug_braucht_klick_vom_geraet_mit_pc_recht(self):
        pc, ohne = self.geraet("pc"), self.geraet()
        sid, namen = self.werkzeug_starten(pc)
        self.assertIn("pc", namen)
        self.assertIn("ki_umschalten", namen)
        with mock.patch("jarvis.module.pc.programm_starten") as starten:
            c, r = self.werkzeug_strom(pc, sid, "pc", {"aktion": "programm", "ziel": "Rechner"})
            try:
                ev = {}
                while ev.get("typ") != "freigabe":
                    zeile = r.readline()
                    self.assertTrue(zeile, "stream ended without asking for approval")
                    ev = json.loads(zeile)
                antwort = {"id": ev["id"], "ok": True}
                self.assertEqual(self.senden(ohne, "/api/freigabe", antwort)[0], 403)
                starten.assert_not_called()
                self.assertEqual(self.senden(pc, "/api/freigabe", antwort)[0], 200)
                self.assertIn("ERFOLGREICH", r.read().decode("utf-8"))
            finally:
                c.close()
        starten.assert_called_once()

    def test_anwesenheit_laedt_ki_nur_mit_pc_recht(self):
        self.assertFalse(self.app.einstellungen.aendern({"anwesenheit_ki_schalter": True})[0])
        an = self.app.dienste["anwesenheit"]
        geladen = threading.Event()
        with mock.patch.object(an, "_ki_laden", side_effect=geladen.set):
            an.gesehen.clear()
            s, _, j = self.senden(self.geraet(), AN + "gesehen", {"name": "Test"})
            self.assertEqual((s, bool(j["sagen"])), (200, True), j)
            self.assertFalse(geladen.wait(0.5))
            an.gesehen.clear()
            self.assertEqual(self.senden(self.geraet("pc"), AN + "gesehen", {"name": "Test"})[0], 200)
            self.assertTrue(geladen.wait(5))

    def test_einstellungsseite_sieht_echte_werte(self):
        """The settings page sends whole groups back: switched-off values there would overwrite the real ones."""
        s, _, j = self.https("GET", "/api/einstellungen", cookie=self.geraet("einstellungen"))
        self.assertEqual((s, j["werte"]["lokalki_programm"]), (200, self.llama))

    # ------------------------------------------------------------------ Gemini Live page over HTTPS
    def test_gemini_seite_ueber_https(self):
        seite = "/plugins/geminilive/web/index.html"
        s, r, _ = self.https("GET", seite)
        self.assertEqual((s, r.getheader("Location")), (303, "/koppeln.html"))
        handy = self.geraet()
        s, r, _ = self.https("GET", seite, cookie=handy)
        self.assertEqual(s, 200)
        self.assertIn("connect-src 'self' wss://generativelanguage.googleapis.com;",
                      r.getheader("Content-Security-Policy"))
        for recht in ("camera=(self)", "microphone=(self)"):
            self.assertIn(recht, r.getheader("Permissions-Policy"))
        self.assertEqual(self.https("GET", "/plugins/geminilive/web/mikro.js", cookie=handy)[0], 200)
        s, r, _ = self.https("GET", "/", cookie=handy)
        self.assertIn("connect-src 'self';", r.getheader("Content-Security-Policy"))


class ManifestTest(unittest.TestCase):
    def pruefen(self, **mehr):
        return plugins_mod.manifest_pruefen(dict({"id": "abc"}, **mehr), VERSION)

    def test_erlaubt(self):
        m = self.pruefen(geraet_nutzung=["/api/plugin/abc/start", "/api/plugin/abc/a/b-c_d"],
                         geraet_pc=["/api/plugin/abc/laden"], geraet_ohne_pc={"abc_an": False, "abc_pfad": ""})
        self.assertEqual(m["geraet_pc"], ["/api/plugin/abc/laden"])
        self.assertEqual(m["geraet_ohne_pc"], {"abc_an": False, "abc_pfad": ""})
        self.assertNotIn("geraet_nutzung", self.pruefen())

    def test_nur_eigene_routen(self):
        schlecht = ("/api/einstellungen", "/api/plugin/abcd/start", "/api/plugin/xyz/start", "/api/plugin/abc/",
                    "/api/plugin/abc", "/api/plugin/abc/../xyz/start", "/api/plugin/abc/a//b", "/api/plugin/abc/a/",
                    "/api/plugin/abc/a?x=1", "/api/plugin/abc/*", "/api/plugin/abc/start\n", 5)
        for schluessel in ("geraet_nutzung", "geraet_pc"):
            for route in schlecht:
                with self.assertRaises(plugins_mod.PluginFehler, msg=(schluessel, route)):
                    self.pruefen(**{schluessel: ["/api/plugin/abc/gut", route]})
            for wert in ("/api/plugin/abc/start", {"/api/plugin/abc/start": 1}, ["/api/plugin/abc/x"] * 31):
                with self.assertRaises(plugins_mod.PluginFehler, msg=(schluessel, wert)):
                    self.pruefen(**{schluessel: wert})

    def test_nur_eigene_einstellungen_ausschalten(self):
        for wert in ({"pc_an": False}, {"abcd": False}, {"abc_an": True}, {"abc_an": 0}, {"abc_pfad": "x"},
                     ["abc_an"]):
            with self.assertRaises(plugins_mod.PluginFehler, msg=wert):
                self.pruefen(geraet_ohne_pc=wert)

    def test_darf(self):
        nutzung, nur_pc = {"/api/plugin/abc/start"}, {"/api/plugin/abc/laden"}
        darf = lambda pfad, *rechte: geraete.darf("POST", pfad, list(rechte), nutzung, nur_pc)[0]   # noqa: E731
        self.assertTrue(darf("/api/plugin/abc/start"))
        self.assertFalse(darf("/api/plugin/abc/laden"))
        self.assertFalse(darf("/api/plugin/abc/laden", "einstellungen", "haus"))
        self.assertTrue(darf("/api/plugin/abc/laden", "pc"))
        self.assertFalse(darf("/api/plugin/abc/anderes", "pc", "haus"))
        self.assertFalse(geraete.darf("POST", "/api/plugin/abc/start", [])[0], "nothing declared: settings right")


if __name__ == "__main__":
    unittest.main()
