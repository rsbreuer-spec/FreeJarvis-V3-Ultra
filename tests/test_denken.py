# Tests for "think only when it matters": heuristic, thinking budget with fallback, optional cloud routing.
"""Setting "denken" = auto: which messages get thinking, the budget and never an empty answer, and the optional cloud
route (setting "denken_cloud") with its privacy rules. Against the fake AI server."""
import io
import json
import unittest
import urllib.error
from unittest import mock

from test_chat import ChatBasis
from jarvis.ki import anbieter, denken

CHAT = "/v1/chat/completions"
CLOUD = "/or/chat/completions"


class AnlassTest(unittest.TestCase):
    def pruefen(self, grund, saetze):
        for satz in saetze:
            self.assertEqual(bool(denken.anlass(satz)), bool(grund), "%r -> %r" % (satz, denken.anlass(satz)))

    def test_rechnen(self):
        self.pruefen(True, ["Was ist 12 mal 7?", "Rechne mir das aus", "Wie viel sind drei Fässer?",
                            "Zwölf mal vierzehn, bitte", "Die Hälfte davon geht an Tom", "19 Prozent davon",
                            "Wieviele Gläser passen da raus?"])

    def test_geld(self):
        self.pruefen(True, ["Was kostet uns das Bier?", "Ist der Verkaufspreis okay?", "Mach mir eine Kalkulation",
                            "Ist das netto oder brutto?", "Die Pacht steigt", "Unsere Personalkosten sind hoch",
                            "Gib mir zehn Euro Rabatt", "Wie rechne ich die MwSt raus?", "Das sind 4 €"])

    def test_code(self):
        self.pruefen(True, ["Warum wirft mein Python-Skript einen Fehler?", "```\nx = y\n```",
                            "def hallo(name): return name", "Schau dir die Schleife an",
                            "const a = () => 1", "Ich will das heute deployen", "user.save() geht nicht"])

    def test_entscheidung(self):
        self.pruefen(True, ["Soll ich das Angebot annehmen?", "Lohnt sich ein zweiter Zapfhahn?",
                            "Wir planen ein Sommerfest", "Ich will in eine Kühlzelle investieren",
                            "Nehmen wir einen Kredit auf?", "Was hältst du davon?", "Ich mach das trotzdem",
                            "Den Dienstplan bitte prüfen", "Kündigen wir den Vertrag?"])

    def test_smalltalk_und_fakten(self):
        self.pruefen(False, ["Hallo Jarvis", "Wie geht es dir?", "Erzähl mir einen Witz", "Sag mal, bist du wach?",
                             "Wie wird das Wetter morgen?", "Wer hat Faust geschrieben?", "Mach das Licht an",
                             "Danke, das war's", "Europa ist schön", "Wie heißt der Planet mit den Ringen?",
                             "Die Gestensteuerung spinnt", "Meine Kreditkarte liegt zu Hause"])

    def test_uhrzeit_datum_und_namen_sind_keine_rechnung(self):
        self.pruefen(False, ["Wir treffen uns um 15 Uhr", "Bis 18:30 dann", "Am 3. Mai habe ich frei",
                             "Der 29.11. wird stressig", "Wie viel Uhr ist es?", "Das Papier ist A4", "Mein S21 lädt"])
        self.assertTrue(denken.anlass("Um 15 Uhr kommen 40 Gäste"))

    def test_leer(self):
        self.assertEqual(denken.anlass(""), "")
        self.assertEqual(denken.anlass(None), "")


class ZusatzTest(unittest.TestCase):
    URL = "http://127.0.0.1:1/v1"

    def zusatz(self, auftrag=False, **s):
        return anbieter.denk_zusatz(s, "openai", self.URL, auftrag=auftrag)

    def test_auto_ist_standard(self):
        self.assertEqual(self.zusatz(), {"chat_template_kwargs": {"enable_thinking": False}})
        self.assertTrue(self.zusatz(_anlass="Geld")["chat_template_kwargs"]["enable_thinking"])
        from jarvis.module import ki
        standard = {o.schluessel: o.standard for o in ki.OPTIONEN}
        self.assertEqual(standard["denken"], "auto")
        self.assertEqual(standard["denken_budget"], anbieter.DENK_BUDGET)
        self.assertIs(standard["denken_cloud"], False)

    def test_chat_bekommt_budget(self):
        z = self.zusatz(denken="auto", _anlass="Rechnen")
        self.assertEqual(z["thinking_budget_tokens"], 1500)
        self.assertIn("reasoning_budget_message", z)
        self.assertEqual(z["chat_template_kwargs"], {"enable_thinking": True, "reasoning_effort": "medium"})
        self.assertEqual(self.zusatz(denken="immer", denken_budget=300)["thinking_budget_tokens"], 300)
        self.assertNotIn("thinking_budget_tokens", self.zusatz(denken="immer", denken_budget=0))

    def test_missionen_wie_bisher(self):
        for modus in ("auto", "nur_missionen", "immer"):
            self.assertEqual(self.zusatz(auftrag=True, denken=modus),
                             {"chat_template_kwargs": {"enable_thinking": True}}, modus)
            self.assertEqual(self.zusatz(denken=modus, _auftrag=True),
                             {"chat_template_kwargs": {"enable_thinking": True}}, modus)
        self.assertEqual(self.zusatz(auftrag=True, denken="aus"),
                         {"chat_template_kwargs": {"enable_thinking": False}})

    def test_andere_modi_ignorieren_den_anlass(self):
        for modus in ("aus", "nur_missionen"):
            self.assertFalse(self.zusatz(denken=modus, _anlass="Geld")["chat_template_kwargs"]["enable_thinking"])


class Strom(list):
    gelesen = 0
    zu = False

    def __iter__(self):
        for z in list.__iter__(self):
            self.gelesen += 1
            yield z

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.zu = True
        return False


def strom(*deltas):
    return Strom([("data: " + json.dumps({"choices": [{"delta": d}]})).encode() for d in deltas] + [b"data: [DONE]"])


class BudgetTest(unittest.TestCase):
    """Never an empty answer, never endless thinking."""

    def fragen(self, antworten, **s):
        self.koerper = []

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            self.koerper.append(json.loads(json.dumps(daten)))
            return antworten.pop(0)
        s = dict({"openai_url": "http://127.0.0.1:1/v1", "denken": "auto", "_anlass": "Rechnen", "_maxtok": 600}, **s)
        self.z = {}
        with mock.patch.object(anbieter.netz, "oeffnen", oeffnen):
            return "".join(anbieter.stream(s, "openai", "m", "s", [{"role": "user", "content": "?"}], self.z))

    def test_antwort_kommt_im_budget(self):
        self.assertEqual(self.fragen([strom({"reasoning_content": "x"}, {"content": "408"})]), "408")
        self.assertEqual(len(self.koerper), 1)
        self.assertEqual(self.koerper[0]["max_tokens"], 4000)
        self.assertNotIn("ohne_denken_wiederholt", self.z)

    def test_grosses_budget_laesst_platz_fuer_die_antwort(self):
        self.fragen([strom({"content": "ok"})], denken_budget=8000)
        self.assertEqual(self.koerper[0]["max_tokens"], 10500)

    def test_nur_gedanken_dann_ohne_denken(self):
        for leer in ([{"reasoning_content": "x"}], [{"reasoning_content": "x"}, {"content": "\n\n"}], [{}]):
            out = self.fragen([strom(*leer), strom({"content": "408"})])
            self.assertEqual(out.strip(), "408")
            zweite = self.koerper[1]
            self.assertEqual(zweite["chat_template_kwargs"], {"enable_thinking": False})
            self.assertNotIn("thinking_budget_tokens", zweite)
            self.assertNotIn("reasoning_budget_message", zweite)
            self.assertEqual(zweite["max_tokens"], 600)
            self.assertEqual(zweite["messages"], self.koerper[0]["messages"], "the same question")
            self.assertTrue(self.z["ohne_denken_wiederholt"])

    def test_server_ignoriert_das_budget(self):
        for feld in ("reasoning_content", "reasoning"):
            endlos = strom(*([{feld: "x"}] * 2000))
            self.assertEqual(self.fragen([endlos, strom({"content": "408"})], denken_budget=100), "408")
            self.assertEqual(endlos.gelesen, 351, "stops 250 tokens after the budget")
            self.assertTrue(endlos.zu, "the connection is closed, so the server stops generating")

    def test_ohne_grenze_wird_nicht_abgebrochen(self):
        lang = strom(*([{"reasoning_content": "x"}] * 2000 + [{"content": "408"}]))
        self.assertEqual(self.fragen([lang], denken_budget=0), "408")
        self.assertEqual(len(self.koerper), 1)

    def test_auch_zweimal_leer_ist_ein_fehler_und_keine_leere_antwort(self):
        with self.assertRaisesRegex(anbieter.KIFehler, "keine Antwort"):
            self.fragen([strom({"reasoning_content": "x"}), strom()])
        self.assertEqual(len(self.koerper), 2)

    def test_ohne_denken_keine_zweite_anfrage(self):
        self.assertEqual(self.fragen([strom()], _anlass=""), "")
        self.assertEqual(len(self.koerper), 1)

    def test_server_kennt_das_budget_nicht(self):
        import io
        import urllib.error
        versuche = []

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            versuche.append(dict(daten))
            if "thinking_budget_tokens" in daten or "reasoning_budget_message" in daten:
                raise urllib.error.HTTPError(url, 400, "Bad Request", {}, io.BytesIO(b'{"error": "unknown field"}'))
            return strom({"content": "ok"})
        s = {"openai_url": "http://127.0.0.1:1/v1", "_anlass": "Geld"}
        with mock.patch.object(anbieter.netz, "oeffnen", oeffnen):
            self.assertEqual("".join(anbieter.stream(s, "openai", "m", "s", [], {})), "ok")
        self.assertEqual(len(versuche), 3)
        self.assertTrue(versuche[-1]["chat_template_kwargs"]["enable_thinking"], "thinking itself stays on")


def gemini_strom(*chunks, usage=None):
    """Chunks as in Google's OpenAI-compatible stream: choices[0].delta and finish_reason, usage in the last one."""
    zeilen = [{"choices": [{"index": 0, "delta": d, "finish_reason": ende}], "object": "chat.completion.chunk"}
              for d, ende in chunks]
    if usage:
        zeilen[-1]["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": sum(usage)}
    return Strom([("data: " + json.dumps(c)).encode() for c in zeilen] + [b"data: [DONE]"])


class GeminiTest(unittest.TestCase):
    """Gemini as the brain of the chat: thinking that cannot be switched off, empty answers, overload. All mocked."""

    def fragen(self, antworten, modell="gemini-4-hydrogen", **s):
        self.koerper, self.z = [], {}

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            self.url = url
            self.koerper.append(json.loads(json.dumps(daten)))
            antwort = antworten.pop(0)
            if isinstance(antwort, Exception):
                raise antwort
            return antwort
        s = dict({"gemini_key": "AIza-test", "_maxtok": 600}, **s)
        with mock.patch.object(anbieter.netz, "oeffnen", oeffnen), mock.patch.object(anbieter.time, "sleep") as pause:
            try:
                return "".join(anbieter.stream(s, "gemini", modell, "s", [{"role": "user", "content": "?"}], self.z))
            finally:
                self.pausen = [a[0][0] for a in pause.call_args_list]

    @staticmethod
    def http(code, koerper=b""):
        return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(koerper))

    def test_platz_zum_denken_und_wenig_denken(self):
        ok = gemini_strom(({"role": "assistant", "content": "391"}, "stop"), usage=(900, 4))
        self.assertEqual(self.fragen([ok]), "391")
        self.assertTrue(self.url.endswith("/chat/completions"))
        k = self.koerper[0]
        self.assertEqual((k["max_tokens"], k["reasoning_effort"]), (anbieter.GEMINI_PLATZ, "low"))
        self.assertNotIn("temperature", k)
        self.assertEqual((self.z["ein"], self.z["aus"]), (900, 4))

    def test_wie_viel_gedacht_wird(self):
        for modell, s, erwartet in (("gemini-4-neon", {"_anlass": "Rechnen"}, "medium"),
                                    ("gemini-4-neon", {"_anlass": "Rechnen", "denken": "aus"}, "low"),
                                    ("gemini-3.8-flash", {}, "low"), ("gemini-4-hydrogen", {"_auftrag": True}, None),
                                    ("gemini-3.5-flash-lite", {}, None), ("gemini-2.5-flash", {}, None)):
            self.fragen([gemini_strom(({"content": "ok"}, "stop"))], modell, **s)
            self.assertEqual(self.koerper[0].get("reasoning_effort"), erwartet, (modell, s))

    def test_limit_beim_denken_aufgebraucht(self):
        leer = gemini_strom(({"role": "assistant"}, None), ({}, "length"), usage=(900, 0))
        voll = gemini_strom(({"content": "391"}, "stop"), usage=(900, 4))
        self.assertEqual(self.fragen([leer, voll]), "391")
        self.assertEqual(self.koerper[1]["max_tokens"], 2 * anbieter.GEMINI_PLATZ)
        self.assertEqual((self.z["ein"], self.z["aus"], self.z["leer_wiederholt"]), (1800, 4, True))

    def test_denken_zaehlt_als_ausgabe(self):
        self.assertEqual(anbieter.verbrauch_openai({"prompt_tokens": 900, "completion_tokens": 4,
                                                    "total_tokens": 1300}, "gemini"), (900, 400))
        self.assertEqual(anbieter.verbrauch_openai({"prompt_tokens": 900, "completion_tokens": 4}, "gemini"), (900, 4))
        self.assertEqual(anbieter.verbrauch_openai({"prompt_tokens": 9, "completion_tokens": 4,
                                                    "total_tokens": 99}, "openrouter"), (9, 4))

    def test_zweimal_leer_ist_ein_fehler(self):
        for ende, text in (("length", "Antwortlimit"), ("stop", "auch beim zweiten Versuch keine Antwort")):
            leer = [gemini_strom(({"role": "assistant", "content": ""}, ende)) for _ in range(2)]
            with self.assertRaisesRegex(anbieter.KIFehler, "^Gemini: .*" + text):
                self.fragen(leer)
            self.assertEqual(len(self.koerper), 2)

    def test_inhaltsfilter_ohne_zweiten_versuch(self):
        with self.assertRaisesRegex(anbieter.KIFehler, "Inhaltsfilter.*content_filter"):
            self.fragen([gemini_strom(({"role": "assistant"}, "content_filter"))])
        self.assertEqual(len(self.koerper), 1)

    def test_ueberlastet_wird_wiederholt(self):
        ok = gemini_strom(({"content": "ok"}, "stop"))
        self.assertEqual(self.fragen([self.http(503), self.http(500), ok]), "ok")
        self.assertEqual(self.pausen, list(anbieter.GEMINI_PAUSEN))
        self.assertEqual(self.koerper[2], self.koerper[0], "the same request, nothing dropped")
        with self.assertRaisesRegex(anbieter.Ausgelastet, r"^Gemini ist gerade ausgelastet \(503\)"):
            self.fragen([self.http(503) for _ in range(3)])
        self.assertEqual(len(self.koerper), 3)

    def test_welches_limit(self):
        for quota, lage in (("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "das Tageslimit"),
                            ("GenerateRequestsPerMinutePerProjectPerModel", "das Minutenlimit"),
                            ("etwas", "das Anfragelimit")):
            koerper = json.dumps([{"error": {"code": 429, "details": [{"quotaId": quota}]}}]).encode()
            with self.assertRaisesRegex(anbieter.Ausgelastet, "^Gemini hat %s erreicht \\(429\\)" % lage) as c:
                self.fragen([self.http(429, koerper)])
            self.assertEqual(c.exception.lage, "Gemini hat %s erreicht" % lage)
            self.assertEqual((len(self.koerper), self.pausen), (1, []), "a limit is not retried")

    def test_feld_unbekannt(self):
        ok = gemini_strom(({"content": "ok"}, "stop"))
        self.assertEqual(self.fragen([self.http(400, b'[{"error": {"message": "unknown"}}]'), ok]), "ok")
        self.assertNotIn("reasoning_effort", self.koerper[1])
        self.assertEqual(self.koerper[1]["max_tokens"], anbieter.GEMINI_PLATZ)

    def test_andere_anbieter_unveraendert(self):
        koerper = []

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            koerper.append(daten)
            raise self.http(503)
        with mock.patch.object(anbieter.netz, "oeffnen", oeffnen):
            with self.assertRaises(anbieter.KIFehler):
                "".join(anbieter.stream({"_maxtok": 600}, "openrouter", "google/gemini-4-hydrogen", "s", [], {}))
        self.assertEqual((len(koerper), koerper[0]["max_tokens"]), (1, 600))
        self.assertNotIn("reasoning_effort", koerper[0])


class ChatDenkenTest(ChatBasis):
    def setUp(self):
        super().setUp()
        self.einstellen(anbieter="openai", modell="gpt-test", denken="auto", denken_budget=1500, denken_cloud=False)

    def test_nur_bei_anlass(self):
        self.chat("Hallo Jarvis")
        self.chat("Was ist 17 mal 24?")
        ohne, mit = [a["body"] for a in self.ki.an(CHAT)]
        self.assertEqual(ohne["chat_template_kwargs"], {"enable_thinking": False})
        self.assertNotIn("thinking_budget_tokens", ohne)
        self.assertTrue(mit["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(mit["thinking_budget_tokens"], 1500)

    def test_anlass_gilt_je_nachricht(self):
        gid = self.gid(self.chat("Was kostet das Fass?"))
        self.chat("Danke dir", gespraech=gid)
        self.assertFalse(self.ki.an(CHAT)[-1]["body"]["chat_template_kwargs"]["enable_thinking"])

    def test_mission_denkt_ohne_budget(self):
        self.chat("Mission: Sag hallo")
        self.assertTrue(self.ki.an(CHAT))
        for a in self.ki.an(CHAT):
            self.assertEqual(a["body"]["chat_template_kwargs"], {"enable_thinking": True})
            self.assertNotIn("thinking_budget_tokens", a["body"])


class CloudBasis(ChatBasis):
    def setUp(self):
        super().setUp()
        alt = anbieter.OPENROUTER_BASIS
        anbieter.OPENROUTER_BASIS = self.ki.url + "/or"     # local address, but OpenRouter always counts as cloud
        self.addCleanup(setattr, anbieter, "OPENROUTER_BASIS", alt)
        self.ki.antworten[CLOUD] = "Cloud-Antwort"
        # the fake server only streams on its known paths
        echt = anbieter.netz.oeffnen
        ki = self.ki

        def oeffnen(url, erlaubt, daten=None, *a, **kw):
            if url == ki.url + "/or/chat/completions":
                with ki.sperre:
                    ki.anfragen.append({"pfad": CLOUD, "kopf": {}, "body": json.loads(json.dumps(daten))})
                return strom({"content": "Cloud-Antwort"})
            return echt(url, erlaubt, daten, *a, **kw)
        p = mock.patch.object(anbieter.netz, "oeffnen", oeffnen)
        p.start()
        self.addCleanup(p.stop)
        self.einstellen(anbieter="openai", modell="gpt-test", denken="auto", denken_cloud=True,
                        denken_cloud_anbieter="openrouter", denken_cloud_modell="guenstig/modell",
                        openrouter_key="sk-or-test", pc_an=False, privat_woerter="")


class CloudDenkenTest(CloudBasis):
    def bleibt_lokal(self, text, gespraech=None):
        vorher = len(self.ki.an(CLOUD))
        ev = self.chat(text, gespraech=gespraech)
        self.assertEqual(len(self.ki.an(CLOUD)), vorher, "nothing may go to the cloud: " + text)
        for m in self.typ(ev, "modell"):
            self.assertFalse(m["cloud"])
        return ev

    def test_rechnung_geht_in_die_cloud(self):
        ev = self.chat("Was ist 17 mal 24?")
        m = self.typ(ev, "modell")[0]
        self.assertEqual((m["anbieter"], m["modell"], m["cloud"]), ("openrouter", "guenstig/modell", True))
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Cloud-Antwort")
        self.assertEqual(self.ki.an(CHAT), [])
        body = self.ki.an(CLOUD)[0]["body"]
        self.assertNotIn("chat_template_kwargs", body)
        self.assertGreaterEqual(body["max_tokens"], 2500)
        g = self.app.dienste["gespraeche"].laden(self.gid(ev))
        self.assertEqual([n["ort"] for n in g["nachrichten"]], ["cloud", "cloud"])

    def test_smalltalk_bleibt_lokal(self):
        self.bleibt_lokal("Wie geht es dir?")

    def test_standard_ist_aus(self):
        self.einstellen(denken_cloud=False)
        self.bleibt_lokal("Was ist 17 mal 24?")

    def test_nur_im_automatik_modus(self):
        for modus in ("aus", "nur_missionen", "immer"):
            self.einstellen(denken=modus)
            self.bleibt_lokal("Was ist 17 mal 24?")

    def test_private_nachricht_bleibt_lokal(self):
        for weiche in (True, False):        # the cloud route never sends private data, even with the switch off
            self.einstellen(privat_weiche=weiche)
            ev = self.bleibt_lokal("Rechne mein Gehalt von 3000 Euro aufs Jahr hoch")
            self.assertTrue(self.ki.an(CHAT)[-1]["body"]["chat_template_kwargs"]["enable_thinking"])
            self.assertTrue(self.typ(ev, "fertig"))

    def test_eigenes_stichwort_bleibt_lokal(self):
        self.einstellen(privat_woerter="Uferbar")
        self.bleibt_lokal("Was kostet die Uferbar im Monat?")

    def test_privates_gespraech_bleibt_lokal(self):
        gid = self.gid(self.chat("Meine IBAN ist DE89 3704 0044 0532 0130 00"))
        self.bleibt_lokal("Und was ist 12 mal 12?", gespraech=gid)

    def test_strikt_lokal(self):
        self.einstellen(strikt_lokal=True)
        self.bleibt_lokal("Was ist 17 mal 24?")

    def test_ohne_modell_oder_schluessel_lokal(self):
        self.einstellen(denken_cloud_modell="")
        self.bleibt_lokal("Was ist 17 mal 24?")
        self.einstellen(denken_cloud_modell="guenstig/modell", openrouter_key="")
        self.bleibt_lokal("Was ist 17 mal 24?")

    def test_kostenlimit_bleibt_lokal(self):
        self.einstellen(kosten_limit=5.0, kosten_preise="guenstig = 1 / 2")
        kosten = self.app.dienste["kosten"]
        with mock.patch.object(kosten, "_monat_usd", return_value=100.0):
            ev = self.bleibt_lokal("Was ist 17 mal 24?")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt", "answered locally instead of refused")

    def test_kostenlimit_ohne_preis_bleibt_lokal(self):
        self.einstellen(kosten_limit=5.0)
        with mock.patch.object(anbieter, "modelle_openrouter") as liste:
            self.bleibt_lokal("Was ist 17 mal 24?")
        liste.assert_called_once()

    def test_lokaler_verlauf_und_gedaechtnis_bleiben_lokal(self):
        self.app.dienste["gedaechtnis"].merken("Spinat-Geheimrezept")
        self.ki.antwort = "Lokale Geheimantwort"
        gid = self.gid(self.chat("Mein Hund heißt Waldemar"))
        self.chat("Was ist 17 mal 24?", gespraech=gid)
        gesendet = self.gesendete_texte(CLOUD)
        self.assertIn("17 mal 24", gesendet)
        for geheim in ("Waldemar", "Geheimantwort", "Spinat-Geheimrezept"):
            self.assertNotIn(geheim, gesendet)

    def test_pc_befehl_bleibt_lokal(self):
        pc = self.app.dienste["pc"]
        with mock.patch.object(pc, "befehl", return_value=("liste", "Ordner")), \
                mock.patch.object(pc, "aktion", return_value="ERFOLGREICH: geheim.txt"):
            self.bleibt_lokal("Was liegt im Ordner Abrechnung 2026?")

    def test_geliehene_cloud_ki_bekommt_keine_pc_steuerung(self):
        self.einstellen(pc_an=True)
        pc = self.app.dienste["pc"]
        with mock.patch.object(pc, "prompt", return_value="PC-STEUERUNG-ANLEITUNG"), \
                mock.patch.object(pc, "aktion") as aktion:
            self.chat("Was ist 17 mal 24?")
        self.assertNotIn("PC-STEUERUNG-ANLEITUNG", self.gesendete_texte(CLOUD))
        aktion.assert_not_called()

    def test_cloud_anbieter_bleibt_wie_gewaehlt(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev = self.chat("Was ist 17 mal 24?")
        self.assertEqual(self.typ(ev, "modell")[0]["anbieter"], "claude")
        self.assertEqual(self.ki.an(CLOUD), [])


if __name__ == "__main__":
    unittest.main()
