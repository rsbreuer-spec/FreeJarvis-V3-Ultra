# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul hoeren: the offline fallback voice ("Ersatz-Stimme"), speech recognition with Whisper on this PC.
Reading out is the local voice of module stimme (Phonon, else Piper).

Gemini Live (plugin geminilive) stays the primary voice. When it is not available, the classic voice path of the browser
records one utterance at a time and sends it here; whisper-server (whisper.cpp) turns it into text. It runs on the CPU;
with a CUDA build of whisper-server set in hoeren_gpu_programm it runs on the graphics card instead, but only if enough
graphics memory is free next to the local language model, and it falls back to the CPU build if the GPU start fails.

whisper-server is started only when it is needed and ended after some idle minutes, so it costs no memory while Live
works. On Windows it is tied to the Jarvis process and ends with it, however Jarvis is stopped. Audio never leaves the
PC and is not stored.
"""
import array
import atexit
import base64
import binascii
import ctypes
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
import wave

from jarvis.kern import protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler
from jarvis.module.stimme import nur_browser, standard_pfad

NAME = "hoeren"
TITEL = "Ersatz-Stimme"
G = "stimme"
OPTIONEN = [
    Option("ersatz_an", "bool", True, G, "Ersatz-Stimme (offline)",
           "Wenn Gemini Live nicht läuft: Jarvis erkennt deine Sprache mit Whisper und spricht mit Phonon (ersatzweise "
           "Piper), beides auf dem Prozessor dieses PCs. Aus: Spracherkennung und Stimme des Browsers. Wirkt nach dem "
           "Neuladen der Seite."),
    Option("ersatz_stimme_lokal", "bool", True, G, "Ersatz-Stimme statt Browser-Stimme",
           "An: Ist die Ersatz-Stimme an und als Stimme „Browser“ gewählt, liest Phonon bzw. Piper vor. Aus: wirklich "
           "die Stimme des Browsers; die Spracherkennung bleibt wie eingestellt. Wirkt nach dem Neuladen der Seite."),
    Option("ersatz_testen", "bool", False, G, "Ersatz-Stimme jetzt testen",
           "Der Mikrofon-Knopf nimmt den lokalen Weg, auch wenn Gemini Live gehen würde. Nach dem Test wieder "
           "ausschalten. Wirkt nach dem Neuladen der Seite."),
    Option("ersatz_erkennung", "wahl", "whisper", G, "Spracherkennung der Ersatz-Stimme",
           "Whisper läuft auf diesem PC. Die Erkennung des Browsers schickt den Ton an Google bzw. Microsoft.",
           wahl=["whisper", "browser"], namen={"whisper": "Whisper (lokal)", "browser": "Browser (online)"}),
    Option("hoeren_programm", "text", standard_pfad("whisper", "whisper-server.exe"), G, "Whisper-Programm",
           "Voller Pfad zu whisper-server.exe (whisper.cpp, Variante für den Prozessor).", max_laenge=400),
    Option("hoeren_gpu_programm", "text", "", G, "Whisper-Programm für die Grafikkarte",
           "Leer: Whisper läuft auf dem Prozessor. Sonst voller Pfad zu whisper-server.exe der CUDA-Fassung: Jarvis "
           "nimmt die Grafikkarte, wenn genug Grafikspeicher frei ist, sonst das Programm für den Prozessor.",
           max_laenge=400),
    Option("hoeren_modell", "text", standard_pfad("models", "ggml-small.bin"), G, "Whisper-Modell",
           "Voller Pfad zur Modelldatei ggml-*.bin. „small“ ist auf dem Prozessor der beste Kompromiss.", max_laenge=400),
    Option("hoeren_woerter", "text", "", G, "Eigene Wörter",
           "Namen und Orte, die oft falsch verstanden werden, mit Komma getrennt.", max_laenge=300),
    Option("hoeren_ruhe", "int", 5, G, "Whisper beenden nach (Minuten ohne Sprache)", minimum=1, maximum=120),
]

PROGRAMME = ("whisper-server", "whisper-server.exe")
MAX_AUDIO = 3_000_000           # bytes of WAV: 60 s at up to 24 kHz mono (the page records at 16 kHz)
MIN_SEKUNDEN, MAX_SEKUNDEN = 0.2, 60.0
STILL = 60                      # average level (of 32767) below which a clip holds no speech
KURZ = 14.0                     # up to this length Whisper only looks at the first 15 s: twice as fast
START_ZEIT = 60
ERKENNEN_ZEIT = 60
FAEDEN = max(1, min(8, os.cpu_count() or 4))
GPU_FREI_MB = 1200              # whisper large-v3-turbo q5_0 takes about 0.9-1.3 GB of graphics memory
TESTSATZ = "Das ist ein Test der Ersatzstimme. Wie wird das Wetter morgen?"
# Whisper describes noise ("[Musik]", "*Klopfen*") and invents subtitle credits on silence
GERAEUSCH = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+")
ERFUNDEN = re.compile(r"^(untertitel\w*\b.*|.*amara\.org.*|vielen dank fürs zuschauen\W*|copyright\b.*)$", re.I)


# ---------------------------------------------------------------------------- process (tests replace these)
def prozess_starten(befehl):
    return subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=os.path.dirname(befehl[0]) or None,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


_JOBS = []                      # job handles stay open as long as Jarvis lives


def an_jarvis_binden(prozess):
    """Windows: the child ends when this process ends, even if it is killed (otherwise 600 MB stay behind)."""
    if sys.platform != "win32" or not hasattr(prozess, "_handle"):
        return
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("processes", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    job = k32.CreateJobObjectW(None, None)
    info = Extended()
    info.basic.flags = 0x2000                                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (job and k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and k32.AssignProcessToJobObject(job, int(prozess._handle))):
        _JOBS.append(job)
    else:
        protokoll.fehler("Whisper ließ sich nicht an Jarvis binden (Windows-Fehler %d)." % ctypes.get_last_error())


def gpu_frei_mb():
    """Free graphics memory in MB (NVIDIA), None if unknown."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(r.stdout.split()[0]) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def lauscht(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.2).close()
        return True
    except OSError:
        return False


def whisper_anfragen(port, wav, felder):
    """POST /inference of the local whisper-server (multipart form). Returns the recognised text."""
    grenze = uuid.uuid4().hex
    teile = [('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (grenze, k, v)).encode("utf-8")
             for k, v in felder.items()]
    teile.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                  "Content-Type: audio/wav\r\n\r\n" % grenze).encode("utf-8"))
    koerper = b"".join(teile) + wav + ("\r\n--%s--\r\n" % grenze).encode("ascii")
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=ERKENNEN_ZEIT)
    try:
        c.request("POST", "/inference", body=koerper,
                  headers={"Content-Type": "multipart/form-data; boundary=" + grenze})
        r = c.getresponse()
        roh = r.read(200_000)
        if r.status != 200:
            raise ValueError("HTTP %d" % r.status)
        return str(json.loads(roh.decode("utf-8", "replace"))["text"])
    finally:
        c.close()


# ---------------------------------------------------------------------------- audio and text
def audio_pruefen(wav):
    """16 bit mono WAV of sensible length. Returns (seconds, loudness)."""
    try:
        with wave.open(io.BytesIO(wav)) as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or not 8000 <= w.getframerate() <= 48000:
                raise JarvisFehler(400, "Erwartet wird eine WAV-Datei: mono, 16 Bit.")
            rate = w.getframerate()
            daten = w.readframes(int(rate * (MAX_SEKUNDEN + 1)))
    except (wave.Error, EOFError, ValueError):
        raise JarvisFehler(400, "Die Aufnahme ist keine gültige WAV-Datei.")
    werte = array.array("h", daten[:len(daten) // 2 * 2])
    if sys.byteorder == "big":
        werte.byteswap()
    sekunden = len(werte) / float(rate)
    if not MIN_SEKUNDEN <= sekunden <= MAX_SEKUNDEN:
        raise JarvisFehler(400, "Die Aufnahme ist zu kurz oder zu lang (%.1f s)." % sekunden)
    return sekunden, sum(map(abs, werte)) / max(1, len(werte))


def bereinigen(text):
    # whisper-server puts one segment per line; a line break inside a word has no space ("Eis\nwürfel")
    text = GERAEUSCH.sub(" ", str(text or "").replace("\r", "").replace("\n", ""))
    text = re.sub(r"\s+", " ", text).strip().strip('"').strip()
    if ERFUNDEN.match(text) or not re.search(r"\w", text):
        return ""
    return text


# ---------------------------------------------------------------------------- service
class Hoeren(object):
    def __init__(self, app):
        self.app = app
        self._sperre = threading.RLock()        # one recognition at a time; never stop the server in the middle of one
        self._prozess = None
        self._port = 0
        self._befehl = None
        self._wecker = None
        self._zuletzt = 0.0
        self._gpu_kaputt = ""                   # GPU build that failed to start: CPU until the setting changes
        self._gpu_wahl = ""                     # hoeren_gpu_programm when the running process was chosen

    def grund(self, s):
        """Why the local recognition cannot run, or "" if it can."""
        prog, modell = (s.get("hoeren_programm") or "").strip(), (s.get("hoeren_modell") or "").strip()
        if os.path.basename(prog).lower() not in PROGRAMME or not os.path.isfile(prog):
            return "Whisper: Programm nicht gefunden. In den Einstellungen den Pfad zu whisper-server.exe eintragen."
        if not modell.lower().endswith(".bin") or not os.path.isfile(modell):
            return "Whisper: Modell nicht gefunden (ggml-*.bin)."
        return ""

    def laeuft(self):
        p = self._prozess
        return bool(p and p.poll() is None)

    def starten(self, s):
        """Starts whisper-server unless it already runs with the same settings. Returns its port."""
        with self._sperre:
            grund = self.grund(s)
            if grund:
                raise JarvisFehler(409, grund)
            modell = ["-m", s["hoeren_modell"].strip()]
            rest = ["-t", str(FAEDEN), "-l", (s.get("sprache") or "de-DE")[:2], "--host", "127.0.0.1"]
            cpu = [s["hoeren_programm"].strip()] + modell + ["-ng"] + rest
            gpu_prog = (s.get("hoeren_gpu_programm") or "").strip()
            gpu = [gpu_prog] + modell + rest if gpu_prog else None
            if self.laeuft() and self._befehl in (cpu, gpu) and self._gpu_wahl == gpu_prog:
                self._ruhe_stellen(s)
                return self._port
            self.stoppen()
            self._gpu_wahl = gpu_prog
            if gpu and self._gpu_kaputt != gpu_prog and os.path.basename(gpu_prog).lower() in PROGRAMME \
                    and os.path.isfile(gpu_prog):
                frei = gpu_frei_mb()
                if frei is None or frei >= GPU_FREI_MB:
                    try:
                        return self._prozess_hoch(s, gpu)
                    except JarvisFehler as e:
                        self._gpu_kaputt = gpu_prog
                        protokoll.fehler("Whisper auf der Grafikkarte: %s Weiter auf dem Prozessor." % e)
                else:
                    protokoll.fehler("Whisper: nur %d MB Grafikspeicher frei, läuft auf dem Prozessor." % frei)
            return self._prozess_hoch(s, cpu)

    def _prozess_hoch(self, s, befehl):
        port = freier_port()
        try:
            prozess = prozess_starten(befehl + ["--port", str(port)])
        except OSError as e:
            raise JarvisFehler(502, "Whisper ließ sich nicht starten: %s" % e)
        self._prozess, self._port, self._befehl = prozess, port, befehl
        an_jarvis_binden(prozess)
        ende = time.monotonic() + START_ZEIT
        while not lauscht(port):
            if prozess.poll() is not None or time.monotonic() > ende:
                self.stoppen()
                raise JarvisFehler(502, "Whisper ist nicht gestartet (Programm und Modell prüfen).")
            time.sleep(0.05)
        self._ruhe_stellen(s)
        return port

    def stoppen(self):
        with self._sperre:
            if self._wecker:
                self._wecker.cancel()
                self._wecker = None
            p, self._prozess = self._prozess, None
            if p and p.poll() is None:
                try:
                    p.kill()
                    p.wait(10)
                except (OSError, subprocess.TimeoutExpired):
                    protokoll.fehler("Whisper ließ sich nicht beenden.")

    def _ruhe_stellen(self, s):
        self._zuletzt = time.monotonic()
        if self._wecker:
            self._wecker.cancel()
        dauer = 60.0 * int(s.get("hoeren_ruhe") or 5)
        self._wecker = threading.Timer(dauer, self.ruhe_pruefen, (dauer,))
        self._wecker.daemon = True
        self._wecker.start()

    def ruhe_pruefen(self, dauer):
        with self._sperre:                      # waits for a running recognition
            if time.monotonic() - self._zuletzt >= dauer - 1:
                self.stoppen()

    def erkennen(self, s, wav):
        """Text of one utterance, "" if there is no speech in it."""
        sekunden, pegel = audio_pruefen(wav)
        if pegel < STILL:
            return ""
        name = (s.get("name") or "").strip()
        wort = (s.get("weckwort") or "").strip()
        woerter = [w for w in (name, wort if wort != name else "", (s.get("hoeren_woerter") or "").strip()) if w]
        felder = {"response_format": "json", "language": (s.get("sprache") or "de-DE")[:2]}
        if woerter:
            felder["prompt"] = ", ".join(woerter) + "."
        if sekunden <= KURZ:
            felder["audio_ctx"] = "768"
        with self._sperre:
            for versuch in (1, 2):
                port = self.starten(s)
                try:
                    text = whisper_anfragen(port, wav, felder)
                    break
                except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
                    if self._befehl and "-ng" not in self._befehl:
                        self._gpu_kaputt = self._befehl[0]  # the GPU build broke down: retry on the CPU
                    self.stoppen()                      # a fresh process once, then give up
                    if versuch == 2:
                        raise JarvisFehler(502, "Whisper hat nicht geantwortet: %s" % str(e)[:120])
            self._ruhe_stellen(s)
        return bereinigen(text)


def einrichten(app):
    h = Hoeren(app)
    app.dienste["hoeren"] = h
    atexit.register(h.stoppen)
    vorbelegen(app)

    def stand(a):
        s = app.einstellungen.alle()
        an = bool(s.get("ersatz_an"))
        stimme = app.dienste.get("stimme")
        grund_h = h.grund(s)
        grund_s = stimme.lokal_grund(s) if stimme else "Modul stimme fehlt."
        return {"ok": True, "an": an, "testen": an and bool(s.get("ersatz_testen")),
                "erkennung": an and s.get("ersatz_erkennung") == "whisper" and not grund_h,
                "stimme": an and s.get("stimme") != "aus" and not nur_browser(s) and not grund_s,
                "grund": " ".join(g for g in (grund_h, grund_s) if g) if an else "", "laeuft": h.laeuft()}

    def an_sein(s):
        if not s.get("ersatz_an") or s.get("ersatz_erkennung") != "whisper":
            raise JarvisFehler(409, "Die lokale Spracherkennung ist ausgeschaltet (Einstellungen → Stimme).")

    def starten(a):
        s = app.einstellungen.alle()
        an_sein(s)
        h.starten(s)
        stimme = app.dienste.get("stimme")
        if stimme and s.get("stimme") not in ("aus", "elevenlabs") and not nur_browser(s) \
                and stimme.lokal_name(s) == "phonon" and not stimme.phonon.laeuft():
            # Phonon loads while you are still speaking
            threading.Thread(target=stimme.phonon.vorwaermen, args=(s,), daemon=True).start()
        return {"ok": True}

    def erkennen(a):
        s = app.einstellungen.alle()
        an_sein(s)
        roh = a.daten.get("audio")
        if not isinstance(roh, str) or len(roh) > MAX_AUDIO * 4 // 3 + 4:
            raise JarvisFehler(400, "Aufnahme fehlt oder ist zu groß.")
        try:
            wav = base64.b64decode(roh, validate=True)
        except (binascii.Error, ValueError):
            raise JarvisFehler(400, "Aufnahme ist nicht lesbar.")
        t = time.monotonic()
        text = h.erkennen(s, wav)
        return {"ok": True, "text": text, "sekunden": round(time.monotonic() - t, 2)}

    def testen(a):
        """Self test without a microphone: the local voice speaks a sentence, Whisper writes it down again."""
        s = app.einstellungen.alle()
        stimme = app.dienste["stimme"]
        art = stimme.lokal_name(s)
        t0 = time.monotonic()
        wav = stimme.lokal(s, TESTSATZ, art)
        t1 = time.monotonic()
        text = h.erkennen(s, wav)
        t2 = time.monotonic()
        name = "Phonon" if art == "phonon" else "Piper"
        if art == "phonon" and not stimme.phonon.laeuft():
            name = "Piper (Phonon ist ausgefallen, siehe Protokoll)"
        hinweis = ""
        if art == "piper" and s.get("stimme") != "piper":
            hinweis = " " + stimme.phonon.grund(s)
        return {"ok": True, "gehoert": text,
                "text": "Ersatz-Stimme bereit. %s %.1f s, Whisper %.1f s, verstanden: „%s“%s"
                        % (name, t1 - t0, t2 - t1, text, hinweis)}

    app.route("GET", "/api/hoeren", stand)
    app.route("POST", "/api/hoeren", erkennen, max_koerper=MAX_AUDIO * 4 // 3 + 1000)
    app.route("POST", "/api/hoeren/start", starten)
    app.route("POST", "/api/hoeren/testen", testen)


def vorbelegen(app):
    """Settings files written before this module (or before the files were copied) hold empty paths: fill them in."""
    ordner = {"piper_pfad": ("piper", "piper.exe"), "piper_stimme": ("piper", "de_DE-thorsten-high.onnx"),
              "hoeren_programm": ("whisper", "whisper-server.exe"), "hoeren_modell": ("models", "ggml-small.bin")}
    neu = {}
    for schluessel, teile in ordner.items():
        pfad = standard_pfad(*teile)
        if pfad and schluessel in app.einstellungen.optionen and not app.einstellungen.wert(schluessel):
            neu[schluessel] = pfad
    if neu:
        app.einstellungen.aendern(neu)
