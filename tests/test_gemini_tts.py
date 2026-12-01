"""Voice "Gemini Flash": the request to Google (a local stand-in), what may go there, costs, limits, and the browser
side (tests/gemini_stimme.js, run with node)."""
import base64
import json
import os
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import helfer
from helfer import WURZEL

from jarvis.kern import gemini_tts
from jarvis.module import stimme as stimme_mod

NODE = shutil.which("node")
TON = b"\x01\x02" * 12000                                    # half a second
NUTZUNG = {"total_input_tokens": 20, "total_output_tokens": 100, "total_thought_tokens": 5}


def stueck(daten):
    return {"event_type": "step.delta", "delta": {"type": "audio", "data": base64.b64encode(daten).decode("ascii")}}


def fertig(nutzung=NUTZUNG):
    return {"event_type": "interaction.completed", "interaction": {"usage": nutzung} if nutzung else {}}


class Google(BaseHTTPRequestHandler):
    """Answers as the next entry of server.plan says: (status, events or error text). Remembers every request."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        koerper = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.gesehen.append((koerper, self.headers.get("x-goog-api-key")))
        status, inhalt = self.server.plan.pop(0) if self.server.plan else (200, [stueck(TON), fertig()])
        self.send_response(status)
        self.end_headers()
        if status != 200:
            self.wfile.write(json.dumps({"error": {"message": inhalt}}).encode())
            return
        for ev in inhalt:
            self.wfile.write(("event: x\ndata: %s\n\n" % json.dumps(ev)).encode())
        self.wfile.write(b"data: [DONE]\n\n")


class Basis(helfer.ServerTest):
    module = ("system", "ki", "kosten", "gedaechtnis", "stimme", "hoeren", "datenschutz")

    @classmethod
    def setUpClass(cls):
        super(Basis, cls).setUpClass()
        cls.google = ThreadingHTTPServer(("127.0.0.1", 0), Google)
        threading.Thread(target=cls.google.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.google.shutdown()
        cls.google.server_close()
        super(Basis, cls).tearDownClass()

    def setUp(self):
        self.google.gesehen, self.google.plan = [], []
        p = mock.patch.object(gemini_tts, "URL", "http://127.0.0.1:%d/v1beta/interactions" % self.google.server_port)
        p.start()
        self.addCleanup(p.stop)
        self.st = self.app.dienste["stimme"]
        self.st.gemini_grenze = gemini_tts.Grenze()
        self.kosten = self.app.dienste["kosten"]
        self.kosten.tage.clear()
        self.einstellen(stimme="gemini", gemini_key="test-schluessel-123", gemini_tts_stimme="Charon",
                        gemini_tts_stil=gemini_tts.STIL, gemini_tts_limit=10, aussprache="Ralph = Ralf", strikt_lokal=False,
                        privat_weiche=True, privat_woerter="", kosten_limit=0.0)

    def einstellen(self, **werte):
        self.assertEqual(self.app.einstellungen.aendern(werte)[0], {})

    def sprich(self, text="Hallo.", **mehr):
        s, _, t = self.roh("POST", "/api/stimme/gemini", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps(dict(mehr, text=text)).encode())
        return s, [json.loads(z) for z in t.splitlines() if z.strip()]

    def gebucht(self):
        return [(name, e) for tag in self.kosten.tage.values() for name, e in tag.items()]


class Vorlesen(Basis):
    def test_ton_kommt_stueckweise_und_wird_gebucht(self):
        self.google.plan = [(200, [stueck(TON), stueck(TON), fertig()])]
        s, zeilen = self.sprich("**Morgen**, Ralph! <laugh> In Vaihingen: https://example.org/x")
        self.assertEqual(s, 200, zeilen)
        self.assertEqual([z["t"] for z in zeilen], ["ton", "ton", "ende"])
        self.assertEqual(base64.b64decode(zeilen[0]["d"]), TON)
        koerper, schluessel = self.google.gesehen[0]
        self.assertEqual(schluessel, "test-schluessel-123")
        self.assertEqual((koerper["model"], koerper["stream"], koerper["store"]), ("gemini-3.8-flash-tts", True, False))
        self.assertEqual(koerper["generation_config"], {"speech_config": [{"voice": "Charon"}]})
        teil = koerper["input"][0]["content"][0]
        # pronunciation list applied, markdown and link gone, no angle bracket, place names as written
        self.assertEqual(teil["text"], "Morgen , Ralf! laugh In Vaihingen: Link")
        self.assertEqual(teil["annotations"], [{"type": "speech_metadata", "style": gemini_tts.STIL}])
        (name, e), = self.gebucht()
        self.assertEqual(name, "gemini|gemini-3.8-flash-tts")
        self.assertEqual((e["ein"], e["aus"], e["lokal"]), (20, 105, False))
        eingabe, ausgabe = self.kosten.preis("gemini", gemini_tts.MODELL)
        self.assertAlmostEqual(e["usd"], (20 * eingabe + 105 * ausgabe) / 1e6, places=6)
        self.assertNotIn("geschaetzt", e)

    def test_stimme_und_stil_sind_einstellbar(self):
        self.einstellen(gemini_tts_stimme="Kore", gemini_tts_stil="")
        self.assertEqual(self.sprich()[0], 200)
        koerper = self.google.gesehen[0][0]
        self.assertEqual(koerper["generation_config"]["speech_config"], [{"voice": "Kore"}])
        self.assertNotIn("annotations", koerper["input"][0]["content"][0])

    def test_preise_der_preisliste(self):
        from jarvis.module.kosten import gemini_preis
        self.assertEqual(gemini_preis(gemini_tts.MODELL, "2026-12-01"), (0.50, 9.00))
        self.assertEqual(gemini_preis(gemini_tts.MODELL, "2027-01-01"), (1.00, 18.00))

    def test_ohne_zahlen_von_google_wird_geschaetzt(self):
        self.google.plan = [(200, [stueck(TON * 4), fertig(None)])]
        self.assertEqual(self.sprich()[0], 200)
        (_, e), = self.gebucht()
        self.assertEqual((e["aus"], e["geschaetzt"]), (51, True))           # 2 s of sound, 25 tokens a second

    def test_abbruch_mitten_im_ton(self):
        self.google.plan = [(200, [stueck(TON), {"event_type": "error", "error": {"message": "weg"}}])]
        s, zeilen = self.sprich()
        self.assertEqual((s, [z["t"] for z in zeilen]), (200, ["ton", "fehler"]))
        self.assertIn("weg", zeilen[1]["text"])
        self.assertEqual(self.gebucht()[0][1]["aus"], 13, "what was sent so far is booked")

    def test_fehler_vor_dem_ersten_ton(self):
        for plan, code in (((500, "kaputt"), 502), ((200, [fertig(None)]), 502),
                           ((200, [{"error": {"message": "nein"}}]), 502)):
            self.google.plan = [plan]
            s, zeilen = self.sprich()
            self.assertEqual((s, zeilen[0]["ok"]), (code, False), zeilen)
        self.assertEqual(self.gebucht(), [], "nothing was heard, nothing is booked")

    def test_anfragegrenze_von_google_sperrt_so_lange_wie_verlangt(self):
        self.google.plan = [(429, "Rate limit exceeded (limit: 10 requests per minute on Tier 1). Please retry in 57s")]
        s, zeilen = self.sprich()
        self.assertEqual(s, 429)
        self.assertIn("10 requests per minute", zeilen[0]["fehler"])
        s, zeilen = self.sprich()
        self.assertEqual((s, len(self.google.gesehen)), (429, 1), "Google is not asked again while it said wait")
        self.assertIn("wieder in", zeilen[0]["fehler"])
        self.assertEqual(self.gebucht(), [])

    def test_eigene_anfragegrenze(self):
        self.einstellen(gemini_tts_limit=2)
        self.assertEqual([self.sprich()[0] for _ in range(3)], [200, 200, 429])
        self.assertEqual(len(self.google.gesehen), 2)

    def test_nichts_an_google(self):
        for einstellungen, text, code in (
                (dict(strikt_lokal=True), "Hallo.", 403),
                (dict(), "Das Passwort ist Tomate.", 403),
                (dict(), "privat: Wir treffen uns.", 403),
                (dict(), "Ruf 0171 2345678 an.", 403),
                (dict(privat_woerter="Tomate"), "Die Tomate ist reif.", 403),
                (dict(gemini_key=""), "Hallo.", 409),
                (dict(), "```nur code```", 400),
                (dict(stimme="phonon"), "Hallo.", 409)):
            self.setUp()
            self.einstellen(**einstellungen)
            s, zeilen = self.sprich(text)
            self.assertEqual((s, self.google.gesehen), (code, []), "%s %s %s" % (einstellungen, text, zeilen))
        # without the privacy switch only what is marked private or looks like credentials stays
        self.setUp()
        self.einstellen(privat_weiche=False)
        self.assertEqual(self.sprich("Ruf 0171 2345678 an.")[0], 200)

    def test_gerufen_spricht_flash_auch_wenn_eine_andere_stimme_gewaehlt_ist(self):
        self.einstellen(stimme="phonon")
        self.assertEqual(self.sprich(zuruf=True)[0], 200)

    def test_kostenlimit(self):
        self.einstellen(kosten_limit=0.01)
        self.kosten.buchen_fest("gemini", "x", 5.0, True)
        s, zeilen = self.sprich()
        self.assertEqual((s, self.google.gesehen), (409, []))
        self.assertIn("Kostenlimit", zeilen[0]["fehler"])

    def test_ersatz_route_spricht_lokal_und_nie_ueber_google(self):
        with mock.patch.object(stimme_mod.Stimme, "lokal", return_value=b"RIFFxxxx") as lokal:
            for daten in ({"text": "Hallo."}, {"text": "Hallo.", "ersatz": True}):
                s, _, t = self.roh("POST", "/api/stimme", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                                   koerper=json.dumps(daten).encode())
                self.assertEqual((s, t), (200, "RIFFxxxx"), t)
            self.assertEqual([c.args[2] for c in lokal.call_args_list], ["phonon", "phonon"])
        self.assertEqual(self.google.gesehen, [])

    def test_gekoppeltes_handy_darf_die_stimme_nutzen(self):
        from jarvis.kern import geraete
        self.assertTrue(geraete.darf("POST", "/api/stimme/gemini", set())[0])

    def test_datenschutz_uebersicht(self):
        text = json.dumps(self.get("/api/datenschutz/uebersicht")[2], ensure_ascii=False)
        self.assertIn("Antworten gehen zum Vorlesen an Google", text)
        self.einstellen(strikt_lokal=True)
        text = json.dumps(self.get("/api/datenschutz/uebersicht")[2], ensure_ascii=False)
        self.assertIn("Statt Gemini Flash liest die Stimme auf deinem PC", text)


class Grenze(unittest.TestCase):
    def test_je_minute(self):
        t = [100.0]
        g = gemini_tts.Grenze(lambda: t[0])
        g.nehmen(2)
        g.nehmen(2)
        with self.assertRaises(Exception):
            g.nehmen(2)
        t[0] += 60
        g.nehmen(2)
        g.sperren(30)
        t[0] += 29
        with self.assertRaises(Exception):
            g.nehmen(2)
        t[0] += 2
        g.nehmen(2)

    def test_wartezeit(self):
        w = gemini_tts.wartezeit
        self.assertEqual([w("Please retry in 57s or upgrade"), w("retry in 2h3m4.5s"), w("retry in 1m30s"), w("limit")],
                         [57.0, 7384.5, 90.0, 60.0])


@unittest.skipUnless(NODE, "node fehlt")
class Browser(unittest.TestCase):
    def test_im_browser(self):
        p = subprocess.run([NODE, os.path.join(WURZEL, "tests", "gemini_stimme.js")], capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
