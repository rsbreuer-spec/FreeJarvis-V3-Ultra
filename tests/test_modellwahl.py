"""Model favourites: spoken names, the voice command, the tool ki_modell_wechseln, migration and the header list."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from helfer import WURZEL, ServerTest

from jarvis.agenten import schleife
from jarvis.agenten.werkzeuge import REGISTER, WerkzeugFehler
from jarvis.app import App
from jarvis.ki import anbieter
from jarvis.module.befehle import wechsel_erkennen
from jarvis.module.ki import favoriten_finden, sprechform

NODE = shutil.which("node")
BONSAI = {"namen": "Bonsai, lokal", "anbieter": "openai", "modell": "bonsai-2.5-27b"}
NEON = {"namen": "Gemini Neon", "anbieter": "gemini", "modell": "gemini-4-neon"}
HYDROGEN = {"namen": "Gemini Hydrogen", "anbieter": "gemini", "modell": "gemini-4-hydrogen"}
SONNET = {"namen": "Claude Sonnet", "anbieter": "claude", "modell": "claude-sonnet-5-5"}
HAIKU = {"namen": "Claude Haiku", "anbieter": "claude", "modell": "claude-haiku-5-5"}
FAVORITEN = [BONSAI, NEON, HYDROGEN, SONNET, HAIKU]


class Namen(unittest.TestCase):
    def finden(self, text, favoriten=FAVORITEN):
        return [f["modell"] for f in favoriten_finden(favoriten, text)]

    def test_sprechform(self):
        self.assertEqual(sprechform("Sonnet fünf Punkt fünf"), ["sonnet", "5", "5"])
        self.assertEqual(sprechform("das lokale Modell"), ["lokal"])
        self.assertEqual(sprechform("Gemini4-Neon"), ["gemini", "4", "neon"])

    def test_namen_tolerant(self):
        for text, modell in (("Gemini Neon", "gemini-4-neon"), ("GEMINI NEON", "gemini-4-neon"),
                             ("Geminineon", "gemini-4-neon"), ("Neon", "gemini-4-neon"),
                             ("Gemini vier Neon", "gemini-4-neon"), ("das Modell Hydrogen", "gemini-4-hydrogen"),
                             ("Sonnet", "claude-sonnet-5-5"), ("Sonnet 5.5", "claude-sonnet-5-5"),
                             ("Sonnet fünf Komma fünf", "claude-sonnet-5-5"), ("Sonnet 5", "claude-sonnet-5-5"),
                             ("Cloud Sonnet", "claude-sonnet-5-5"), ("Haiku von Claude", "claude-haiku-5-5"),
                             ("Bonsai", "bonsai-2.5-27b"), ("Bonsai 2.5", "bonsai-2.5-27b")):
            self.assertEqual(self.finden(text), [modell], text)

    def test_umlaute(self):
        f = [{"namen": "Großer Bär", "anbieter": "ollama", "modell": "x"}]
        self.assertEqual(self.finden("grosser baer", f), ["x"])

    def test_mehrdeutig_und_unbekannt(self):
        self.assertEqual(self.finden("Gemini"), ["gemini-4-neon", "gemini-4-hydrogen"])
        self.assertEqual(self.finden("Claude"), ["claude-sonnet-5-5", "claude-haiku-5-5"])
        for text in ("Sonnet 4", "Opus", "Englisch", "4", "", "Gemini Neon und erzähl einen Witz"):
            self.assertEqual(self.finden(text), [], text)

    def test_genauer_name_gewinnt(self):
        f = [{"namen": "Gemini", "anbieter": "gemini", "modell": "gemini-4-flash"}, NEON]
        self.assertEqual(self.finden("Gemini", f), ["gemini-4-flash"])


class Saetze(unittest.TestCase):
    def test_wechselsaetze(self):
        for satz, ziel in (("Schalte um auf Gemini Neon", "gemini neon"), ("schalt um auf sonnet.", "sonnet"),
                           ("Jarvis, schalte um auf Sonnet 5.5", "sonnet 5.5"), ("Schalte auf Haiku um", "haiku"),
                           ("Hey Jarvis nimm Hydrogen bitte", "hydrogen"), ("Wechsel auf Neon!", "neon"),
                           ("Wechsle bitte zu Bonsai", None), ("Kannst du auf Sonnet umschalten?", "sonnet"),
                           ("Kannst du bitte zu Neon wechseln?", "neon"), ("lokal", "lokal"), ("Cloud.", "cloud"),
                           ("Jarvis, Cloud", "cloud"), ("Friday, nimm Neon", "neon")):
            r = wechsel_erkennen(satz, "Friday")
            self.assertIsNotNone(r, satz)
            if ziel:
                self.assertEqual(r[0], ziel, satz)
        self.assertEqual(wechsel_erkennen("wechsle zu bonsai"), ("bonsai", True))

    def test_nimm_ist_nur_mit_modell_deutlich(self):
        self.assertFalse(wechsel_erkennen("nimm dir zeit")[1])
        self.assertTrue(wechsel_erkennen("nimm das Modell Opus")[1])

    def test_keine_wechselsaetze(self):
        for satz in ("Schalte nicht um auf Neon", "Wie schalte ich um auf Neon?", "Schalte das Licht an",
                     "Was ist die Cloud?", "Erinnere mich in 10 Minuten, dass ich auf Neon umschalte",
                     "Ich nehme Sonnet"):
            self.assertIsNone(wechsel_erkennen(satz), satz)


class Befehl(ServerTest):
    module = ("system", "ki", "befehle")

    def setUp(self):
        self.app.dienste.pop("lokalki", None)
        fehler, _ = self.app.einstellungen.aendern({
            "modell_favoriten": FAVORITEN, "anbieter": "openai", "modell": "bonsai-2.5-27b",
            "openai_url": "http://127.0.0.1:8080/v1", "gemini_key": "g-geheim", "claude_key": "", "strikt_lokal": False})
        self.assertFalse(fehler)

    def sagen(self, text):
        return self.app.dienste["befehle"].erkennen(text, self.app.einstellungen.alle())

    def stand(self):
        return self.app.einstellungen.wert("anbieter"), self.app.einstellungen.wert("modell")

    def test_umschalten_ohne_ki(self):
        e = self.sagen("Schalte um auf Gemini Neon")
        self.assertEqual(e.direkt, "Okay, jetzt Gemini Neon.")
        self.assertEqual([a["typ"] for a in e.aktionen], ["modell_gewechselt"])
        self.assertEqual(self.stand(), ("gemini", "gemini-4-neon"))
        self.assertEqual(self.sagen("nimm Hydrogen").direkt, "Okay, jetzt Gemini Hydrogen.")
        self.assertEqual(self.stand(), ("gemini", "gemini-4-hydrogen"))

    def test_unbekannt_listet_favoriten(self):
        e = self.sagen("Wechsel auf Opus")
        self.assertEqual(e.direkt, "Das Modell kenne ich nicht. Deine Favoriten: Bonsai, Gemini Neon, Gemini "
                                   "Hydrogen, Claude Sonnet, Claude Haiku.")
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))

    def test_mehrdeutig_fragt_nach(self):
        self.assertEqual(self.sagen("Schalte um auf Gemini").direkt, "Meinst du Gemini Neon oder Gemini Hydrogen?")
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))

    def test_normale_saetze_bleiben_bei_der_ki(self):
        for satz in ("Nimm dir Zeit für die Antwort", "Schalte auf stumm",
                     "Wechsel zu dem Thema, über das wir gestern lange gesprochen haben"):
            self.assertIsNone(self.sagen(satz).direkt, satz)

    def test_ohne_schluessel(self):
        e = self.sagen("Schalte um auf Sonnet")
        self.assertEqual(e.direkt, "Claude Sonnet geht gerade nicht: kein Claude-Schlüssel eingetragen.")
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))

    def test_strikt_lokal(self):
        self.app.einstellungen.aendern({"strikt_lokal": True})
        self.assertIn("Strikt lokal", self.sagen("nimm Neon").direkt)
        self.assertIn("Strikt lokal", self.sagen("Cloud").direkt)
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))

    def test_lokal_und_cloud_ohne_plugin(self):
        self.assertEqual(self.sagen("Cloud").direkt, "Okay, jetzt Gemini Neon.")
        self.assertEqual(self.sagen("Schalte um auf lokal").direkt, "Okay, jetzt Bonsai.")
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))

    def test_lokal_und_cloud_mit_ki_schalter(self):
        aufrufe = []

        def freigeben():
            aufrufe.append("frei")
            self.app.einstellungen.aendern({"anbieter": "gemini", "modell": "gemini-4-hydrogen"})
            return {"ok": True, "fehler": ""}
        self.app.dienste["lokalki"] = {"freigeben": freigeben,
                                       "laden": lambda: aufrufe.append("laden") or {"ok": True, "bereit": False}}
        self.assertEqual(self.sagen("nimm die Cloud").direkt, "Okay, jetzt Cloud: Gemini Hydrogen.")
        self.assertEqual(self.sagen("lokal").direkt, "Okay, jetzt lokal. Das Modell lädt noch.")
        self.assertEqual(aufrufe, ["frei", "laden"])

    def test_ki_schalter_fehler(self):
        self.app.dienste["lokalki"] = {"laden": lambda: (409, {"ok": False, "fehler": "llama-server nicht gefunden."})}
        self.assertEqual(self.sagen("lokal").direkt,
                         "Das Umschalten hat nicht geklappt: llama-server nicht gefunden.")

    def test_lokaler_favorit_laedt_das_modell(self):
        aufrufe = []
        self.app.dienste["lokalki"] = {"laden": lambda: aufrufe.append("laden") or {"ok": True, "bereit": True}}
        s = dict(self.app.einstellungen.alle(), lokalki_name="bonsai-2.5-27b", lokalki_programm="x", lokalki_port=8099)
        wahl = self.app.dienste["modellwahl"]
        with mock.patch.object(self.app.einstellungen, "alle", return_value=s):
            self.assertEqual(wahl.sprachbefehl("Bonsai", True), "Okay, jetzt Bonsai.")
            self.assertEqual(aufrufe, ["laden"])
            self.assertEqual(wahl.nach_name("Bonsai"), (True, "Okay, jetzt Bonsai."))    # the tool starts nothing
        self.assertEqual(aufrufe, ["laden"])
        self.assertEqual(self.app.einstellungen.wert("openai_url"), "http://127.0.0.1:8099/v1")

    def test_ohne_favoriten_bleibt_alles_bei_der_ki(self):
        self.app.einstellungen.aendern({"modell_favoriten": []})
        for satz in ("Schalte um auf Sonnet", "lokal", "Cloud"):
            self.assertIsNone(self.sagen(satz).direkt, satz)

    def test_modellliste_nennt_favoriten(self):
        leer = {k: (lambda s: {"ok": False, "modelle": [], "fehler": "aus"}) for k in anbieter.ANBIETER}
        with mock.patch.dict(anbieter.LISTEN, leer):
            s, _, j = self.get("/api/ki/modelle")
        self.assertEqual(s, 200, j)
        f = {x["name"]: x for x in j["favoriten"]}
        self.assertTrue(f["Bonsai"]["verfuegbar"])                     # local: selectable even while not loaded
        self.assertTrue(f["Gemini Neon"]["verfuegbar"])
        self.assertEqual((f["Claude Sonnet"]["verfuegbar"], f["Claude Sonnet"]["grund"]),
                         (False, "kein Claude-Schlüssel eingetragen"))
        self.assertEqual(f["Gemini Neon"]["werte"], {"anbieter": "gemini", "modell": "gemini-4-neon"})

    # ---------------------------------------------------------------- tool
    def lauf(self):
        ktx = schleife.Kontext(self.app, self.app.einstellungen.alle(), lambda o: None, True,
                               os.path.join(self.daten, "arbeit"))
        return schleife.Lauf(self.app, ktx.s, "gemini", "x", ktx.senden, ktx, {}, threading.Event(), [])

    def test_werkzeug(self):
        w = REGISTER["ki_modell_wechseln"]
        self.assertEqual(w.risiko, "arbeit")
        self.assertIn("Gemini Live", w.beschreibung)
        lauf = self.lauf()
        self.assertIn("ki_modell_wechseln", lauf.namen)
        for ziel, modell in (("Neon", "gemini-4-neon"), ("Hydrogen", "gemini-4-hydrogen"), ("Neon", "gemini-4-neon")):
            self.assertIn("ERFOLGREICH", lauf.werkzeug(1, "ki_modell_wechseln", {"name": ziel}, ""))   # back and forth
            self.assertEqual(self.stand(), ("gemini", modell))

    def test_werkzeug_nur_favoriten(self):
        w, lauf = REGISTER["ki_modell_wechseln"], self.lauf()
        for ziel, meldung in (("Opus", "kein Favorit"), ("Gemini", "Nicht eindeutig"), ("Sonnet", "Schlüssel"),
                              ("Cloud", "kein Favorit")):
            with self.assertRaises(WerkzeugFehler) as f:
                w.funktion(lauf.ktx, {"name": ziel})
            self.assertIn(meldung, str(f.exception))
        self.assertEqual(self.stand(), ("openai", "bonsai-2.5-27b"))
        self.app.einstellungen.aendern({"modell_favoriten": []})
        self.assertNotIn("ki_modell_wechseln", self.lauf().namen)


class Umzug(unittest.TestCase):
    def setUp(self):
        self.daten = tempfile.mkdtemp(prefix="jarvis-test-")
        self.addCleanup(shutil.rmtree, self.daten, True)

    def start(self):
        return App(self.daten, module=("system", "ki")).einstellungen

    def test_alte_openrouter_favoriten(self):
        with open(os.path.join(self.daten, "einstellungen.json"), "w", encoding="utf-8") as f:
            json.dump({"openrouter_favoriten": "google/gemini-2.5-flash\n\ndeepseek/deepseek-chat\n"}, f)
        e = self.start()
        self.assertEqual(e.wert("modell_favoriten"), [
            {"namen": "gemini 2.5 flash", "anbieter": "openrouter", "modell": "google/gemini-2.5-flash"},
            {"namen": "deepseek chat", "anbieter": "openrouter", "modell": "deepseek/deepseek-chat"}])
        e.aendern({"modell_favoriten": []})
        self.assertEqual(self.start().wert("modell_favoriten"), [])       # only once

    def test_neu_ohne_favoriten(self):
        self.assertEqual(self.start().wert("modell_favoriten"), [])

    def test_openrouter_waehlt_unter_favoriten(self):
        liste = {"openrouter": lambda s: {"ok": True, "modelle": ["a/flash", "b/eigen"]}}
        s = {"anbieter": "openrouter", "modell": "",
             "modell_favoriten": [{"namen": "Eigen", "anbieter": "openrouter", "modell": "b/eigen"}]}
        with mock.patch.dict(anbieter.LISTEN, liste):
            self.assertEqual(anbieter.modell_waehlen(s), ("openrouter", "b/eigen"))
            self.assertEqual(anbieter.modell_waehlen(dict(s, modell_favoriten=[])), ("openrouter", "a/flash"))


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Auswahlliste(unittest.TestCase):
    def test_liste_im_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "modellwahl.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 4, ausgabe)


if __name__ == "__main__":
    unittest.main()
