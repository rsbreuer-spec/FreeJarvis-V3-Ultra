# Tests for the thinking switch of local models and the rolling summary of long conversations.
"""Thinking switch (setting "denken") and rolling summary of the dropped history, against the fake AI server."""
import json
import unittest
from unittest import mock

from test_chat import ChatBasis
from jarvis.ki import anbieter, prompt, werkzeugruf

CHAT = "/v1/chat/completions"
MARKE_ZF = "Zusammenfassung des früheren Gesprächs"


class DenkenTest(ChatBasis):
    def setUp(self):
        super().setUp()
        self.einstellen(anbieter="openai", modell="gpt-test", denken="nur_missionen")

    def koerper(self):
        return [a["body"] for a in self.ki.an(CHAT)]

    def test_chat_ohne_denken(self):
        self.chat("Hallo")
        self.assertEqual(self.koerper()[0]["chat_template_kwargs"], {"enable_thinking": False})

    def test_immer_und_aus(self):
        self.einstellen(denken="immer")
        self.chat("Hallo")
        self.assertTrue(self.koerper()[-1]["chat_template_kwargs"]["enable_thinking"])
        self.assertGreaterEqual(self.koerper()[-1]["max_tokens"], 4000, "room for thinking")
        self.einstellen(denken="aus")
        self.chat("Mission: Zähle bis drei")
        self.assertEqual(self.koerper()[-1]["chat_template_kwargs"], {"enable_thinking": False})

    def test_mission_denkt(self):
        for modus in ("nativ", "steuerzeilen"):
            self.ki.leeren()
            self.einstellen(agent_modus=modus)
            self.chat("Mission: Zähle bis drei")
            self.assertTrue(self.koerper(), modus)
            for b in self.koerper():
                self.assertEqual(b["chat_template_kwargs"], {"enable_thinking": True}, modus)
        self.einstellen(agent_modus="auto")

    def test_nur_lokale_openai_server(self):
        s = {"openai_url": "https://api.openai.com/v1", "denken": "immer"}
        with mock.patch.object(anbieter.netz, "ist_internet", return_value=True):
            self.assertEqual(anbieter.denk_zusatz(s, "openai", s["openai_url"]), {})
        for fremd in ("gemini", "openrouter", "claude", "ollama"):
            self.assertEqual(anbieter.denk_zusatz(s, fremd, self.ki.url), {}, fremd)
        self.assertTrue(anbieter.denk_zusatz(s, "openai", "http://192.168.1.50:1234/v1"))

    def test_gemini_ohne_feld(self):
        alt = anbieter.GEMINI_BASIS
        anbieter.GEMINI_BASIS = self.ki.url + "/gem"            # local address, but still Gemini
        try:
            self.einstellen(anbieter="gemini", modell="gemini-2.5-flash", gemini_key="g-test")
            self.chat("Hallo")
            self.chat("Mission: Zähle bis drei")
        finally:
            anbieter.GEMINI_BASIS = alt
        anfragen = self.ki.an("/gem/chat/completions")
        self.assertGreaterEqual(len(anfragen), 2)
        for a in anfragen:
            self.assertNotIn("chat_template_kwargs", a["body"])

    def test_werkzeugruf_cloud_ohne_feld(self):
        antwort = {"choices": [{"message": {"content": "ok"}}]}
        s = {"openrouter_key": "k", "denken": "immer"}
        with mock.patch.object(werkzeugruf.netz, "json_anfrage", return_value=antwort) as a:
            werkzeugruf.anfrage(s, "openrouter", "m", {"msgs": []}, [])
        self.assertNotIn("chat_template_kwargs", a.call_args.kwargs["daten"])


class StrengerServer(ChatBasis):
    """A local server that answers 400 to the unknown field: Jarvis asks again without it."""

    def ablehnen(self):
        echt = anbieter.netz.oeffnen
        self.versuche = []

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            if url.endswith("/chat/completions"):
                self.versuche.append(dict(daten))
                if "chat_template_kwargs" in daten:
                    import io
                    import urllib.error
                    raise urllib.error.HTTPError(url, 400, "Bad Request", {}, io.BytesIO(
                        b'{"error": "unknown field chat_template_kwargs"}'))
            return echt(url, erlaubt, daten, *a, **kw)
        return mock.patch.object(anbieter.netz, "oeffnen", oeffnen)

    def setUp(self):
        super().setUp()
        self.einstellen(anbieter="openai", modell="gpt-test")

    def test_chat(self):
        with self.ablehnen():
            ev = self.chat("Hallo")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt")
        self.assertEqual(len(self.versuche), 2)
        self.assertNotIn("chat_template_kwargs", self.versuche[1])
        self.assertIn("max_tokens", self.versuche[1], "only the unknown field is dropped")

    def test_werkzeugruf(self):
        s = self.app.einstellungen.alle()
        with self.ablehnen():
            r = werkzeugruf.anfrage(s, "openai", "gpt-test", werkzeugruf.start("openai", "s", "a"),
                                    werkzeugruf.schema([]))
        self.assertEqual(r.text, "Hallo Welt")
        self.assertEqual(["chat_template_kwargs" in v for v in self.versuche], [True, False])


class ReasoningTest(unittest.TestCase):
    def test_reasoning_content_bleibt_unsichtbar(self):
        zeilen = [{"choices": [{"delta": {"reasoning_content": "geheime Gedanken"}}]},
                  {"choices": [{"delta": {"reasoning_content": "mehr", "content": None}}]},
                  {"choices": [{"delta": {"content": "Antwort"}}]}]

        class Strom(list):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        roh = Strom(("data: " + json.dumps(z)).encode() for z in zeilen)
        with mock.patch.object(anbieter.netz, "oeffnen", return_value=roh):
            out = "".join(anbieter.stream({"openai_url": "http://127.0.0.1:1/v1"}, "openai", "m", "s", [], {}))
        self.assertEqual(out, "Antwort")


class TeilenTest(unittest.TestCase):
    def test_stufen(self):
        alle = [{"rolle": "user" if i % 2 == 0 else "assistant", "text": "n%d" % i, "zeit": str(i)} for i in range(13)]
        weg, msgs = prompt.teilen(alle, 8)
        self.assertEqual([m["content"] for m in weg], ["n0", "n1", "n2", "n3", "n4", "n5", "n6", "n7"])
        self.assertEqual(msgs, prompt.verlauf(alle, 8))
        self.assertEqual(set(msgs[0]), {"role", "content"}, "no extra keys go to the API")
        self.assertEqual(prompt.neu_seit(weg, weg[3]["marke"]), weg[4:])
        self.assertEqual(prompt.neu_seit(weg, "unbekannt"), weg)


class ZusammenfassungTest(ChatBasis):
    def setUp(self):
        super().setUp()
        self.zf = self.app.dienste["zusammenfassung"]
        self.einstellen(verlauf_zusammenfassen=True)

    def reden(self, texte, gid=None):
        for t in texte:
            gid = self.gid(self.chat(t, gespraech=gid))
            self.zf.warten()
        return gid

    def zf_anfragen(self, pfad):
        return [a["body"] for a in self.ki.an(pfad) if "NEUE NACHRICHTEN" in json.dumps(a["body"])]

    def fragen(self, pfad):
        return [json.dumps(a["body"], ensure_ascii=False) for a in self.ki.an(pfad)
                if "NEUE NACHRICHTEN" not in json.dumps(a["body"])]

    def laden(self, gid):
        return self.app.dienste["gespraeche"].laden(gid)

    def test_erzeugt_gespeichert_und_benutzt(self):
        self.einstellen(anbieter="openai", modell="gpt-test")
        self.ki.antwort = "<think>x</think>Notiz. [merken: Unfug]"
        gid = self.reden(["Frage eins", "Frage zwei", "Frage drei"])
        self.assertEqual(self.zf_anfragen(CHAT), [], "nothing dropped yet")
        self.reden(["Frage vier"], gid)          # the next question will drop the first stage
        self.assertEqual(len(self.zf_anfragen(CHAT)), 1)
        zf_body = self.zf_anfragen(CHAT)[0]
        self.assertIn("Frage eins", json.dumps(zf_body))
        self.assertEqual(zf_body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(self.laden(gid)["zusammenfassung"]["lokal"]["text"], "Notiz.")
        self.reden(["Frage fünf"], gid)
        letzte = json.loads(self.fragen(CHAT)[-1])["messages"]
        self.assertIn(MARKE_ZF, letzte[1]["content"])
        self.assertIn("Notiz.", letzte[1]["content"])
        self.assertNotIn("Frage eins", json.dumps(letzte, ensure_ascii=False))
        self.assertIn("zusammenfassung", self.laden(gid), "survives saving the conversation")

    def test_nur_je_stufe(self):
        gid = self.reden(["F%d" % i for i in range(8)])
        # sparmodus: 8 messages kept, stages of 4 -> after question 4, 6 and 8
        self.assertEqual(len(self.zf_anfragen("/api/chat")), 3)
        zweite = json.dumps(self.zf_anfragen("/api/chat")[1], ensure_ascii=False)
        self.assertIn("BISHERIGE ZUSAMMENFASSUNG", zweite)
        self.assertIn("F2", zweite)
        self.assertNotIn("Nutzer: F0", zweite, "only the newly dropped part is sent again")
        self.assertTrue(self.laden(gid)["zusammenfassung"]["lokal"]["bis"])

    def test_aus(self):
        self.einstellen(verlauf_zusammenfassen=False)
        gid = self.reden(["F%d" % i for i in range(7)])
        self.assertEqual(self.zf_anfragen("/api/chat"), [])
        self.assertNotIn("zusammenfassung", self.laden(gid))

    def test_lokale_zusammenfassung_nie_in_die_cloud(self):
        self.ki.antwort = "Spinat-Geheimrezept"
        gid = self.reden(["Spinat-Frage %d" % i for i in range(5)])
        self.assertIn("lokal", self.laden(gid)["zusammenfassung"])
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.ki.antwort = "Wolkig"
        self.reden(["Cloud-Frage %d" % i for i in range(7)], gid)
        gesendet = self.gesendete_texte("/v1/messages")
        self.assertNotIn("Spinat", gesendet)
        self.assertTrue(self.zf_anfragen("/v1/messages"), "the cloud history gets its own summary")
        self.assertIn(MARKE_ZF, self.fragen("/v1/messages")[-1])
        zf = self.laden(gid)["zusammenfassung"]
        self.assertEqual(set(zf), {"lokal", "cloud"})

    def test_cloud_ohne_cloud_verlauf_bekommt_keine_zusammenfassung(self):
        self.ki.antwort = "Spinat-Geheimrezept"
        gid = self.reden(["Spinat-Frage %d" % i for i in range(6)])
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.chat("Und jetzt?", gespraech=gid)
        gesendet = self.gesendete_texte("/v1/messages")
        self.assertNotIn("Spinat", gesendet)
        self.assertNotIn(MARKE_ZF, gesendet)

    def test_lokale_zusammenfassung_darf_nicht_ins_internet(self):
        s = dict(self.app.einstellungen.alle(), anbieter="claude")
        g = {"id": "a" * 32, "nachrichten": [{"rolle": "user" if i % 2 == 0 else "assistant", "text": "geheim %d" % i,
                                              "zeit": str(i), "ort": "lokal"} for i in range(12)]}
        self.zf.anstossen(s, "claude", "claude-sonnet-5-5", False, g, 8)      # wrong target on purpose
        self.zf.warten()
        self.assertEqual(self.ki.an("/v1/messages"), [])

    def test_geloeschtes_gespraech_kommt_nicht_zurueck(self):
        gs = self.app.dienste["gespraeche"]
        gid = self.reden(["F0"])
        gs.loeschen(gid)
        gs.zusammenfassung_setzen(gid, "lokal", {"text": "x", "bis": "y"})
        self.assertIsNone(gs.laden(gid))

    def test_laufende_anfrage_ueberschreibt_nicht(self):
        gs = self.app.dienste["gespraeche"]
        gid = self.reden(["F0"])
        alt = gs.laden(gid)                      # loaded before the summary existed
        gs.zusammenfassung_setzen(gid, "lokal", {"text": "neu", "bis": "y"})
        gs.speichern(alt)
        self.assertEqual(gs.laden(gid)["zusammenfassung"]["lokal"]["text"], "neu")

    def test_ki_fehler_stoert_chat_nicht(self):
        echt = anbieter.stream

        def stream(s, a, modell, system, *args, **kw):
            if system == prompt.ZUSAMMENFASSEN:
                raise anbieter.KIFehler("kaputt")
            return echt(s, a, modell, system, *args, **kw)
        with mock.patch.object(anbieter, "stream", stream):
            gid = self.reden(["F%d" % i for i in range(6)])
        self.assertNotIn("zusammenfassung", self.laden(gid))
        self.assertEqual(self.zf.laufend, {})


if __name__ == "__main__":
    unittest.main()
