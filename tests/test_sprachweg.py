"""Spoken questions and project questions on the chat path (jarvis/ki/sprachweg.py), the spoken form of words
(setting "aussprache") for Phonon and Piper."""
import json
import unittest

from jarvis.ki import sprachweg
from jarvis.module import stimme
from test_chat import ChatBasis

NAMEN = ["Lumora", "Jarvis", "RBE Events Webseite", "RBE Media", "MPS Webseite", "Sommer an der Enz App", "BUD eV"]


class FakeCC(object):
    """Stands in for plugins/claudecode: project folders and the read-only projekt_stand."""

    def __init__(self):
        self.gelesen = []

    def _projekte(self, s):
        return {n: "C:/p/" + n for n in NAMEN}

    def projekt_stand(self, ktx, a):
        self.gelesen.append(a["projekt"])
        return "Projekt %s\nOffene Aufgaben (2, erledigt 5):\n- Beamer kalibrieren\n- MCP testen" % a["projekt"]


class Namen(unittest.TestCase):
    def test_projekt_im_text(self):
        f = sprachweg.projekt_name
        self.assertEqual(f(NAMEN, "Welche Aufgaben sind bei Lumora offen?"), "Lumora")
        self.assertEqual(f(NAMEN, "wie ist der stand bei lumora"), "Lumora")
        self.assertEqual(f(NAMEN, "Was steht bei der RBE Events Webseite an?"), "RBE Events Webseite")
        self.assertEqual(f(NAMEN, "Stand bei Sommer an der Enz?"), "Sommer an der Enz App", "a distinctive word")
        self.assertIsNone(f(NAMEN, "Wie ist der Stand bei RBE?"), "RBE is in two names")
        self.assertEqual(f(NAMEN, "Hey Jarvis, was ist bei Lumora offen?", ("Jarvis",)), "Lumora",
                         "the assistant's name is only the project if nothing else fits")
        self.assertEqual(f(NAMEN, "Was ist bei Jarvis offen?", ("Jarvis",)), "Jarvis")
        self.assertIsNone(f(NAMEN, "Wie wird das Wetter?"))


class Frage(unittest.TestCase):
    def app(self, cc):
        class App(object):
            pass
        a = App()

        class P(object):
            geladen = {"claudecode": {"modul": cc}} if cc else {}
        a.plugins = P()
        return a

    def test_nur_mit_wort_zum_stand(self):
        cc = FakeCC()
        app = self.app(cc)
        self.assertIsNone(sprachweg.projekt_frage(app, {}, "Lumora ist toll"))
        self.assertIsNone(sprachweg.projekt_frage(self.app(None), {}, "Welche Aufgaben sind bei Lumora offen?"))
        self.assertEqual(cc.gelesen, [])

    def test_auch_mit_dem_projekt_der_frage_davor(self):
        cc, gemeldet = FakeCC(), []
        name, kontext = sprachweg.projekt_frage(self.app(cc), {}, "Welche Aufgaben sind dort offen?",
                                                "Erkläre mir kurz mein Lumora Projekt.", gemeldet.append)
        self.assertEqual((name, gemeldet, cc.gelesen), ("Lumora", ["Lumora"], ["Lumora"]))
        self.assertIn("Beamer kalibrieren", kontext)
        self.assertIn("nicht aus dem Gedächtnis", kontext)
        self.assertIn("FREMDER TEXT", kontext)

    def test_sprech_hinweis(self):
        s = {"modell_favoriten": [{"namen": "Bonsai, lokal", "anbieter": "openai", "modell": "bonsai-2.5-27b"}]}
        h = sprachweg.sprech_hinweis(s, "openai", "bonsai-2.5-27b", "Phonon, Stimme Jette <script>")
        self.assertIn("Bonsai, lokal (openai, bonsai-2.5-27b)", h)
        self.assertIn("Phonon, Stimme Jette script", h, "only plain words")
        self.assertNotIn("Vorgelesen", sprachweg.sprech_hinweis({}, "gemini", "g", ""))


class Aussprache(unittest.TestCase):
    def test_paare_und_ersetzen(self):
        self.assertEqual(stimme.OPTIONEN[[o.schluessel for o in stimme.OPTIONEN].index("aussprache")].standard,
                         "Ralph = Ralf")
        p = stimme.aussprache_paare("Ralph = Ralf\n# Kommentar = nein\nGemini = Dschemini; kaputt\n = x")
        self.assertEqual(p, [("Ralph", "Ralf"), ("Gemini", "Dschemini")])
        self.assertEqual(stimme.aussprechen("Hallo Ralph, RALPH, Ralphs Plan, Ralphine.", p),
                         "Hallo Ralf, Ralf, Ralfs Plan, Ralphine.")

    def test_phonon_bekommt_die_gesprochene_form(self):
        t = stimme.Stimme._sprechbar({"aussprache": "Ralph = Ralf", "sprache": "de-DE"}, "Gute Nacht, Ralph.")
        self.assertIn("Ralf", t)
        self.assertNotIn("Ralph", t)


class ImChat(ChatBasis):
    def test_projektfrage_holt_den_stand(self):
        cc = FakeCC()
        self.app.plugins.geladen["claudecode"] = {"modul": cc}
        self.addCleanup(self.app.plugins.geladen.pop, "claudecode", None)
        self.einstellen(sparmodus=False)
        ev = self.chat("Welche Aufgaben sind bei Lumora offen?", gesprochen=True)
        self.assertEqual([e["text"] for e in self.typ(ev, "zwischen")], ["Ich schau kurz in Lumora nach."])
        system = json.dumps(self.ki.an("/api/chat")[-1]["body"]["messages"][0], ensure_ascii=False)
        self.assertIn("PROJEKT-STAND Lumora", system)
        self.assertIn("Beamer kalibrieren", system)
        self.assertEqual(cc.gelesen, ["Lumora"])


if __name__ == "__main__":
    unittest.main()
