"""Offline fallback voice: Whisper on demand (mock process), Piper for the browser voice, speakable German text, and
the browser side (run with node)."""
import array
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import helfer
from helfer import WURZEL

from jarvis.kern import geraete
from jarvis.kern.sprechtext import sprechtext
from jarvis.module import hoeren as hoeren_mod
from jarvis.module import stimme as stimme_mod

NODE = shutil.which("node")


def wav(sekunden=1.0, wert=3000, rate=16000, kanaele=1):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", [wert, -wert] * int(rate * sekunden * kanaele / 2)).tobytes())
    return b.getvalue()


class Prozess(object):
    def __init__(self, befehl, ende=None):
        self.befehl, self.ende = befehl, ende

    def poll(self):
        return self.ende

    def kill(self):
        self.ende = -9

    def wait(self, zeit=None):
        return self.ende


class Basis(helfer.ServerTest):
    module = ("system", "stimme", "hoeren", "datenschutz")

    def setUp(self):
        ordner = os.path.join(self.daten, "sprache")
        os.makedirs(ordner, exist_ok=True)
        self.dateien = {n: os.path.join(ordner, n) for n in ("whisper-server.exe", "ggml-small.bin", "piper.exe",
                                                              "de.onnx", "de.onnx.json")}
        for p in self.dateien.values():
            with open(p, "wb") as f:
                f.write(b"x")
        self.einstellen(ersatz_an=True, ersatz_testen=False, ersatz_erkennung="whisper", stimme="browser",
                        hoeren_programm=self.dateien["whisper-server.exe"], hoeren_modell=self.dateien["ggml-small.bin"],
                        piper_pfad=self.dateien["piper.exe"], piper_stimme=self.dateien["de.onnx"], strikt_lokal=False,
                        hoeren_woerter="Uferbar", ersatz_stimme_lokal=True)
        self.prozesse, self.anfragen, self.gesprochen = [], [], []
        self.antworten = []

        def starten(befehl):
            self.prozesse.append(Prozess(befehl))
            return self.prozesse[-1]

        def anfragen(port, audio, felder):
            self.anfragen.append((port, len(audio), felder))
            a = self.antworten.pop(0) if self.antworten else " Hallo Welt.\n"
            if isinstance(a, Exception):
                raise a
            return a

        def piper(befehl, eingabe):
            self.gesprochen.append(eingabe.decode("utf-8"))
            with open(befehl[befehl.index("--output_file") + 1], "wb") as f:
                f.write(wav(0.5))
            return 0
        for ziel, name, ersatz in ((hoeren_mod, "prozess_starten", starten), (hoeren_mod, "whisper_anfragen", anfragen),
                                   (hoeren_mod, "lauscht", lambda port: True),
                                   (hoeren_mod, "an_jarvis_binden", lambda p: None),
                                   (stimme_mod, "piper_ausfuehren", piper)):
            p = mock.patch.object(ziel, name, ersatz)
            p.start()
            self.addCleanup(p.stop)
        self.h = self.app.dienste["hoeren"]
        self.addCleanup(self.h.stoppen)

    def einstellen(self, **werte):
        self.assertEqual(self.app.einstellungen.aendern(werte)[0], {})

    def hoere(self, audio):
        return self.post("/api/hoeren", {"audio": base64.b64encode(audio).decode("ascii")})


class Erkennung(Basis):
    def test_start_erst_bei_bedarf_und_wiederverwendet(self):
        self.assertEqual(self.get("/api/hoeren")[2]["laeuft"], False)
        self.assertEqual(self.prozesse, [])
        s, _, j = self.hoere(wav())
        self.assertEqual((s, j["text"]), (200, "Hallo Welt."), j)
        self.assertEqual(self.post("/api/hoeren/start", {})[0], 200)
        self.hoere(wav())
        self.assertEqual(len(self.prozesse), 1)
        befehl = self.prozesse[0].befehl
        self.assertEqual(befehl[:3], [self.dateien["whisper-server.exe"], "-m", self.dateien["ggml-small.bin"]])
        self.assertIn("-ng", befehl, "CPU only: the graphics card belongs to the language model")
        self.assertEqual(befehl[befehl.index("--host") + 1], "127.0.0.1")
        self.assertEqual(befehl[befehl.index("-l") + 1], "de")
        felder = self.anfragen[0][2]
        self.assertEqual((felder["language"], felder["audio_ctx"]), ("de", "768"))
        self.assertEqual(felder["prompt"], "Jarvis, Uferbar.")

    def test_lange_aufnahme_ohne_verkuerzten_blick(self):
        self.hoere(wav(18))
        self.assertNotIn("audio_ctx", self.anfragen[0][2])

    def test_ruhe_beendet_whisper(self):
        self.hoere(wav())
        self.h.ruhe_pruefen(3600)
        self.assertTrue(self.h.laeuft(), "used a moment ago")
        self.h._zuletzt -= 301
        self.h.ruhe_pruefen(300)
        self.assertFalse(self.h.laeuft())
        self.assertEqual(self.prozesse[0].ende, -9)
        self.hoere(wav())
        self.assertEqual(len(self.prozesse), 2)

    def test_geaenderte_einstellung_startet_neu(self):
        self.hoere(wav())
        anderes = os.path.join(os.path.dirname(self.dateien["ggml-small.bin"]), "ggml-base.bin")
        shutil.copy(self.dateien["ggml-small.bin"], anderes)
        self.einstellen(hoeren_modell=anderes)
        self.hoere(wav())
        self.assertEqual((len(self.prozesse), self.prozesse[0].ende), (2, -9))

    def test_stille_startet_nichts(self):
        s, _, j = self.hoere(wav(wert=0))
        self.assertEqual((s, j["text"], self.prozesse), (200, "", []))

    def test_ungueltige_aufnahmen(self):
        for audio in (b"kein wav", wav(0.05), wav(61), wav(kanaele=2)):
            self.assertEqual(self.hoere(audio)[0], 400, len(audio))
        for daten in ({}, {"audio": 5}, {"audio": "%%%"}, {"audio": "A" * 5_000_000}):
            self.assertIn(self.post("/api/hoeren", daten)[0], (400, 413))
        self.assertEqual(self.prozesse, [])

    def test_nur_echtes_programm(self):
        for pfad in (os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32", "cmd.exe"), "whisper-server.exe", ""):
            self.einstellen(hoeren_programm=pfad)
            self.assertEqual(self.hoere(wav())[0], 409, pfad)
        self.einstellen(hoeren_programm=self.dateien["whisper-server.exe"], hoeren_modell=self.dateien["piper.exe"])
        self.assertEqual(self.post("/api/hoeren/start", {})[0], 409)
        self.assertEqual(self.prozesse, [])

    def test_ausgeschaltet(self):
        for werte in ({"ersatz_an": False}, {"ersatz_an": True, "ersatz_erkennung": "browser"}):
            self.einstellen(**werte)
            self.assertEqual(self.hoere(wav())[0], 409)
            self.assertEqual(self.get("/api/hoeren")[2]["erkennung"], False)
        self.assertEqual(self.prozesse, [])

    def test_absturz_einmal_neu_starten_dann_fehler(self):
        self.antworten = [ConnectionResetError("weg"), "Noch da."]
        self.assertEqual(self.hoere(wav())[2]["text"], "Noch da.")
        self.assertEqual(len(self.prozesse), 2)
        self.antworten = [ValueError("x"), ValueError("y")]
        self.assertEqual(self.hoere(wav())[0], 502)
        self.assertFalse(self.h.laeuft())

    def test_start_scheitert(self):
        with mock.patch.object(hoeren_mod, "prozess_starten", lambda b: Prozess(b, ende=1)), \
                mock.patch.object(hoeren_mod, "lauscht", lambda port: False):
            s, _, j = self.post("/api/hoeren/start", {})
        self.assertEqual(s, 502, j)
        self.assertFalse(self.h.laeuft())

    def test_stand(self):
        self.einstellen(ersatz_testen=True)
        j = self.get("/api/hoeren")[2]
        self.assertEqual((j["an"], j["erkennung"], j["stimme"], j["testen"], j["grund"]), (True, True, True, True, ""))
        self.einstellen(stimme="aus", hoeren_modell="")
        j = self.get("/api/hoeren")[2]
        self.assertEqual((j["erkennung"], j["stimme"]), (False, False))
        self.assertIn("Whisper", j["grund"])

    def test_selbsttest_ohne_mikrofon(self):
        s, _, j = self.post("/api/hoeren/testen", {})
        self.assertEqual((s, j["gehoert"]), (200, "Hallo Welt."), j)
        self.assertIn("Ersatz-Stimme bereit", j["text"])
        self.assertEqual(len(self.gesprochen), 1)

    def test_datenschutz_zeigt_lokalen_weg(self):
        zeilen = {z["bereich"]: z for z in self.get("/api/datenschutz/uebersicht")[2]["zeilen"]}
        self.assertFalse(zeilen["Spracheingabe"]["raus"])
        self.assertIn("Whisper", zeilen["Spracheingabe"]["text"])
        self.assertIn("Piper", zeilen["Sprachausgabe"]["text"])

    def test_geraete_duerfen_zuhoeren_nicht_testen(self):
        for pfad in ("/api/hoeren", "/api/hoeren/start", "/api/stimme"):
            self.assertTrue(geraete.darf("POST", pfad, ())[0], pfad)
        self.assertFalse(geraete.darf("POST", "/api/hoeren/testen", ())[0])


class Grafikkarte(Basis):
    """hoeren_gpu_programm: the CUDA build of whisper-server when enough graphics memory is free, else the CPU build."""

    def setUp(self):
        super().setUp()
        ordner = os.path.join(self.daten, "sprache", "cuda")
        os.makedirs(ordner, exist_ok=True)
        self.gpu = os.path.join(ordner, "whisper-server.exe")
        with open(self.gpu, "wb") as f:
            f.write(b"x")
        self.einstellen(hoeren_gpu_programm=self.gpu)
        self.frei = 8000
        p = mock.patch.object(hoeren_mod, "gpu_frei_mb", lambda: self.frei)
        p.start()
        self.addCleanup(p.stop)
        self.h._gpu_kaputt = ""                 # the service lives as long as the test server

    def programme(self):
        return [(p.befehl[0], "-ng" in p.befehl) for p in self.prozesse]

    def test_aus_wenn_leer(self):
        self.einstellen(hoeren_gpu_programm="")
        self.hoere(wav())
        self.assertEqual(self.programme(), [(self.dateien["whisper-server.exe"], True)])

    def test_grafikkarte_wenn_platz(self):
        self.hoere(wav())
        self.hoere(wav())
        self.assertEqual(self.programme(), [(self.gpu, False)], "started once, reused")
        befehl = self.prozesse[0].befehl
        self.assertEqual(befehl[befehl.index("-m") + 1], self.dateien["ggml-small.bin"])

    def test_unbekannter_speicher_versucht_grafikkarte(self):
        self.frei = None
        self.hoere(wav())
        self.assertEqual(self.programme(), [(self.gpu, False)])

    def test_zu_wenig_speicher_prozessor(self):
        self.frei = hoeren_mod.GPU_FREI_MB - 1
        s, _, j = self.hoere(wav())
        self.assertEqual((s, j["text"]), (200, "Hallo Welt."))
        self.assertEqual(self.programme(), [(self.dateien["whisper-server.exe"], True)])

    def test_kein_echtes_programm_prozessor(self):
        self.einstellen(hoeren_gpu_programm=os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32", "cmd.exe"))
        self.hoere(wav())
        self.assertEqual(self.programme(), [(self.dateien["whisper-server.exe"], True)])

    def test_start_scheitert_rueckfall_auf_prozessor(self):
        def starten(befehl):
            self.prozesse.append(Prozess(befehl, ende=1 if befehl[0] == self.gpu else None))
            return self.prozesse[-1]
        with mock.patch.object(hoeren_mod, "prozess_starten", starten), \
                mock.patch.object(hoeren_mod, "lauscht", lambda port: self.prozesse[-1].ende is None):
            s, _, j = self.hoere(wav())
            self.assertEqual((s, j["text"]), (200, "Hallo Welt."), j)
            self.h.stoppen()
            self.hoere(wav())
        self.assertEqual(self.programme(), [(self.gpu, False), (self.dateien["whisper-server.exe"], True),
                                            (self.dateien["whisper-server.exe"], True)], "no second GPU try")

    def test_absturz_auf_grafikkarte_weiter_auf_prozessor(self):
        self.antworten = [ConnectionResetError("weg"), "Noch da."]
        self.assertEqual(self.hoere(wav())[2]["text"], "Noch da.")
        self.assertEqual(self.programme(), [(self.gpu, False), (self.dateien["whisper-server.exe"], True)])

    def test_neue_einstellung_versucht_grafikkarte_wieder(self):
        self.h._gpu_kaputt = self.gpu
        self.hoere(wav())
        anderes = os.path.join(os.path.dirname(self.gpu), "neu", "whisper-server.exe")
        os.makedirs(os.path.dirname(anderes))
        shutil.copy(self.gpu, anderes)
        self.einstellen(hoeren_gpu_programm=anderes)
        self.hoere(wav())
        self.assertEqual(self.programme(), [(self.dateien["whisper-server.exe"], True), (anderes, False)])


class Stimme(Basis):
    def test_ersatz_spricht_mit_piper_statt_browser(self):
        kopf = {"Content-Type": "application/json", "X-Jarvis": "1"}
        s, r, _ = self.roh("POST", "/api/stimme", kopf=kopf, koerper=b'{"text": "Um 14:30 sind es 18 \\u00b0C.", "ersatz": true}')
        self.assertEqual((s, r.getheader("Content-Type")), (200, "audio/wav"))
        self.assertEqual(self.gesprochen, ["Um vierzehn Uhr dreißig sind es 18 Grad Celsius."])
        self.assertEqual(self.post("/api/stimme", {"text": "x"})[0], 409, "without the flag the browser voice stays")
        self.assertEqual(self.post("/api/stimme", {"text": "```code```", "ersatz": True})[0], 400)
        for werte in ({"ersatz_an": False}, {"ersatz_an": True, "stimme": "aus"}):
            self.einstellen(**werte)
            self.assertEqual(self.post("/api/stimme", {"text": "x", "ersatz": True})[0], 409, werte)
        self.assertEqual(len(self.gesprochen), 1)

    def test_stimme_per_zuruf(self):
        """"Jette, ...": this Phonon voice reads, whatever is chosen in the header; other names are refused."""
        st = self.app.dienste["stimme"]
        gerufen = []

        def lokal(s, text, art="phonon"):
            gerufen.append((s.get("phonon_stimme"), art))
            return b"RIFF"
        with mock.patch.object(st, "lokal", lokal):
            for werte in ({"stimme": "browser"}, {"stimme": "phonon", "phonon_stimme": "anton"}):
                self.einstellen(**werte)
                self.assertEqual(self.post("/api/stimme", {"text": "Hallo", "phonon_stimme": "jette"})[0], 200, werte)
            self.assertEqual(self.post("/api/stimme", {"text": "Hallo", "phonon_stimme": "charon"})[0], 400)
        self.assertEqual(gerufen, [("jette", "phonon"), ("jette", "phonon")])
        self.assertEqual(self.app.einstellungen.wert("phonon_stimme"), "anton", "the setting itself stays")

    def test_browser_stimme_trotz_ersatz(self):
        """"Browser" in the header: the browser voice itself, while Whisper keeps listening on this PC."""
        self.einstellen(ersatz_stimme_lokal=False)
        j = self.get("/api/hoeren")[2]
        self.assertEqual((j["erkennung"], j["stimme"]), (True, False))
        self.assertEqual(self.post("/api/stimme", {"text": "x", "ersatz": True})[0], 409)
        self.assertEqual(self.gesprochen, [])
        zeilen = {z["bereich"]: z for z in self.get("/api/datenschutz/uebersicht")[2]["zeilen"]}
        self.assertNotIn("Piper", zeilen["Sprachausgabe"]["text"])
        self.einstellen(stimme="piper")                     # the switch only concerns the choice "Browser"
        self.assertTrue(self.get("/api/hoeren")[2]["stimme"])
        self.assertEqual(self.post("/api/stimme", {"text": "x", "ersatz": True})[0], 200)

    def test_pfade_werden_vorbelegt(self):
        ordner = os.path.join(self.daten, "ablage")
        for teile in (("piper", "piper.exe"), ("models", "ggml-small.bin")):
            os.makedirs(os.path.join(ordner, teile[0]), exist_ok=True)
            open(os.path.join(ordner, *teile), "wb").close()
        self.einstellen(piper_pfad="", hoeren_modell="", piper_stimme="", hoeren_programm="eigenes")
        with mock.patch.object(stimme_mod, "STIMME_ORDNER", ordner):
            hoeren_mod.vorbelegen(self.app)
        s = self.app.einstellungen.alle()
        self.assertEqual(s["piper_pfad"], os.path.join(ordner, "piper", "piper.exe"))
        self.assertEqual(s["hoeren_modell"], os.path.join(ordner, "models", "ggml-small.bin"))
        self.assertEqual((s["piper_stimme"], s["hoeren_programm"]), ("", "eigenes"), "missing files and own paths stay")


class Anfrage(unittest.TestCase):
    def test_formular_an_whisper_server(self):
        gesehen = {}

        class Antwort(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                gesehen["pfad"] = self.path
                gesehen["art"] = self.headers["Content-Type"]
                gesehen["koerper"] = self.rfile.read(int(self.headers["Content-Length"]))
                daten = json.dumps({"text": " Grüße\n"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(daten)))
                self.end_headers()
                self.wfile.write(daten)
        srv = HTTPServer(("127.0.0.1", 0), Antwort)
        threading.Thread(target=srv.handle_request, daemon=True).start()
        try:
            text = hoeren_mod.whisper_anfragen(srv.server_address[1], b"RIFF-TON", {"language": "de", "prompt": "Enz."})
        finally:
            time.sleep(0.05)
            srv.server_close()
        self.assertEqual(text, " Grüße\n")
        self.assertEqual(gesehen["pfad"], "/inference")
        grenze = gesehen["art"].split("boundary=")[1].encode("ascii")
        teile = gesehen["koerper"].split(b"--" + grenze)
        self.assertIn(b'name="language"\r\n\r\nde\r\n', teile[1])
        self.assertIn(b'name="file"; filename="a.wav"', teile[3])
        self.assertIn(b"\r\n\r\nRIFF-TON\r\n", teile[3])

    @unittest.skipUnless(sys.platform == "win32", "Windows job objects")
    def test_whisper_endet_mit_jarvis(self):
        """A killed Jarvis must not leave the recogniser behind."""
        eltern = ("import subprocess, sys, os\n"
                  "sys.path.insert(0, %r)\n"
                  "from jarvis.module import hoeren\n"
                  "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], "
                  "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                  "hoeren.an_jarvis_binden(p)\n"
                  "print(p.pid, flush=True)\n"
                  "os._exit(0)\n") % WURZEL
        r = subprocess.run([sys.executable, "-c", eltern], capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        pid = int(r.stdout.split()[0])
        for _ in range(50):
            liste = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True).stdout
            if str(pid).encode() not in liste:
                return
            time.sleep(0.1)
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        self.fail("the child process survived")


class Texte(unittest.TestCase):
    def test_whisper_text_bereinigen(self):
        b = hoeren_mod.bereinigen
        self.assertEqual(b(' "Schreib auf die Liste: Eis\nwürfel."\n'), "Schreib auf die Liste: Eiswürfel.")
        self.assertEqual(b(" Hallo.\n Wie geht's?\n"), "Hallo. Wie geht's?")
        for nichts in ("[Musik]", " * Schnauben *\n", "(Lachen)", "Untertitelung des ZDF, 2020", "♪♪", " . ",
                       "Vielen Dank fürs Zuschauen!", "Untertitel der Amara.org-Community"):
            self.assertEqual(b(nichts), "", nichts)
        self.assertEqual(b("Vielen Dank."), "Vielen Dank.")

    def test_sprechtext(self):
        faelle = {
            "Heute ist der 29.07.2026.": "Heute ist der neunundzwanzigste Juli zweitausendsechsundzwanzig.",
            "Wir sehen uns am 3.5.": "Wir sehen uns am dritten Mai.",
            "Am 1. Mai 1999": "Am ersten Mai 1999",
            "seit 1.1.1999 und 2.2.2001": "seit ersten Januar neunzehnhundertneunundneunzig und zweite Februar zweitausendeins",
            "Version 2.9.17 und IP 192.168.1.1": "Version 2.9.17 und IP 192.168.1.1",
            "Um 14:00 Uhr, dann 9:01.": "Um vierzehn Uhr, dann neun Uhr eins.",
            "Format 16:9, Stand 3:2": "Format 16:9, Stand 3:2",
            "18°C, 40 %, 12 km/h, 5 km, 3€": "18 Grad Celsius, 40 Prozent, 12 Kilometer pro Stunde, 5 Kilometer, 3 Euro",
            "**Fett** und [ein Link](https://x.de/a) sowie https://y.de/b": "Fett und ein Link sowie Link",
            "- Punkt eins\n- Punkt zwei 🎉": "Punkt eins Punkt zwei",
            "RBE in Vaihingen an der Enz": "Er Be E in Faihingen an der Enz",
            "<think>nein</think>Ja.```print(1)```": "Ja.",
        }
        for roh, gesprochen in faelle.items():
            self.assertEqual(sprechtext(roh), gesprochen, roh)
        self.assertEqual(sprechtext("```nur code```"), "")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Browser(unittest.TestCase):
    def test_ersatzstimme_im_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "ersatz_stimme.js")], capture_output=True, timeout=90)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 24, ausgabe)


if __name__ == "__main__":
    unittest.main()
