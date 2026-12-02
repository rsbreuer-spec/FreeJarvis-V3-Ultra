"""The chain ("Kette (günstig)", jarvis/module/kette.py): which model thinks in a chain conversation, the book of chain
conversations with costs and stage times, the line in the cost overview, the plugin's switch and tone, and the browser
side (tests/kette.js, run with node)."""
import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from helfer import WURZEL
from test_chat import ChatBasis
from test_gemini_tts import TON, Basis as TtsBasis, fertig, stueck

from jarvis.kern import gemini_tts
from jarvis.ki import anbieter
from jarvis.module import kette

NODE = shutil.which("node")
ID = "0123456789abcdef0123456789abcdef"
GEMINI = "/gem/chat/completions"


def _plugin():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_geminilive_test_kette",
                                                  os.path.join(WURZEL, "plugins", "geminilive", "modul.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeApp(object):
    def __init__(self, daten):
        self.daten = daten


class Buch(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="jarvis-kette-")
        self.addCleanup(shutil.rmtree, self.ordner, True)
        self.buch = kette.KettenBuch(FakeApp(self.ordner))

    def test_ein_gespraech_mit_allen_teilen(self):
        self.buch.text(ID, "gemini-4-hydrogen", {"ein": 1000, "aus": 200})
        self.buch.stimme(ID, gemini_tts.MODELL, 120, {"ein": 40, "aus": 250}, 10.0)
        self.buch.melden(ID, 90, False, {"text": 1500, "token": 2300, "audio": 2900, "antwort": 3100, "fertig": 9000,
                                         "zeichen": 120, "boese": "x"})
        self.buch.melden(ID, 120, True, None)
        e, = self.buch.gespraeche
        self.assertEqual((e["text_ein"], e["text_aus"], e["tts_zeichen"], e["tts_aus"], e["dauer"], e["ende"]),
                         (1000, 200, 120, 250, 120, True))
        # list prices: Hydrogen 1.50/7.50, Flash TTS 0.50/9.00 (until 31.12.2026) per 1M tokens
        text = kette.listenpreis("gemini-4-hydrogen", 1000, 200)
        tts = kette.listenpreis(gemini_tts.MODELL, 40, 250)
        self.assertAlmostEqual(text, (1000 * 1.5 + 200 * 7.5) / 1e6, places=6)
        self.assertAlmostEqual(e["usd"], text + tts, places=6)
        self.assertEqual(e["runden"], [{"text": 1500, "token": 2300, "audio": 2900, "antwort": 3100, "fertig": 9000,
                                        "zeichen": 120}])
        # kept on disk
        wieder = kette.KettenBuch(FakeApp(self.ordner))
        self.assertEqual(wieder.gespraeche[0]["tts_ein"], 40)

    def test_woche_und_median(self):
        for i, (dauer, ms) in enumerate(((60, 2000), (120, 3000), (60, 4000))):
            k = "%032x" % (i + 1)
            self.buch.text(k, "gemini-4-hydrogen", {"ein": 2000, "aus": 100})
            self.buch.melden(k, dauer, True, {"audio": ms, "unterbrochen": i == 2})
        alt = "%032x" % 99                                     # older than seven days: not counted
        self.buch.melden(alt, 600, True, {"audio": 99000})
        self.buch.gespraeche[-1]["start"] = (datetime.datetime.now() - datetime.timedelta(days=9)).isoformat()
        w = self.buch.woche(lambda usd: usd * 0.86)
        self.assertEqual((w["anzahl"], w["minuten"], w["runden"], w["unterbrochen"]), (3, 4.0, 3, 1))
        self.assertEqual(w["stufen_ms"]["audio"], 3000)
        self.assertIsNone(w["stufen_ms"]["token"])
        usd = 3 * (2000 * 1.5 + 100 * 7.5) / 1e6
        self.assertAlmostEqual(w["eur"], usd * 0.86, places=4)
        self.assertAlmostEqual(w["ct_pro_minute"], usd * 0.86 / 4 * 100, places=2)
        self.assertEqual(w["teile"]["text_anfragen"], 3)

    def test_falsche_kennung_bucht_nichts(self):
        self.buch.text("abc", "gemini-4-hydrogen", {"ein": 5, "aus": 5})
        self.buch.stimme(None, gemini_tts.MODELL, 5, {"ein": 1, "aus": 1}, 1)
        self.assertEqual(self.buch.gespraeche, [])
        self.assertEqual(self.buch.woche(lambda u: u)["ct_pro_minute"], None)

    def test_gehirn(self):
        s = {"kette_modell": "gemini-4-hydrogen", "gemini_key": "k", "strikt_lokal": False}
        self.assertEqual(kette.gehirn(s), ("gemini", "gemini-4-hydrogen"))
        self.assertIsNone(kette.gehirn(dict(s, gemini_key="")))
        self.assertIsNone(kette.gehirn(dict(s, strikt_lokal=True)))
        self.assertIsNone(kette.gehirn(dict(s, kette_modell=" ")))


class Plugin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _plugin()

    def test_sprachmodus(self):
        s = {"sprachmodus": "kette", "gemini_key": "k", "strikt_lokal": False}
        self.assertEqual(self.m.sprachmodus(s), "kette")
        self.assertEqual(self.m.sprachmodus(dict(s, gemini_key="")), "klassisch")
        self.assertEqual(self.m.sprachmodus(dict(s, strikt_lokal=True)), "klassisch")
        self.assertEqual(self.m.sprachmodus(dict(s, sprachmodus="gemini_live")), "gemini_live")
        self.assertEqual(self.m.sprachmodus(dict(s, sprachmodus="quatsch")), "klassisch")
        o = next(x for x in self.m.OPTIONEN if x.schluessel == "sprachmodus")
        self.assertIn("kette", o.wahl)
        self.assertEqual(o.namen["kette"], "Kette (günstig)")

    def test_gespraechston_wie_live(self):
        s = {"geminilive_persoenlichkeit": "swag", "geminilive_anweisung": "Nenn mich Ralph.", "persona_aktiv": ""}
        ton = self.m.gespraechston(s)
        self.assertIn(self.m.GESPRAECH, ton)
        self.assertIn(self.m.SWAG, ton)
        self.assertTrue(ton.endswith("Nenn mich Ralph."))
        ohne = self.m.gespraechston(dict(s, geminilive_persoenlichkeit="keine", geminilive_anweisung=""))
        self.assertNotIn(self.m.SWAG, ohne)
        profil = dict(s, persona_aktiv="ruhig", persona_profile=[{"name": "ruhig", "text": "Ganz ruhig."}])
        self.assertNotIn(self.m.SWAG, self.m.gespraechston(profil), "an active profile wins (it is in the chat prompt)")


class Chat(ChatBasis):
    def setUp(self):
        super(Chat, self).setUp()
        alt = anbieter.GEMINI_BASIS
        anbieter.GEMINI_BASIS = self.ki.url + "/gem"
        self.addCleanup(setattr, anbieter, "GEMINI_BASIS", alt)
        pause = mock.patch.object(anbieter, "GEMINI_PAUSEN", (0, 0))
        pause.start()
        self.addCleanup(pause.stop)
        self.einstellen(gemini_key="AIza-test", kette_modell="gemini-4-hydrogen", privat_woerter="geheimprojekt",
                        openai_url="https://api.openai.com/v1")
        self.buch = self.app.dienste["kette"]
        self.buch.gespraeche.clear()
        self.app.dienste["live_ton"] = lambda s: "GESPRÄCH: wie am Telefon"
        self.addCleanup(self.app.dienste.pop, "live_ton", None)

    def modell(self, ev):
        m, = self.typ(ev, "modell")
        return m["anbieter"], m["modell"]

    def test_kette_denkt_mit_ihrem_modell_und_bucht(self):
        ev = self.chat("Erzähl mir was über Wolken", gesprochen=True, kette=ID)
        self.assertEqual(self.modell(ev), ("gemini", "gemini-4-hydrogen"))
        gesendet = self.gesendete_texte(GEMINI)
        self.assertIn("GESPRÄCH: wie am Telefon", gesendet)
        self.assertIn("Spracherkennung", gesendet)
        e, = self.buch.gespraeche
        self.assertEqual((e["id"], e["text_ein"], e["text_aus"], e["text_anfragen"]), (ID, 9, 4, 1))
        self.assertAlmostEqual(e["usd"], kette.listenpreis("gemini-4-hydrogen", 9, 4), places=6)
        k = self.get("/api/kosten")[2]
        self.assertEqual(k["kette"]["anzahl"], 1)

    def test_ohne_kette_das_modell_im_kopf(self):
        for extra in ({"gesprochen": True}, {"kette": ID}, {"gesprochen": True, "kette": "nicht-hex"}):
            ev = self.chat("Erzähl mir was über Wolken", **extra)
            self.assertEqual(self.modell(ev), ("ollama", "lokal:1b"), extra)
            self.assertNotIn("GESPRÄCH: wie am Telefon", self.gesendete_texte("/api/chat"))
        self.assertEqual(self.buch.gespraeche, [])

    def test_strikt_lokal_und_privat_bleiben_lokal(self):
        ev = self.chat("Wie läuft das Geheimprojekt?", gesprochen=True, kette=ID)
        self.assertEqual(self.modell(ev)[0], "ollama")
        self.assertEqual(self.gesendete_texte(GEMINI), "")
        self.einstellen(strikt_lokal=True)
        ev = self.chat("Erzähl mir was über Wolken", gesprochen=True, kette=ID)
        self.assertEqual(self.modell(ev)[0], "ollama")

    def test_melden_und_woche(self):
        s, _, r = self.post("/api/kette", {"kette": ID, "dauer": 42, "runde": {"text": 400, "audio": 1800}})
        self.assertEqual((s, r["ok"]), (200, True))
        s, _, r = self.post("/api/kette", {"kette": "../x", "dauer": 1})
        self.assertEqual(s, 400)
        w = self.get("/api/kette")[2]
        self.assertEqual((w["anzahl"], w["minuten"], w["stufen_ms"]["audio"]), (1, 0.7, 1800))


class Stimme(TtsBasis):
    module = TtsBasis.module + ("kette",)

    def test_vorgelesenes_zaehlt_zum_gespraech(self):
        buch = self.app.dienste["kette"]
        buch.gespraeche.clear()
        self.google.plan = [(200, [stueck(TON), stueck(TON), fertig()])]
        s, zeilen = self.sprich("Klar, mach ich.", kette=ID)
        self.assertEqual(s, 200, zeilen)
        e, = buch.gespraeche
        self.assertEqual((e["tts_zeichen"], e["tts_ein"], e["tts_aus"], e["tts_anfragen"], e["tts_sekunden"]),
                         (len("Klar, mach ich."), 20, 105, 1, 1.0))
        self.assertAlmostEqual(e["usd"], kette.listenpreis(gemini_tts.MODELL, 20, 105), places=6)
        self.sprich("Ohne Gespräch.")
        self.assertEqual(len(buch.gespraeche), 1)


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Browser(unittest.TestCase):
    def test_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "kette.js")], capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr).decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
