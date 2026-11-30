# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Settings made comfortable: the Windows dialog for folders and programs (only from this PC, checked choice), the
choice of the vision AI, mission defaults and the plain texts of the settings page."""
import ast
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import helfer
from helfer import ServerTest
from jarvis.app import STANDARD_MODULE
from jarvis.kern import dateidialog, pfade
from jarvis.kern.einstellungen import Option
from jarvis.module import pc as pcmodul
from jarvis.module import sehen as sehmodul
from test_heimnetz import HeimnetzBasis

NODE = shutil.which("node")


class Auswahl(unittest.TestCase):
    """The rules for a path chosen in the dialog."""

    def setUp(self):
        self.basis = tempfile.mkdtemp(prefix="jarvis-wahl-")
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.heim = self.ordner("konto")
        self.system = self.ordner("system")
        self.daten = self.ordner("jarvisdaten")
        # temp folders live inside AppData: replace the real protected folders for these tests
        for name, wert in (("systemordner", [self.system]), ("benutzerordner", self.heim)):
            p = mock.patch.object(pcmodul, name, return_value=wert)
            p.start()
            self.addCleanup(p.stop)

    def ordner(self, *teile):
        p = os.path.join(self.basis, *teile)
        os.makedirs(p, exist_ok=True)
        return p

    def datei(self, *teile):
        self.ordner(*teile[:-1])
        p = os.path.join(self.basis, *teile)
        open(p, "wb").close()
        return p

    def test_normaler_ordner_mit_namensvorschlag(self):
        p = self.ordner("konto", "Rechnungen")
        self.assertEqual(pcmodul.auswahl_pruefen("ordner", p.replace(os.sep, "/"), self.daten), (p, "Rechnungen"))

    def test_langer_name_wird_gekuerzt(self):
        p = self.ordner("konto", "x" * 60)
        self.assertEqual(pcmodul.auswahl_pruefen("ordner", p, self.daten)[1], "x" * 40)

    def test_gesperrte_ordner(self):
        for p in (self.system, self.ordner("system", "drin"), self.heim, self.basis, self.daten,
                  os.path.splitdrive(self.basis)[0] + os.sep, pfade.WURZEL, os.path.join(pfade.WURZEL, "jarvis"),
                  os.path.dirname(pfade.WURZEL)):
            with self.assertRaises(pcmodul.PCFehler, msg=p):
                pcmodul.auswahl_pruefen("ordner", p, self.daten)

    def test_ungueltige_pfade(self):
        for p in ("", "relativ", os.path.join(self.basis, "fehlt"), self.datei("konto", "a.txt"),
                  os.path.join(self.heim, "datei.txt:strom"), os.path.join(self.heim, "CON"),
                  os.path.join(self.basis, "y" * 400)):
            with self.assertRaises(pcmodul.PCFehler, msg=p):
                pcmodul.auswahl_pruefen("ordner", p, self.daten)

    def test_programm_nur_exe(self):
        exe = self.datei("system", "Editor", "Editor.EXE")      # programs may live in system folders
        self.assertEqual(pcmodul.auswahl_pruefen("programm", exe, self.daten), (exe, "Editor"))
        for name in ("a.bat", "a.cmd", "a.ps1", "a.lnk", "a.vbs", "a.msi", "a.exe.txt", "ohne"):
            with self.assertRaises(pcmodul.PCFehler, msg=name):
                pcmodul.auswahl_pruefen("programm", self.datei("konto", name), self.daten)
        for p in (self.heim, os.path.join(self.heim, "fehlt.exe")):
            with self.assertRaises(pcmodul.PCFehler, msg=p):
                pcmodul.auswahl_pruefen("programm", p, self.daten)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_echte_systemordner(self):
        mock.patch.stopall()
        for p in (os.environ["SystemRoot"], os.environ["ProgramFiles"], os.environ["APPDATA"], os.path.expanduser("~"),
                  os.path.dirname(os.path.expanduser("~"))):
            with self.assertRaises(pcmodul.PCFehler, msg=p):
                pcmodul.auswahl_pruefen("ordner", p)


class Dialog(unittest.TestCase):
    def test_skript_ist_gueltiges_python(self):
        ast.parse(dateidialog.SKRIPT)

    def antwort(self, code=0, ausgabe=b""):
        return subprocess.CompletedProcess([], code, ausgabe, b"")

    def test_pfad_mit_umlauten_und_abbruch(self):
        with mock.patch.object(dateidialog.subprocess, "run", return_value=self.antwort(0, "C:/Bücher/ä".encode())) as run:
            self.assertEqual(dateidialog.oeffnen("ordner"), os.path.normpath("C:/Bücher/ä"))
        self.assertEqual(run.call_args[0][0][-1], "ordner")
        with mock.patch.object(dateidialog.subprocess, "run", return_value=self.antwort()):
            self.assertEqual(dateidialog.oeffnen("programm"), "")

    def test_fehler_und_nur_ein_fenster(self):
        for fehler in (OSError(), subprocess.TimeoutExpired("x", 1)):
            with mock.patch.object(dateidialog.subprocess, "run", side_effect=fehler):
                with self.assertRaises(dateidialog.DialogFehler):
                    dateidialog.oeffnen("ordner")
        with mock.patch.object(dateidialog.subprocess, "run", return_value=self.antwort(1)):
            with self.assertRaises(dateidialog.DialogFehler):
                dateidialog.oeffnen("ordner")

        def zweiter(*a, **kw):
            with self.assertRaises(dateidialog.DialogFehler):
                dateidialog.oeffnen("ordner")
            return self.antwort()
        with mock.patch.object(dateidialog.subprocess, "run", side_effect=zweiter):
            self.assertEqual(dateidialog.oeffnen("ordner"), "")
        with self.assertRaises(ValueError):
            dateidialog.oeffnen("datei; rm")


class DialogRoute(HeimnetzBasis):
    """POST /api/pc/waehlen with a mocked dialog."""

    def waehlen(self, ergebnis, art="ordner", **kw):
        with mock.patch.object(dateidialog, "oeffnen", return_value=ergebnis) as offen:
            s, _, j = self.post("/api/pc/waehlen", {"art": art}, **kw)
        return s, j, offen

    def test_auswahl_vom_pc(self):
        basis = tempfile.mkdtemp(prefix="jarvis-wahl-")
        self.addCleanup(shutil.rmtree, basis, True)
        with mock.patch.object(pcmodul, "systemordner", return_value=[]), \
                mock.patch.object(pcmodul, "benutzerordner", return_value=os.path.join(basis, "konto")):
            os.makedirs(os.path.join(basis, "Fotos"))
            s, j, offen = self.waehlen(os.path.join(basis, "Fotos"))
            self.assertEqual((s, j), (200, {"ok": True, "pfad": os.path.join(basis, "Fotos"), "name": "Fotos"}))
            offen.assert_called_once_with("ordner")
            _, j, _ = self.waehlen(self.daten)
            self.assertFalse(j["ok"], "the data folder with the keys is refused")
        _, j, _ = self.waehlen("")
        self.assertEqual((j["ok"], j["abgebrochen"]), (False, True))
        with mock.patch.object(dateidialog, "oeffnen", side_effect=dateidialog.DialogFehler("kein Fenster")):
            _, _, j = self.post("/api/pc/waehlen", {"art": "ordner"})
        self.assertEqual((j["ok"], j["fehler"]), (False, "kein Fenster"))

    def test_nie_von_geraeten_oder_aus_dem_heimnetz(self):
        mit_allem, _, _ = self.koppeln(rechte=["pc", "haus", "einstellungen"])
        with mock.patch.object(dateidialog, "oeffnen", return_value="") as offen:
            for cookie in (None, mit_allem):
                s, _, _ = self.https("POST", "/api/pc/waehlen", daten={"art": "ordner"}, cookie=cookie)
                self.assertIn(s, (401, 403))
        offen.assert_not_called()

    def test_schutz_gegen_fremde_seiten(self):
        with mock.patch.object(dateidialog, "oeffnen", return_value="") as offen:
            koerper = b'{"art": "ordner"}'
            gut = {"Content-Type": "application/json", "X-Jarvis": "1"}
            for kopf, host in (({"Content-Type": "application/json"}, None), (dict(gut, Origin="https://evil.example"), None),
                               (dict(gut, **{"Sec-Fetch-Site": "cross-site"}), None), (gut, "evil.example:%d" % self.port),
                               ({"Content-Type": "text/plain", "X-Jarvis": "1"}, None)):
                s = self.roh("POST", "/api/pc/waehlen", kopf=kopf, koerper=koerper, host=host)[0]
                self.assertIn(s, (403, 415), (kopf, host))
            self.assertEqual(self.get("/api/pc/waehlen")[0], 405)
            s, _, _ = self.post("/api/pc/waehlen", {"art": "datei"})
            self.assertEqual(s, 400)
        offen.assert_not_called()


class BildKI(ServerTest):
    module = ("system", "ki", "kosten", "sehen")

    def s(self, **werte):
        s = self.app.einstellungen.alle()
        s.update(dict({"anbieter": "openai", "modell": "bonsai", "openai_url": "http://127.0.0.1:8080/v1",
                       "sehen_modell": "", "strikt_lokal": False, "sehen_cloud": False, "modell_favoriten": []}, **werte))
        return s

    def test_wahl(self):
        o = self.app.einstellungen.optionen["sehen_anbieter"]
        self.assertEqual(o.standard, "lokal")
        for wert in ("lokal", "gemini", "wie_ki"):            # stored values of before stay valid
            self.assertEqual(o.pruefen(wert), wert)
        self.assertNotIn("Ollama", o.namen["lokal"])

    def test_lokal_mit_bild_modul(self):
        with mock.patch.object(sehmodul.netz, "json_anfrage",
                               return_value={"modalities": {"vision": True}, "model_alias": "bonsai-2.5-27b"}) as anfrage:
            self.assertEqual(self.app.dienste["sehen"].ziel(self.s(sehen_anbieter="lokal")),
                             ("openai", "bonsai-2.5-27b", False))
        self.assertEqual(anfrage.call_args[0][0], "http://127.0.0.1:8080/props")

    def test_lokal_ohne_bild_modul(self):
        with mock.patch.object(sehmodul.netz, "json_anfrage", return_value={"modalities": {"vision": False}}), \
                mock.patch.object(sehmodul.anbieter, "lokales_modell", return_value=""):
            with self.assertRaises(sehmodul.JarvisFehler) as f:
                self.app.dienste["sehen"].ziel(self.s(sehen_anbieter="lokal"))
            self.assertIn("Bild-Modul", f.exception.text)
            self.assertEqual(self.app.dienste["sehen"].status(self.s())["lokal"], {"bereit": False, "weg": ""})

    def test_bild_modul_nie_im_internet(self):
        with mock.patch.object(sehmodul.netz, "json_anfrage") as anfrage:
            self.assertEqual(sehmodul.bild_modul(self.s(openai_url="https://8.8.8.8/v1")), "")
        anfrage.assert_not_called()

    def test_gemini_nur_mit_erlaubnis(self):
        sehen = self.app.dienste["sehen"]
        favorit = [{"anbieter": "gemini", "modell": "gemini-neu", "namen": "Neon"}]
        for werte in ({}, {"sehen_cloud": True, "strikt_lokal": True}):
            with self.assertRaises(sehmodul.JarvisFehler, msg=werte):
                sehen.ziel(self.s(sehen_anbieter="gemini", gemini_key="k", **werte))
        with self.assertRaises(sehmodul.JarvisFehler) as f:
            sehen.ziel(self.s(sehen_anbieter="gemini", sehen_cloud=True, gemini_key=""))
        self.assertIn("Schlüssel", f.exception.text)
        s = self.s(sehen_anbieter="gemini", sehen_cloud=True, gemini_key="k", modell_favoriten=favorit)
        self.assertEqual(sehen.ziel(s), ("gemini", "gemini-neu", True))
        self.assertEqual(sehen.ziel(dict(s, sehen_modell="gemini-eigen"))[1], "gemini-eigen")

    def test_status_route(self):
        with mock.patch.object(sehmodul, "bild_modul", return_value="bonsai"):
            s, _, j = self.get("/api/sehen/status")
        self.assertEqual((s, j["lokal"]), (200, {"bereit": True, "weg": "bonsai"}))
        self.assertIn("schluessel", j["gemini"])


class Datenschutz(ServerTest):
    module = STANDARD_MODULE

    def test_fotos_an_gemini_werden_angezeigt(self):
        for werte, raus in (({"sehen_cloud": True}, True), ({"sehen_cloud": False}, False),
                            ({"sehen_cloud": True, "strikt_lokal": True}, False)):
            self.app.einstellungen.aendern(dict({"sehen_an": True, "sehen_anbieter": "gemini", "strikt_lokal": False},
                                                **werte))
            _, _, j = self.get("/api/datenschutz/uebersicht")
            z = {x["bereich"]: x["raus"] for x in j["zeilen"]}
            self.assertEqual(z["Kamera & Bildschirm"], raus, werte)

    def test_missionen_vorgaben(self):
        o = self.app.einstellungen.optionen
        self.assertEqual((o["agent_max_schritte"].standard, o["agent_max_minuten"].standard,
                          o["agent_max_eur"].standard, o["agent_modus"].standard), (12, 20, 0.5, "auto"))
        self.assertEqual(o["agent_modus"].wahl, ["auto", "nativ", "steuerzeilen"])

    def alle_optionen(self):
        """The running schema plus the options of every installed plugin, loaded without activating it."""
        liste = {o["schluessel"]: o for o in self.app.einstellungen.schema()}
        for datei in glob.glob(os.path.join(helfer.WURZEL, "plugins", "*", "modul.py")):
            name = "jarvis_test_texte_" + os.path.basename(os.path.dirname(datei))
            spec = importlib.util.spec_from_file_location(name, datei, submodule_search_locations=None)
            modul = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modul)
            for o in getattr(modul, "OPTIONEN", []):
                self.assertIsInstance(o, Option)
                liste.setdefault(o.schluessel, o.beschreibung())
        return list(liste.values())

    @unittest.skipUnless(NODE, "node ist nicht installiert")
    def test_texte_der_einstellungsseite(self):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", "einstellungen.js")], capture_output=True,
                           input=json.dumps({"optionen": self.alle_optionen()}).encode("utf-8"), timeout=60)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr).decode("utf-8", "replace"))

    def test_seite_laedt_die_texte_zuerst(self):
        with open(os.path.join(helfer.WURZEL, "web", "einstellungen.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertLess(html.index("/kern/einstellungen-texte.js"), html.index('/kern/einstellungen.js'))
        with open(os.path.join(helfer.WURZEL, "web", "kern", "einstellungen-texte.js"), encoding="utf-8") as f:
            js = f.read()
        for verboten in ("innerHTML", "insertAdjacentHTML", "eval(", "new Function"):
            self.assertNotIn(verboten, js)


if __name__ == "__main__":
    unittest.main()
