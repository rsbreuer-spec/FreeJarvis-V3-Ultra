# KI-Schalter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""One click between the local llama.cpp server (e.g. Bonsai) and a cloud model.

  Grafikkarte freigeben: stops the llama-server process (frees VRAM and RAM) and switches Jarvis to the cloud model.
  Lokal laden:          starts llama-server in the background and switches Jarvis back to it.

Only an executable named llama-server(.exe) is started or stopped, and only the one at the configured path.
"""
import json
import os
import shlex
import subprocess
import sys
import threading
import time

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, registrieren
from jarvis.kern import netz
from jarvis.kern.einstellungen import Option

NAME = "lokalki"
TITEL = "KI-Schalter"
G = "lokalki"
STANDARD_ARGS = ("-ngl 99 -fa on -c 32768 -np 1 -ctk q8_0 -ctv q8_0 --jinja -lm none --sleep-idle-seconds 600 "
                 "--spec-type draft-mtp --spec-draft-n-min 0 --spec-draft-n-max 3 --spec-draft-p-min 0")
OPTIONEN = [
    Option("lokalki_programm", "text", "", G, "llama-server-Programm",
           "Voller Pfad zu llama-server.exe (z. B. PrismML-Build).", max_laenge=400),
    Option("lokalki_modell", "text", "", G, "Modelldatei (.gguf)", "Voller Pfad zur GGUF-Datei.", max_laenge=400),
    Option("lokalki_name", "text", "bonsai-2.5-27b", G, "Modellname in Jarvis", max_laenge=80),
    Option("lokalki_port", "int", 8080, G, "Port", minimum=1024, maximum=65535),
    Option("lokalki_argumente", "text", STANDARD_ARGS, G, "Weitere Startoptionen",
           "-lm none: Modell nur in der Grafikkarte, nicht zusätzlich im Arbeitsspeicher. "
           "--sleep-idle-seconds 600: nach 10 Minuten ohne Frage gibt der Server die Grafikkarte von selbst frei.",
           max_laenge=1000),
    Option("lokalki_cloud_anbieter", "wahl", "gemini", G, "Cloud-KI beim Freigeben",
           wahl=["gemini", "openrouter", "claude", "openai"]),
    Option("lokalki_cloud_modell", "text", "", G, "Cloud-Modell beim Freigeben",
           "Leer = Jarvis wählt selbst. Beispiele: gemini-2.5-flash, google/gemini-2.5-flash (OpenRouter), "
           "claude-sonnet-5.", max_laenge=120),
    Option("lokalki_beim_start", "bool", False, G, "Lokale KI mit Jarvis starten",
           "An: Jarvis startet den llama-server beim Start mit, wenn er nicht schon läuft."),
]
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_sperre = threading.Lock()


def _pfad_ok(prog):
    return bool(prog) and os.path.isfile(prog) and os.path.basename(prog).lower() in ("llama-server", "llama-server.exe")


def prozesse(prog):
    """PIDs and RAM (MB) of running processes started from exactly this program path."""
    if not _pfad_ok(prog):
        return []
    ziel = os.path.normcase(os.path.realpath(prog))
    if sys.platform.startswith("win"):
        cmd = ["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
               "Select-Object ProcessId,ExecutablePath,WorkingSetSize | ConvertTo-Json -Compress"]
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=15, creationflags=_FLAGS).stdout.decode("utf-8", "replace")
            daten = json.loads(out) if out.strip() else []
        except (OSError, ValueError, subprocess.SubprocessError):
            return []
        daten = daten if isinstance(daten, list) else [daten]
        return [{"pid": int(d["ProcessId"]), "ram_mb": int((d.get("WorkingSetSize") or 0) / 2**20)} for d in daten
                if d.get("ExecutablePath") and os.path.normcase(os.path.realpath(d["ExecutablePath"])) == ziel]
    try:
        out = subprocess.run(["pgrep", "-f", prog], capture_output=True, timeout=5).stdout.decode()
        return [{"pid": int(p), "ram_mb": 0} for p in out.split()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def gpu():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, timeout=10, creationflags=_FLAGS).stdout.decode()
        belegt, gesamt = [int(x) for x in out.splitlines()[0].split(",")]
        return {"belegt_mb": belegt, "gesamt_mb": gesamt}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def stoppen(prog):
    n = 0
    for p in prozesse(prog):
        try:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/PID", str(p["pid"]), "/F"], capture_output=True, timeout=10, creationflags=_FLAGS)
            else:
                os.kill(p["pid"], 15)
            n += 1
        except (OSError, subprocess.SubprocessError):
            pass
    return n


def starten(s, log):
    prog, modell = s.get("lokalki_programm") or "", s.get("lokalki_modell") or ""
    if not _pfad_ok(prog):
        return "llama-server nicht gefunden. Pfad unter Einstellungen → KI-Schalter eintragen."
    if not os.path.isfile(modell) or not modell.lower().endswith(".gguf"):
        return "Modelldatei (.gguf) nicht gefunden."
    if prozesse(prog):
        return ""
    befehl = [prog, "-m", modell, "--alias", s.get("lokalki_name") or "lokal", "--host", "127.0.0.1",
              "--port", str(s.get("lokalki_port") or 8080)] + shlex.split(s.get("lokalki_argumente") or "", posix=False)
    flags = _FLAGS | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    with open(log, "ab") as f:
        subprocess.Popen(befehl, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         cwd=os.path.dirname(prog), creationflags=flags, close_fds=True)
    return ""


def bereit(port):
    try:
        status, _, _ = netz.anfrage("http://127.0.0.1:%d/health" % int(port), erlaubt=(netz.PC,), zeit=2, grenze=10000)
        return status == 200
    except Exception:
        return False


def einrichten(app):
    log = os.path.join(app.daten, "lokalki.log")

    def lokal_url(s):
        return "http://127.0.0.1:%d/v1" % int(s.get("lokalki_port") or 8080)

    def stand():
        s = app.einstellungen.alle()
        ps = prozesse(s.get("lokalki_programm") or "")
        return {"ok": True, "eingerichtet": _pfad_ok(s.get("lokalki_programm") or ""),
                "laeuft": bool(ps), "bereit": bool(ps) and bereit(s.get("lokalki_port") or 8080),
                "ram_mb": sum(p["ram_mb"] for p in ps), "gpu": gpu(),
                "aktiv": s.get("anbieter") == "openai" and (s.get("openai_url") or "").rstrip("/") == lokal_url(s),
                "name": s.get("lokalki_name"), "anbieter": s.get("anbieter"), "modell": s.get("modell"),
                "cloud": {"anbieter": s.get("lokalki_cloud_anbieter"), "modell": s.get("lokalki_cloud_modell")}}

    def aendern(werte):
        fehler, geaendert = app.einstellungen.aendern(werte)
        for fn in getattr(app, "bei_aenderung", []):
            try:
                fn(geaendert)
            except Exception:
                pass
        return fehler

    def freigeben(a=None):
        with _sperre:
            s = app.einstellungen.alle()
            n = stoppen(s.get("lokalki_programm") or "")
            fehler = aendern({"anbieter": s.get("lokalki_cloud_anbieter") or "gemini",
                              "modell": s.get("lokalki_cloud_modell") or ""})
        time.sleep(1)
        return dict(stand(), beendet=n, fehler="Einstellungen: %s" % fehler if fehler else "")

    def laden(a=None):
        with _sperre:
            s = app.einstellungen.alle()
            fehler = starten(s, log)
            if fehler:
                return 409, {"ok": False, "fehler": fehler}
            aendern({"anbieter": "openai", "openai_url": lokal_url(s), "modell": s.get("lokalki_name") or ""})
        return stand()

    app.route("GET", "/api/plugin/lokalki/status", lambda a: stand())
    app.route("POST", "/api/plugin/lokalki/freigeben", freigeben)
    app.route("POST", "/api/plugin/lokalki/laden", laden)

    def werkzeug(ktx, args):
        if (args.get("ziel") or "").lower().startswith("lok"):
            r = laden()
            return r[1]["fehler"] if isinstance(r, tuple) else "Lokale KI wird geladen, Jarvis nutzt sie gleich wieder."
        r = freigeben()
        return "Grafikkarte freigegeben (%d Prozess beendet). Jarvis nutzt jetzt %s." % (
            r.get("beendet", 0), r.get("cloud", {}).get("anbieter"))
    if "ki_umschalten" not in REGISTER:
        # only offered while a cloud model runs the conversation, so the local model never shuts itself down mid-answer
        registrieren(Werkzeug("ki_umschalten", "Wechselt zwischen lokaler KI und Cloud-KI. ziel=cloud gibt die "
                              "Grafikkarte frei, ziel=lokal lädt das lokale Modell.", {"ziel": "cloud oder lokal"},
                              werkzeug, "arbeit", pflicht=("ziel",),
                              verfuegbar=lambda k: bool(k.cloud) and _pfad_ok(k.s.get("lokalki_programm") or "")))

    if app.einstellungen.wert("lokalki_beim_start"):
        app.hintergrund.append(lambda: starten(app.einstellungen.alle(), log))
