"""Wake word and hanging up of Gemini Live: settings, vendored files, and the browser side (run with node)."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest

from helfer import WURZEL

from jarvis.kern import plugins as plugins_mod
from jarvis.kern.http import DATEITYPEN
from test_geminilive import _modul

VENDOR = os.path.join(WURZEL, "plugins", "geminilive", "web", "vendor")
NODE = shutil.which("node")


class Vendor(unittest.TestCase):
    """Third-party files must not change unnoticed, and their licences stay next to them."""

    def test_pruefsummen_vollstaendig(self):
        with open(os.path.join(VENDOR, "PRUEFSUMMEN.txt"), encoding="utf-8") as f:
            soll = {name.strip(): summe for summe, name in (z.split(None, 1) for z in f.read().splitlines() if z.strip())}
        ist = {}
        for root, _, files in os.walk(VENDOR):
            for n in files:
                rel = os.path.relpath(os.path.join(root, n), VENDOR).replace("\\", "/")
                if rel not in ("PRUEFSUMMEN.txt", "README.md"):
                    with open(os.path.join(root, n), "rb") as f:
                        ist[rel] = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(ist, soll)
        for name in ("openwakeword/hey_jarvis_v0.1.onnx", "openwakeword/melspectrogram.onnx",
                     "openwakeword/embedding_model.onnx", "onnxruntime/ort-wasm-simd-threaded.wasm",
                     "openwakeword/LIZENZ-modelle-CC-BY-NC-SA-4.0.txt",
                     "openwakeword/LIZENZ-openwakeword-code-Apache-2.0.txt", "onnxruntime/LIZENZ-onnxruntime-MIT.txt"):
            self.assertIn(name, soll)

    def test_git_laesst_die_bytes(self):
        with open(os.path.join(WURZEL, ".gitattributes"), encoding="utf-8") as f:
            self.assertIn("plugins/geminilive/web/vendor/** -text", f.read())

    def test_dateiarten_erlaubt(self):
        """Every vendored file can be served and installed with the plugin."""
        for root, _, files in os.walk(VENDOR):
            for n in files:
                if n == "README.md":
                    continue                                    # for people, the browser never asks for it
                endung = os.path.splitext(n)[1].lower()
                for liste in (plugins_mod.ERLAUBT, plugins_mod.WEB_ENDUNGEN, DATEITYPEN):
                    self.assertIn(endung, liste, n)
        for verboten in (".exe", ".bat", ".ps1", ".dll"):
            self.assertNotIn(verboten, plugins_mod.ERLAUBT)

    def test_nichts_von_aussen(self):
        for name in ("weckwort.js", "weckwort-worker.js", "weckwort-pipeline.js", "weckwort-mikro.js", "auflegen.js",
                     "weckwort-log.js", "weckwort-verifier.js", "weckwort-lernen.js"):
            with open(os.path.join(VENDOR, "..", name), encoding="utf-8") as f:
                js = f.read()
            for verboten in ("http://", "https://", "wss://", "WebSocket", "sendBeacon"):
                self.assertNotIn(verboten, js, name)


class Optionen(unittest.TestCase):
    def setUp(self):
        self.m = _modul()
        self.optionen = {o.schluessel: o for o in self.m.OPTIONEN}

    def standard(self, **werte):
        s = {k: o.standard for k, o in self.optionen.items()}
        s.update(werte)
        return s

    def test_standardwerte(self):
        s = self.standard()
        self.assertEqual(self.m.weckwort(s), {"an": True, "schwelle": 0.5, "nur_anwesend": False})
        a = self.m.auflegen(s)
        self.assertEqual(a["stille"], 30)
        self.assertIn("danke das war's", a["saetze"])
        self.assertIn("tschüss Jarvis", a["saetze"])
        self.assertTrue(all(len(x.split()) >= 2 for x in a["saetze"]), "one word alone would hang up too easily")

    def test_nachhoeren_und_sprechpause(self):
        s = self.standard(gespraech_folge_sekunden=8, sprechpause_ms=1500)
        self.assertEqual(self.m.auflegen(s)["nachhoeren"], 20, "a conversation (the default): the plugin's 20 s")
        self.assertEqual(self.m.auflegen(self.standard(geminilive_nachhoeren=0))["nachhoeren"], 0)
        self.assertEqual(self.m.auflegen(self.standard(geminilive_nachhoeren=None))["nachhoeren"], 20)
        mund = dict(geminilive_selbst_denken=False)
        self.assertEqual(self.m.auflegen(self.standard(gespraech_folge_sekunden=8, **mund))["nachhoeren"], 8)
        self.assertEqual(self.m.auflegen(self.standard(gespraech_folge_sekunden=0, **mund))["nachhoeren"], 0)
        self.assertEqual(self.m.auflegen(self.standard(**mund))["nachhoeren"], 8, "without the voice module: its default")
        self.assertEqual(self.m.pause_ms(s), 1500)
        self.assertEqual(self.m.pause_ms(s, fragerunde=True), 2500, "a question round allows a longer pause")
        self.assertEqual(self.m.pause_ms(self.standard(sprechpause_ms=99999), True), 5000)
        self.assertEqual(self.m.pause_ms(self.standard(sprechpause_ms="x")), 1500)
        js = open(os.path.join(WURZEL, "plugins", "geminilive", "web", "live-kern.js"), encoding="utf-8").read()
        self.assertIn('endOfSpeechSensitivity: "END_SENSITIVITY_LOW"', js)
        self.assertIn("silenceDurationMs: r.pause_ms", js)

    def test_empfindlichkeit(self):
        self.assertEqual([self.m.schwelle(e) for e in (1, 5, 9)], [0.9, 0.5, 0.1])
        self.assertEqual((self.m.schwelle(-3), self.m.schwelle(99)), (0.9, 0.1))
        o = self.optionen["geminilive_empfindlichkeit"]
        for falsch in (0, 10, 2.5, "5"):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                o.pruefen(falsch)

    def test_stille(self):
        o = self.optionen["geminilive_stille_sekunden"]
        self.assertEqual(o.pruefen(0), 0)
        for falsch in (-1, 601):
            with self.assertRaises(ValueError):
                o.pruefen(falsch)
        self.assertEqual(self.m.auflegen(self.standard(geminilive_stille_sekunden=0))["stille"], 0)

    def test_abschiedssaetze_mit_semikolon(self):
        self.assertEqual(self.m.abschiedssaetze(" Danke, das war's ;; tschüss \n bis dann;"),
                         ["Danke, das war's", "tschüss", "bis dann"])
        self.assertEqual(self.m.abschiedssaetze(""), [])
        self.assertEqual(len(self.m.abschiedssaetze(";".join("a b%d" % i for i in range(99)))), 30)


def sprich(text, ziel):
    """16 kHz WAV with the Windows voice. False where there is none."""
    if os.name != "nt":
        return False
    skript = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono'); "
              "$s.SetOutputToWaveFile($env:JARVIS_WAV, $f); $s.Speak($env:JARVIS_TEXT); $s.Dispose()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", skript], capture_output=True,
                           timeout=60, env=dict(os.environ, JARVIS_WAV=ziel, JARVIS_TEXT=text))
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and os.path.isfile(ziel) and os.path.getsize(ziel) > 8000


@unittest.skipUnless(NODE, "node ist nicht installiert")
class ImBrowser(unittest.TestCase):
    def test_weckwort_und_auflegen(self):
        with tempfile.TemporaryDirectory(prefix="jarvis-test-weckwort-") as tmp:
            wav = os.path.join(tmp, "hey.wav")
            gesprochen = sprich("Hey Jarvis", wav)
            r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "weckwort.js")], capture_output=True, timeout=120,
                               env=dict(os.environ, JARVIS_WECKWORT_WAV=wav if gesprochen else ""))
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 17, ausgabe)
        if gesprochen:
            self.assertIn("heard: Hey Jarvis", ausgabe)
            self.assertIn("heard at once: ", ausgabe)

    def test_weckruf_bis_auflegen(self):
        """Tone, greeting, nothing lost while connecting, goodbye before hanging up (Google is never called)."""
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "weckruf.js")], capture_output=True, timeout=120)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 9, ausgabe)


if __name__ == "__main__":
    unittest.main()
