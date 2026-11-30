"""The local voice Phonon: the real worker process (with a stand-in for the package ptts), the choice between Phonon
and Piper, and what the settings and pages show. No installed voice is used."""
import io
import os
import subprocess
import sys
import time
import unittest
import wave
from unittest import mock

import helfer
from helfer import WURZEL

from jarvis.kern import phonon as phonon_mod
from jarvis.module import hoeren as hoeren_mod
from jarvis.module import stimme as stimme_mod

# Stands for numpy and ptts inside the worker. The spoken "audio" names the text, the voice and the speed.
NUMPY = """
class _Ton(bytes):
    def __mul__(self, x): return self
    def astype(self, art): return self
    def tobytes(self): return bytes(self)
def clip(x, a, b): return _Ton(x)
"""
PTTS = """
import os, sys, time
def set_num_threads(n): print("native noise %d" % n); os.write(1, b"more noise\\n")
class TTS:
    sample_rate = 24000
    def __init__(self, model, lang, quant, device):
        assert (lang, quant, device) == ("de", "q8_0", "cpu"), (lang, quant, device)
        if open(os.path.join(model, "model.q8.gguf"), "rb").read() == b"kaputt":
            raise ValueError("broken model")
        self.voices, self.conditions = [], {}
    def add_voice(self, name, path): self.voices.append(name)
    def set_conditions(self, c): self.conditions = c
    def synth(self, text, voice):
        if "Absturz" in text: os._exit(3)
        if "Haenger" in text: time.sleep(60)
        if "Fehler" in text: raise ValueError("nothing to synthesize")
        assert voice in self.voices, voice
        data = ("%s|%s|%s" % (voice, self.conditions.get("duration_delta", 0), text)).encode("utf-8")
        return data + b" " * (len(data) % 2)
"""
KIND = "import sys; sys.path[:0] = [%r, %r]; import phonon_worker as w; sys.exit(w.main(sys.argv[1:]))"


class Basis(helfer.ServerTest):
    module = ("system", "stimme", "hoeren", "datenschutz")

    def setUp(self):
        self.ordner = os.path.join(self.daten, "stimmen-%s" % self.id().split(".")[-1])
        basis = os.path.join(self.ordner, "phonon")
        python = os.path.join(basis, "venv", *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
        self.dateien = {"python": python, "piper": os.path.join(self.ordner, "piper.exe"),
                        "onnx": os.path.join(self.ordner, "de.onnx"), "json": os.path.join(self.ordner, "de.onnx.json")}
        for name in phonon_mod.MODELL_DATEIEN:
            self.dateien[name] = os.path.join(basis, "modell", name)
        for name in phonon_mod.STIMMEN:
            self.dateien[name] = os.path.join(basis, "stimmen", name + ".safetensors")
        for pfad in self.dateien.values():
            self.schreiben(pfad, b"x")
        ersatz = os.path.join(self.ordner, "attrappe")
        self.schreiben(os.path.join(ersatz, "numpy.py"), NUMPY.encode("utf-8"))
        self.schreiben(os.path.join(ersatz, "ptts.py"), PTTS.encode("utf-8"))
        self.befehle, self.prozesse, self.piper_texte = [], [], []

        def starten(befehl):
            self.befehle.append(befehl)
            kern = os.path.dirname(phonon_mod.WORKER)
            p = subprocess.Popen([sys.executable, "-I", "-c", KIND % (ersatz, kern)] + befehl[3:],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.prozesse.append(p)
            return p

        def piper(befehl, eingabe):
            self.piper_texte.append(eingabe.decode("utf-8"))
            with open(befehl[befehl.index("--output_file") + 1], "wb") as f:
                f.write(b"PIPER-TON")
            return 0

        for ziel, name, neu in ((stimme_mod, "STIMME_ORDNER", self.ordner), (stimme_mod, "piper_ausfuehren", piper),
                                (phonon_mod, "prozess_starten", starten), (phonon_mod, "an_jarvis_binden", lambda p: None)):
            patch = mock.patch.object(ziel, name, neu)
            patch.start()
            self.addCleanup(patch.stop)
        self.stimme = self.app.dienste["stimme"]
        self.addCleanup(self.stimme.phonon.stoppen)
        self.einstellen(ersatz_an=True, stimme="browser", phonon_stimme="anton", tempo=1.0, sprache="de-DE",
                        strikt_lokal=False, piper_pfad=self.dateien["piper"], piper_stimme=self.dateien["onnx"])

    @staticmethod
    def schreiben(pfad, inhalt):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "wb") as f:
            f.write(inhalt)

    def einstellen(self, **werte):
        self.assertEqual(self.app.einstellungen.aendern(werte)[0], {})

    def sprich(self, text, **daten):
        """(status, spoken text of the answer)"""
        daten.setdefault("ersatz", True)
        s, r, t = self.roh("POST", "/api/stimme", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=helfer.json.dumps(dict(daten, text=text)).encode("utf-8"))
        if s != 200:
            return s, t
        self.assertEqual(r.getheader("Content-Type"), "audio/wav")
        if t == "PIPER-TON":
            return s, "piper"
        return s, t

    def phonon(self, text, **daten):
        """voice|speed|text as the worker got it, taken out of its WAV answer."""
        wav = self.stimme.lokal(self.app.einstellungen.alle(), text, **daten)
        with wave.open(io.BytesIO(wav)) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (24000, 1, 2))
            return w.readframes(w.getnframes()).decode("utf-8").rstrip()


class Sprechen(Basis):
    def test_start_bei_bedarf_ein_prozess_fuer_alle_saetze(self):
        self.assertFalse(self.stimme.phonon.laeuft())
        self.assertEqual(self.befehle, [])
        s, t = self.sprich("Um 14:30 sind es 18 °C.")
        self.assertEqual(s, 200, t)
        self.assertIn("anton|0|Um vierzehn Uhr dreißig sind es 18 Grad Celsius.", t)
        self.assertIn("Zweiter Satz.", self.sprich("Zweiter Satz.")[1])
        self.assertEqual((len(self.befehle), self.piper_texte), (1, []))
        modell = os.path.join(self.ordner, "phonon", "modell")
        self.assertEqual(self.befehle[0], [self.dateien["python"], "-I", phonon_mod.WORKER, modell,
                                           os.path.join(self.ordner, "phonon", "stimmen"), str(phonon_mod.FAEDEN)])

    def test_stimme_und_tempo_wirken_ohne_neustart(self):
        self.assertEqual(self.phonon("Eins."), "anton|0|Eins.")
        self.einstellen(phonon_stimme="jette", tempo=1.5)
        self.assertEqual(self.phonon("Zwei."), "jette|-0.53|Zwei.")
        self.einstellen(tempo=1.0)
        self.assertEqual(self.phonon("Drei."), "jette|0|Drei.")
        self.assertEqual(len(self.befehle), 1)

    def test_gewaehlte_stimme_phonon_ohne_ersatz_und_fuellsaetze(self):
        self.einstellen(ersatz_an=False, stimme="phonon", fuellsaetze_an=True)
        self.assertIn("anton|0|Frei.", self.sprich("Frei.", ersatz=None)[1])
        s, r, t = self.roh("POST", "/api/stimme", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=b'{"fuellsatz": "start", "nr": 0}')
        self.assertEqual(s, 200, t)
        self.assertIn("anton|0|Moment", t)

    def test_browser_und_aus_bleiben(self):
        self.einstellen(ersatz_an=False)
        self.assertEqual(self.sprich("x")[0], 409)
        self.einstellen(ersatz_an=True, stimme="aus")
        self.assertEqual(self.sprich("x")[0], 409)
        self.assertEqual(self.befehle, [])

    def test_elevenlabs_weicht_im_ersatzweg_auf_phonon_aus(self):
        self.einstellen(stimme="elevenlabs")
        self.assertIn("anton|0|Hallo.", self.sprich("Hallo.")[1])

    def test_nichts_zum_vorlesen(self):
        self.assertEqual(self.sprich("```nur code```")[0], 400)
        self.assertEqual((self.befehle, self.piper_texte), ([], []))


class Rueckfall(Basis):
    def test_piper_gewaehlt_bleibt_piper(self):
        self.einstellen(stimme="piper")
        self.assertEqual(self.sprich("Hallo."), (200, "piper"))
        self.assertEqual(self.sprich("Hallo.", ersatz=None), (200, "piper"))
        self.assertEqual(self.befehle, [])

    def test_phonon_fehlt_piper_spricht(self):
        for fehlt in ("python", "model.q8.gguf", "anton"):
            os.remove(self.dateien[fehlt])
            self.einstellen(stimme="phonon")
            self.assertEqual(self.sprich("Hallo.", ersatz=None), (200, "piper"), fehlt)
            self.assertIn("Phonon", self.stimme.phonon.grund(self.app.einstellungen.alle()))
            self.schreiben(self.dateien[fehlt], b"x")
        self.assertEqual(self.befehle, [])

    def test_andere_sprache_piper(self):
        self.einstellen(sprache="en-US")
        self.assertEqual(self.sprich("Hello."), (200, "piper"))
        self.assertEqual(self.befehle, [])

    def test_beide_fehlen(self):
        os.remove(self.dateien["model.q8.gguf"])
        self.einstellen(piper_pfad="")
        s, t = self.sprich("Hallo.")
        self.assertEqual(s, 409)
        self.assertIn("model.q8.gguf", t)
        self.assertIn("Piper", t)
        j = self.get("/api/hoeren")[2]
        self.assertFalse(j["stimme"])
        self.assertIn("Phonon", j["grund"])

    def test_fehler_bei_einem_satz_prozess_bleibt(self):
        self.assertEqual(self.sprich("Ein Fehler."), (200, "piper"))
        self.assertIn("Danach.", self.sprich("Danach.")[1])
        self.assertEqual(len(self.befehle), 1)

    def test_absturz_piper_und_naechster_satz_neuer_prozess(self):
        self.assertEqual(self.sprich("Absturz."), (200, "piper"))
        self.assertFalse(self.stimme.phonon.laeuft())
        self.assertIn("Wieder da.", self.sprich("Wieder da.")[1])
        self.assertEqual(len(self.befehle), 2)

    def test_haenger_wird_beendet(self):
        self.sprich("Warm.")
        with mock.patch.object(phonon_mod, "SPRECH_ZEIT", 0.5):
            t = time.monotonic()
            self.assertEqual(self.sprich("Haenger."), (200, "piper"))
        self.assertLess(time.monotonic() - t, 8)
        self.assertIsNotNone(self.prozesse[0].poll())

    def test_modell_kaputt(self):
        self.schreiben(self.dateien["model.q8.gguf"], b"kaputt")
        self.assertEqual(self.sprich("Hallo."), (200, "piper"))
        self.assertFalse(self.stimme.phonon.laeuft())
        self.einstellen(piper_pfad="")
        s, t = self.sprich("Hallo.")
        self.assertEqual(s, 502)
        self.assertIn("broken model", t)


class Prozess(Basis):
    def test_ruhe_beendet_den_prozess_ordentlich(self):
        self.sprich("Hallo.")
        self.stimme.phonon.ruhe_pruefen(3600)
        self.assertTrue(self.stimme.phonon.laeuft(), "used a moment ago")
        self.stimme.phonon._zuletzt -= phonon_mod.RUHE + 1
        self.stimme.phonon.ruhe_pruefen(phonon_mod.RUHE)
        self.assertFalse(self.stimme.phonon.laeuft())
        self.assertEqual(self.prozesse[0].returncode, 0, "it ends by itself when its input closes")

    def test_mikrofon_start_laedt_phonon_vorab(self):
        with mock.patch.object(self.app.dienste["hoeren"], "starten", lambda s: 1):
            self.assertEqual(self.post("/api/hoeren/start", {})[0], 200)
        for _ in range(100):
            if self.stimme.phonon.laeuft():
                break
            time.sleep(0.05)
        self.assertTrue(self.stimme.phonon.laeuft())

    def test_selbsttest_und_datenschutz_nennen_die_stimme(self):
        h = self.app.dienste["hoeren"]
        with mock.patch.object(h, "erkennen", lambda s, wav: "verstanden"):
            self.assertIn("Phonon ", self.post("/api/hoeren/testen", {})[2]["text"])
            zeilen = {z["bereich"]: z for z in self.get("/api/datenschutz/uebersicht")[2]["zeilen"]}
            self.assertEqual((zeilen["Sprachausgabe"]["text"], zeilen["Sprachausgabe"]["raus"]),
                             ("Phonon spricht auf deinem PC.", False))
            os.remove(self.dateien["config.json"])
            text = self.post("/api/hoeren/testen", {})[2]["text"]
        self.assertIn("Piper ", text)
        self.assertIn("config.json", text, "says why Phonon does not speak")

    def test_stand_mit_phonon_allein(self):
        self.einstellen(piper_pfad="")
        self.assertTrue(self.get("/api/hoeren")[2]["stimme"])

    def test_einstellungen_in_klarem_deutsch(self):
        optionen = self.app.einstellungen.optionen
        self.assertEqual(optionen["phonon_stimme"].standard, "anton")
        self.assertEqual(optionen["phonon_stimme"].namen, {"anton": "Anton (männlich)", "jette": "Jette (weiblich)"})
        self.assertEqual(optionen["stimme"].namen["phonon"], "Phonon (lokal)")


class Werte(unittest.TestCase):
    def test_tempo(self):
        faelle = {1.0: 0.0, None: 0.0, 1.5: -0.53, 2.0: -0.6, 9: -0.6, 0.75: 0.37, 0.5: 0.9}
        for tempo, delta in faelle.items():
            self.assertEqual(phonon_mod.tempo_delta(tempo), delta, tempo)

    def test_worker_liegt_im_programm(self):
        self.assertTrue(phonon_mod.WORKER.startswith(WURZEL))
        self.assertTrue(os.path.isfile(phonon_mod.WORKER))
        self.assertTrue(callable(hoeren_mod.an_jarvis_binden))


if __name__ == "__main__":
    unittest.main()
