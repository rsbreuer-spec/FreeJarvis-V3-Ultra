"""Cloud models in the chat: what they may know (setting "chat_wissen_cloud"), and the local AI that takes over when
Gemini is overloaded or its limit is used up (setting "gemini_rueckfall"). Against the fake AI server."""
import json
import unittest
from unittest import mock

from test_chat import ChatBasis
from jarvis.ki import anbieter, sprachweg

GEMINI = "/gem/chat/completions"
LOKAL = "/api/chat"
LIMIT = json.dumps([{"error": {"code": 429, "message": "You exceeded your current quota.", "details": [
    {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}]).encode()


class FakeCC(object):
    def _projekte(self, s):
        return {"Lumora": "l", "Geheimprojekt": "g"}

    def _aufgaben(self, p):
        return (["Kasse bauen", "Logo"], 1, "", True) if p == "l" else ([], 0, "", False)

    def projekt_stand(self, ktx, a):
        return "Offene Aufgaben (2): Kasse bauen, Logo"


class Basis(ChatBasis):
    def setUp(self):
        super(Basis, self).setUp()
        alt = anbieter.GEMINI_BASIS
        anbieter.GEMINI_BASIS = self.ki.url + "/gem"
        self.addCleanup(setattr, anbieter, "GEMINI_BASIS", alt)
        pause = mock.patch.object(anbieter, "GEMINI_PAUSEN", (0, 0))
        pause.start()
        self.addCleanup(pause.stop)
        self.app.plugins.geladen["claudecode"] = {"modul": FakeCC()}
        self.addCleanup(self.app.plugins.geladen.pop, "claudecode", None)
        ged = self.app.dienste["gedaechtnis"]
        for it in ged.alle():
            ged.loeschen(it["id"])
        ged.merken("Ralph betreibt eine Uferbar", thema="Firma")
        ged.merken("Privat: Ralph spart auf ein Boot", thema="Ziele")
        self.einstellen(anbieter="gemini", modell="gemini-4-hydrogen", gemini_key="AIza-test", gedaechtnis_cloud=False,
                        openai_url="https://api.openai.com/v1",            # no local server there: Ollama it is
                        chat_wissen_cloud=False, gemini_rueckfall=True, privat_woerter="geheimprojekt",
                        modell_favoriten=[{"namen": "Bonsai, lokal", "anbieter": "ollama", "modell": "lokal:1b"}])

    def an_gemini(self):
        return self.gesendete_texte(GEMINI)


class Wissen(Basis):
    def test_aus_nichts_geht_raus(self):
        self.chat("Welche Aufgaben sind bei Lumora offen?")
        t = self.an_gemini()
        for nie in ("Uferbar", "Boot", "PROJEKTÜBERBLICK", "Kasse bauen"):
            self.assertNotIn(nie, t)
        self.assertIn("bleibt das Gedächtnis auf dem PC", t)

    def test_an_profil_notizen_projekte_ohne_privates(self):
        self.einstellen(chat_wissen_cloud=True)
        self.chat("Welche Aufgaben sind bei Lumora offen?")
        t = self.an_gemini()
        for da in ("Uferbar", "PROJEKTÜBERBLICK", "- Lumora: 2 offen", "PROJEKT-STAND Lumora", "Kasse bauen"):
            self.assertIn(da, t)
        for nie in ("Boot", "Geheimprojekt", "bleibt das Gedächtnis auf dem PC"):
            self.assertNotIn(nie, t)

    def test_chatgpt_zaehlt_nicht_dazu(self):
        self.einstellen(chat_wissen_cloud=True, anbieter="openai", modell="gpt-test",
                        openai_url="https://api.openai.com/v1", openai_key="sk-x")
        koerper = []
        with mock.patch.object(anbieter, "stream", lambda s, a, m, system, *x: koerper.append(str(system)) or
                               (x for x in ["ok"])):
            self.chat("Was weißt du über mich?")
        self.assertNotIn("Uferbar", koerper[0])

    def test_datenschutz_zeigt_es(self):
        self.einstellen(chat_wissen_cloud=True)
        z = {x["bereich"]: x for x in self.get("/api/datenschutz/uebersicht")[2]["zeilen"]}["Gedächtnis"]
        self.assertTrue(z["raus"])
        self.assertIn("Projektüberblick", z["text"])

    def test_ueberblick_ohne_plugin(self):
        self.app.plugins.geladen.pop("claudecode")
        self.assertEqual(sprachweg.projekt_ueberblick(self.app, self.app.einstellungen.alle()), "")


class Rueckfall(Basis):
    def test_tageslimit_lokal_mit_ansage(self):
        self.ki.ablehnen = {GEMINI: (429, LIMIT)}
        k = self.app.dienste["kosten"]
        k.tage.clear()
        ev = self.chat("Wo betreibe ich meine Bar?", gesprochen=True, mund="Phonon, Stimme Jette")
        self.assertEqual([e["text"] for e in self.typ(ev, "zwischen")],
                         ["Gemini hat das Tageslimit erreicht, ich nehme Bonsai."])
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt")
        self.assertEqual([e["cloud"] for e in self.typ(ev, "modell")], [True, False])
        self.assertEqual(self.typ(ev, "fehler"), [])
        self.assertEqual(len(self.ki.an(GEMINI)), 1, "a limit is not retried")
        lokal = self.gesendete_texte(LOKAL)
        self.assertIn("Boot", lokal, "the local AI gets the whole memory")
        self.assertIn("KI-Modell Bonsai", lokal)
        self.assertNotIn("KI-Modell gemini", lokal)
        antwort = self.app.dienste["gespraeche"].laden(self.gid(ev))["nachrichten"][-1]
        self.assertEqual((antwort["ort"], antwort["modell"]), ("lokal", "lokal:1b"))
        self.assertEqual([n for es in k.tage.values() for n in es], ["ollama|lokal:1b"], "the refused call costs nothing")

    def test_ueberlastet_nach_wiederholungen(self):
        self.ki.ablehnen = {GEMINI: (503, b"")}
        ev = self.chat("Welche Aufgaben sind bei Lumora offen?")
        self.assertEqual(len(self.ki.an(GEMINI)), 3)
        self.assertIn("Gemini ist gerade ausgelastet, ich nehme Bonsai.", [e["text"] for e in self.typ(ev, "zwischen")])
        self.assertIn("Kasse bauen", self.gesendete_texte(LOKAL), "the project state is read for the local AI")
        self.assertNotIn("Kasse bauen", self.an_gemini())

    def test_aus_oder_keine_lokale_ki(self):
        self.ki.ablehnen = {GEMINI: (429, LIMIT)}
        self.einstellen(gemini_rueckfall=False)
        ev = self.chat("Hallo du")
        self.assertEqual(self.typ(ev, "fehler")[0]["text"],
                         "Gemini hat das Tageslimit erreicht (429). Später nochmal versuchen.")
        self.assertEqual(self.ki.an(LOKAL), [])
        self.einstellen(gemini_rueckfall=True)
        with mock.patch.object(anbieter, "lokale_ki", return_value=None):
            ev = self.chat("Hallo du")
        self.assertEqual(self.typ(ev, "fehler")[0]["text"][:6], "Gemini")
        self.assertEqual(self.typ(ev, "zwischen"), [])

    def test_anderer_fehler_kein_rueckfall(self):
        self.ki.ablehnen = {GEMINI: (401, b'{"error": {"message": "bad key"}}')}
        ev = self.chat("Hallo du")
        self.assertIn("Schlüssel ungültig", self.typ(ev, "fehler")[0]["text"])
        self.assertEqual(self.ki.an(LOKAL), [])


class LokaleKi(unittest.TestCase):
    """Which local AI is asked: the llama.cpp server (Bonsai) first, else Ollama; the ChatGPT key never goes there."""

    S = {"lokalki_name": "bonsai-2.5-27b", "lokalki_port": 8080, "openai_url": "https://api.openai.com/v1",
         "openai_key": "sk-geheim", "ollama_url": "http://127.0.0.1:11434"}

    def test_bonsai(self):
        with mock.patch.object(anbieter.netz, "json_anfrage",
                               return_value={"data": [{"id": "bonsai-2.5-27b"}]}) as n:
            a, modell, s = anbieter.lokale_ki(self.S)
        self.assertEqual((a, modell, s["openai_url"], s["openai_key"]),
                         ("openai", "bonsai-2.5-27b", "http://127.0.0.1:8080/v1", ""))
        self.assertEqual(n.call_args[0][0], "http://127.0.0.1:8080/v1/models")
        self.assertNotIn("sk-geheim", str(n.call_args))

    def test_ohne_server_ollama_oder_nichts(self):
        with mock.patch.object(anbieter.netz, "json_anfrage", side_effect=OSError()):
            with mock.patch.object(anbieter, "lokales_modell", return_value="llama"):
                self.assertEqual(anbieter.lokale_ki(self.S)[:2], ("ollama", "llama"))
            with mock.patch.object(anbieter, "lokales_modell", return_value=""):
                self.assertIsNone(anbieter.lokale_ki(self.S))


if __name__ == "__main__":
    unittest.main()
