# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""What every AI knows about the user: name, short profile and the notes that fit the question – local AI, cloud AI,
bots, missions and the tool gedaechtnis_lesen. Cloud AI only with "Gedächtnis auch an Cloud-KI" and never private notes."""
import json
import unittest

from test_chat import ChatBasis
from jarvis.agenten.werkzeuge import REGISTER
from jarvis.kern import dateien
from jarvis.module.gedaechtnis import LOKAL_MAX, passend, profil_notizen

OPENAI, CLAUDE, OLLAMA = "/v1/chat/completions", "/v1/messages", "/api/chat"


def notiz(nr, text, thema="Projekte"):
    return {"id": "%08x" % nr, "text": text, "datum": "2026-11-01", "quelle": "nutzer", "thema": thema}


# The oldest notes come first: "only the newest" would miss all of them
WICHTIG = [notiz(1, "Der Nutzer ist Alex Beispiel, selbstständig", "Person"),
           notiz(2, "Alex wohnt in Musterstadt", "Person"),
           notiz(3, "Kurze Antworten ohne Umschweife", "Vorlieben"),
           notiz(4, "Das Tool Zebrafink verwaltet Songwünsche für DJs")]


def fuellung(n):
    return [notiz(100 + i, "Eintrag Nummer %03d über irgendein Vorhaben ohne Belang für diese Frage" % i, "Technik")
            for i in range(n)]


class Suche(unittest.TestCase):
    def test_passende_zuerst(self):
        items = WICHTIG + fuellung(20)
        self.assertEqual(passend(items, "Was kann Zebrafink?")[0]["id"], "00000004")
        self.assertEqual(passend(items, "Wie war das mit den Songwunsch-Sachen für meinen DJ-Job?")[0]["id"], "00000004")
        self.assertEqual(passend(items, "Wo wohne ich?")[0]["id"], "00000002")
        self.assertEqual(passend(items, "Wer bin ich?"), [])
        self.assertEqual(passend(items, "Was macht Alex?", ohne="Alex"), [], "the user's name says nothing")

    def test_profil(self):
        p = [i["id"] for i in profil_notizen(WICHTIG + fuellung(20))]
        self.assertEqual(p[0], "00000002", "where the user lives comes first")
        for nr in ("00000001", "00000003", "00000004"):
            self.assertIn(nr, p)
        self.assertNotIn("00000064", p, "other themes are not part of the profile")
        self.assertLessEqual(len(profil_notizen([notiz(i, "x" * 250, "Person") for i in range(20)], 600)), 2)


class Wissen(ChatBasis):
    def setUp(self):
        ChatBasis.setUp(self)
        self.ged = self.app.dienste["gedaechtnis"]
        self.setzen(WICHTIG + fuellung(80))
        self.einstellen(nutzer="Alex", ort="Musterstadt", websuche=False, pc_an=False, agent_modus="steuerzeilen")

    def setzen(self, notizen):
        dateien.json_schreiben(self.ged.pfad, notizen)

    def lokal_bonsai(self):
        self.einstellen(anbieter="openai", modell="bonsai")

    def cloud(self, **w):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5", **w)

    def letzte(self, pfad):
        return json.dumps(self.ki.an(pfad)[-1]["body"], ensure_ascii=False)

    # ------------------------------------------------------------------ chat
    def test_lokaler_server_bekommt_alles(self):
        self.lokal_bonsai()
        self.chat("Wer bin ich?")
        g = self.letzte(OPENAI)
        for teil in ("Dein Nutzer heißt Alex", "Kurzprofil", "- Name: Alex", "Ort laut Einstellungen: Musterstadt",
                     "Alex wohnt in Musterstadt", "Zebrafink", "Eintrag Nummer 000", "Eintrag Nummer 079"):
            self.assertIn(teil, g)

    def test_kleines_fenster_profil_und_passende(self):
        self.setzen(WICHTIG[:3] + [notiz(5, "Das Tool Zebrafink verwaltet Songwünsche", "Technik")] + fuellung(80))
        self.chat("Wer bin ich?")                              # Ollama, Sparmodus
        g = self.letzte(OLLAMA)
        for teil in ("Kurzprofil", "Der Nutzer ist Alex Beispiel", "Alex wohnt in Musterstadt", "Eintrag Nummer 079"):
            self.assertIn(teil, g)
        self.assertNotIn("Zebrafink", g, "old, no theme of the profile, not asked for")
        self.assertNotIn("Eintrag Nummer 000", g)
        self.chat("Was macht Zebrafink?")
        self.assertIn("Zebrafink verwaltet", self.letzte(OLLAMA))
        self.assertLess(len(self.letzte(OLLAMA)), 8000)

    def test_nachfrage_sucht_mit_der_frage_davor(self):
        self.setzen(WICHTIG[:3] + [notiz(5, "Das Tool Zebrafink verwaltet Songwünsche", "Technik")] + fuellung(80))
        gid = self.gid(self.chat("Was weißt du über Zebrafink?"))
        self.chat("Und weiter?", gespraech=gid)
        self.assertIn("Zebrafink verwaltet", self.letzte(OLLAMA))

    def test_grosses_gedaechtnis_bleibt_begrenzt(self):
        self.setzen(WICHTIG + fuellung(290))
        self.lokal_bonsai()
        self.chat("Was macht Zebrafink?")
        g = self.letzte(OPENAI)
        self.assertIn("Zebrafink", g)
        self.assertLess(len(g), LOKAL_MAX + 8000)

    def test_cloud_ohne_freigabe_nur_der_name(self):
        self.cloud()
        self.chat("Wer bin ich und was macht Zebrafink?")
        g = self.letzte(CLAUDE)
        self.assertIn("Dein Nutzer heißt Alex", g)
        for geheim in ("Alex Beispiel", "wohnt in", "verwaltet Songwünsche", "Musterstadt", "Kurzprofil", "Eintrag Nummer"):
            self.assertNotIn(geheim, g)

    def test_cloud_mit_freigabe_ohne_privates(self):
        self.setzen(WICHTIG + [notiz(6, "Privat: der geheime Plan", "Person"),
                               notiz(7, "Das WLAN-Passwort ist Hallo123", "Person"),
                               notiz(8, "Postanschrift: 12345 Beispielhausen", "Firma")])
        self.cloud(gedaechtnis_cloud=True)
        self.chat("Wer bin ich?")
        g = self.letzte(CLAUDE)
        for teil in ("Kurzprofil", "Alex wohnt in Musterstadt", "Zebrafink"):
            self.assertIn(teil, g)
        for geheim in ("geheime Plan", "Hallo123", "Beispielhausen"):
            self.assertNotIn(geheim, g)
        self.einstellen(privat_weiche=False)
        self.chat("Wer bin ich?")
        g = self.letzte(CLAUDE)
        self.assertIn("Beispielhausen", g)
        for geheim in ("geheime Plan", "Hallo123"):
            self.assertNotIn(geheim, g)

    def test_vorwaermen_baut_denselben_anfang(self):
        self.chat("Hallo")
        gesendet = self.ki.an(OLLAMA)[-1]["body"]["messages"][0]["content"]
        fest = self.app.dienste["vorwaerm_prompt"](self.app.einstellungen.alle()).stabil
        self.assertTrue(gesendet.startswith(fest))

    # ------------------------------------------------------------------ bots
    def test_lokaler_bot_kennt_den_nutzer(self):
        self.app.dienste["bots"].speichern([{"name": "Helfer"}])
        self.lokal_bonsai()
        self.chat("@Helfer Wer bin ich?")
        g = self.letzte(OPENAI)
        for teil in ("Der Nutzer heißt Alex", "Alex wohnt in Musterstadt"):
            self.assertIn(teil, g)

    def test_cloud_bot_nur_mit_freigabe(self):
        self.app.dienste["bots"].speichern([{"name": "Coder", "anbieter": "claude", "modell": "claude-sonnet-5-5"}])
        self.chat("@Coder Wer bin ich?")
        self.assertIn("Der Nutzer heißt Alex", self.letzte(CLAUDE))
        self.assertNotIn("Musterstadt", self.letzte(CLAUDE))
        self.einstellen(gedaechtnis_cloud=True)
        self.chat("@Coder Wer bin ich?")
        self.assertIn("Alex wohnt in Musterstadt", self.letzte(CLAUDE))

    def test_lokaler_bot_fuer_die_cloud_bekommt_nichts(self):
        """A cloud AI delegates to a local bot and gets its answer: the memory must not travel that way."""
        self.app.dienste["bots"].speichern([{"name": "Helfer", "anbieter": "ollama", "modell": "lokal:1b"}])
        self.cloud(sparmodus=False)
        self.ki.folge = {CLAUDE: ["[bot: Helfer | Wer ist der Nutzer?]", "Fertig."]}
        self.chat("Frag jemanden")
        self.assertEqual(len(self.ki.an(OLLAMA)), 1)
        self.assertNotIn("Musterstadt", self.letzte(OLLAMA))
        for a in self.ki.an(CLAUDE):
            self.assertNotIn("Musterstadt", json.dumps(a["body"], ensure_ascii=False))

    # ------------------------------------------------------------------ missions and tool
    def test_lokale_mission_kennt_den_nutzer(self):
        self.ki.folge = {OLLAMA: ["[fertig: x]"]}
        self.chat("Mission: Wer bin ich?")
        g = self.letzte(OLLAMA)
        for teil in ("Dein Nutzer heißt Alex", "Alex wohnt in Musterstadt"):
            self.assertIn(teil, g)

    def test_cloud_mission_ohne_freigabe(self):
        self.cloud()
        self.ki.folge = {CLAUDE: ["[fertig: x]"]}
        self.chat("Mission: Wer bin ich?")
        self.assertIn("Dein Nutzer heißt Alex", self.letzte(CLAUDE))
        self.assertNotIn("Musterstadt", self.letzte(CLAUDE))

    def test_werkzeug_sucht(self):
        self.setzen(WICHTIG + [notiz(5, "Privat: Zebrafink Geheimsache", "Technik")] + fuellung(80))
        werkzeug = REGISTER["gedaechtnis_lesen"]

        class Ktx(object):
            app, s, cloud = self.app, self.app.einstellungen.alle(), False
        text = werkzeug.funktion(Ktx, werkzeug.argumente({"suche": "Zebrafink"}))
        self.assertIn("Songwünsche", text)
        self.assertIn("Geheimsache", text)
        self.assertLess(len(text), 3200)
        Ktx.cloud = True
        self.assertNotIn("Geheimsache", werkzeug.funktion(Ktx, werkzeug.argumente({"suche": "Zebrafink"})))
        self.assertIn("Eintrag Nummer 079", werkzeug.funktion(Ktx, werkzeug.argumente({})), "without words: the newest")


if __name__ == "__main__":
    unittest.main()
