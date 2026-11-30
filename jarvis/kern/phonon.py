# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The local voice Phonon (package ptts of gradium-ai/xn-ptts, German model gradium/phonon-40m-de, CC BY-NC 4.0).

CPU only: the graphics card belongs to the local language model. One worker process (phonon_worker.py, run with the
Python of its own venv) keeps the model in memory; it is started for the first sentence and ended after RUHE seconds
without one. Text and audio go through its stdin/stdout, nothing listens on a port and nothing leaves the PC.

Expected in <voice folder>\\phonon (not configurable on purpose: no setting decides which program is started):
    venv\\      Python with the package ptts
    modell\\    config.json, tokenizer.json, model.q8.gguf
    stimmen\\   anton.safetensors, jette.safetensors
"""
import json
import math
import os
import subprocess
import threading
import time

from jarvis.kern import protokoll
from jarvis.kern.http import JarvisFehler

MODELL_DATEIEN = ("config.json", "tokenizer.json", "model.q8.gguf")
STIMMEN = ("anton", "jette")                    # male (default), female
FAEDEN = max(1, min(4, os.cpu_count() or 4))    # more is a bit faster but costs memory
RUHE = 600                                      # seconds without a sentence until the worker ends
START_ZEIT = 60
SPRECH_ZEIT = 30
MAX_WAV = 20_000_000
WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phonon_worker.py")


# ---------------------------------------------------------------------------- process (tests replace these)
def prozess_starten(befehl):
    return subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=dict(os.environ, HF_HUB_OFFLINE="1"),       # never downloads anything
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def an_jarvis_binden(prozess):
    from jarvis.module import hoeren            # imported here: hoeren builds on the module that uses this one
    hoeren.an_jarvis_binden(prozess)


def tempo_delta(tempo):
    """Setting "Tempo" (0.5 to 2, 1 = normal) as the model's duration_delta (negative = faster)."""
    tempo = max(0.5, min(2.0, float(tempo or 1.0)))
    return round(max(-0.6, min(0.9, -0.9 * math.log2(tempo))), 2) or 0.0


class Phonon(object):
    def __init__(self, stimmen_ordner):
        """stimmen_ordner: function returning the folder of the local speech programs ("" = none)."""
        self._ordner = stimmen_ordner
        self._sperre = threading.RLock()        # one sentence at a time; never stop the worker in the middle of one
        self._prozess = None
        self._wecker = None
        self._zuletzt = 0.0

    def pfade(self):
        basis = os.path.join(self._ordner(), "phonon")
        python = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
        return os.path.join(basis, "venv", *python), os.path.join(basis, "modell"), os.path.join(basis, "stimmen")

    def grund(self, s):
        """Why Phonon cannot speak, or "" if it can."""
        if not (s.get("sprache") or "de-DE").startswith("de"):
            return "Phonon spricht nur Deutsch."
        if not self._ordner():
            return "Phonon: nicht eingerichtet."
        python, modell, stimmen = self.pfade()
        if not os.path.isfile(python):
            return "Phonon: Programm nicht gefunden (%s)." % python
        fehlt = [n for n in MODELL_DATEIEN if not os.path.isfile(os.path.join(modell, n))]
        if fehlt:
            return "Phonon: Modelldateien fehlen in %s: %s." % (modell, ", ".join(fehlt))
        stimme = self._stimme(s)
        if not os.path.isfile(os.path.join(stimmen, stimme + ".safetensors")):
            return "Phonon: Stimmdatei %s.safetensors fehlt in %s." % (stimme, stimmen)
        return ""

    @staticmethod
    def _stimme(s):
        return s.get("phonon_stimme") if s.get("phonon_stimme") in STIMMEN else STIMMEN[0]

    def laeuft(self):
        p = self._prozess
        return bool(p and p.poll() is None)

    def sprechen(self, s, text):
        """WAV data of one text that is already speakable."""
        grund = self.grund(s)
        if grund:
            raise JarvisFehler(409, grund)
        anfrage = {"text": text, "voice": self._stimme(s), "delta": tempo_delta(s.get("tempo"))}
        with self._sperre:
            if not self.laeuft():
                self._starten()
            p = self._prozess
            try:
                antwort = self._antwort(p, SPRECH_ZEIT, json.dumps(anfrage).encode("utf-8") + b"\n")
                if not antwort.get("ok"):
                    self._ruhe_stellen()
                    raise JarvisFehler(502, "Phonon konnte nicht sprechen: %s" % antwort.get("error"))
                laenge = int(antwort["bytes"])
                if not 0 < laenge <= MAX_WAV:
                    raise ValueError("Länge %d" % laenge)
                audio = self._lesen(p, laenge)
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.stoppen()                              # a fresh worker for the next sentence
                raise JarvisFehler(502, "Phonon hat nicht geantwortet: %s" % str(e)[:120])
            self._ruhe_stellen()
        return audio

    def vorwaermen(self, s):
        """Loads the model before the first sentence is needed. Failures show up with that sentence."""
        try:
            self.sprechen(s, "Ja.")
        except JarvisFehler as e:
            protokoll.fehler(str(e))

    def _starten(self):
        self.stoppen()
        python, modell, stimmen = self.pfade()
        try:
            p = prozess_starten([python, "-I", WORKER, modell, stimmen, str(FAEDEN)])
        except OSError as e:
            raise JarvisFehler(502, "Phonon ließ sich nicht starten: %s" % e)
        self._prozess = p
        an_jarvis_binden(p)
        try:
            antwort = self._antwort(p, START_ZEIT)
        except (OSError, ValueError) as e:
            antwort = {"ok": False, "error": str(e)[:120]}
        if not antwort.get("ok"):
            self.stoppen()
            raise JarvisFehler(502, "Phonon ist nicht gestartet: %s" % antwort.get("error"))

    @staticmethod
    def _antwort(p, zeit, anfrage=None):
        """Sends a request (if any) and reads the next answer line. A worker that hangs is ended after `zeit`."""
        wecker = threading.Timer(zeit, p.kill)
        wecker.daemon = True
        wecker.start()
        try:
            if anfrage:
                p.stdin.write(anfrage)
                p.stdin.flush()
            zeile = p.stdout.readline(4000)
        finally:
            wecker.cancel()
        antwort = json.loads(zeile.decode("utf-8", "replace")) if zeile.endswith(b"\n") else None
        if not isinstance(antwort, dict):
            raise ValueError("keine Antwort")
        return antwort

    @staticmethod
    def _lesen(p, laenge):
        wecker = threading.Timer(SPRECH_ZEIT, p.kill)
        wecker.daemon = True
        wecker.start()
        try:
            daten = p.stdout.read(laenge)
        finally:
            wecker.cancel()
        if len(daten) != laenge:
            raise ValueError("Ton unvollständig")
        return daten

    def stoppen(self):
        with self._sperre:
            if self._wecker:
                self._wecker.cancel()
                self._wecker = None
            p, self._prozess = self._prozess, None
            if not p:
                return
            try:
                p.stdin.close()                     # the worker ends by itself ...
                p.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    p.kill()                        # ... or is ended
                    p.wait(10)
                except (OSError, subprocess.TimeoutExpired):
                    protokoll.fehler("Phonon ließ sich nicht beenden.")
            try:
                p.stdout.close()
            except OSError:
                pass

    def _ruhe_stellen(self):
        self._zuletzt = time.monotonic()
        if self._wecker:
            self._wecker.cancel()
        self._wecker = threading.Timer(RUHE, self.ruhe_pruefen, (RUHE,))
        self._wecker.daemon = True
        self._wecker.start()

    def ruhe_pruefen(self, dauer):
        with self._sperre:                          # waits for a running sentence
            if time.monotonic() - self._zuletzt >= dauer - 1:
                self.stoppen()
