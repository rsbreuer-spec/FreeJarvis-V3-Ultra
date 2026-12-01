# KI-Schalter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""One click between the local llama.cpp server (e.g. Bonsai) and a cloud model.

  Grafikkarte freigeben: stops the llama-server process (frees VRAM and RAM) and switches Jarvis to the cloud model.
  Lokal laden:          starts llama-server in the background and switches Jarvis back to it.

Only an executable named llama-server(.exe) is started or stopped, and only the one at the configured path.

Bonsai-Harness: opens dienst/bonsai-harness.ps1 (Claude Code or the web chat against the local model). Only this fixed
script is run, and the only choice is the mode "code" or "chat".
"""
import json
import os
import shlex
import subprocess
import sys
import threading
import time

import jarvis
from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern import netz
from jarvis.kern.einstellungen import Option

NAME = "lokalki"
TITEL = "KI-Schalter"
G = "lokalki"
# 96k context with an 8-bit KV cache takes about 10.2 GB of graphics memory (measured, RTX 5060 Ti 16 GB).
# No --fit-ctx / --fit-target here: llama.cpp's --fit (on by default) never shrinks a context set with -c, and without
# -c it starts at the model's 262144 with no upper limit. Under Windows it also does not reliably see memory used by
# other programs. If graphics memory runs short, the server still loads (Windows moves data to RAM); the status
# field gpu_knapp reports it.
STANDARD_ARGS = ("-ngl 99 -fa on -c 98304 -np 1 -ctk q8_0 -ctv q8_0 --jinja -lm none --sleep-idle-seconds 300 --metrics "
                 "--spec-type draft-mtp --spec-draft-n-min 0 --spec-draft-n-max 3 --spec-draft-p-min 0")
# Added together with "--mmproj <file>" when a vision module is set: it runs on the processor, so it takes no graphics
# memory, and one picture costs at most 1024 tokens of context. Same line in dienst/jarvis-config.ps1.
BILD_ARGS = "--no-mmproj-offload --image-max-tokens 1024"
# Below this much free graphics memory the status says "short". With Bonsai loaded and the usual programs open about
# 2 GB stay free, so the limit sits below that.
GPU_KNAPP_MB = 1536
OPTIONEN = [
    Option("lokalki_programm", "text", "", G, "llama-server-Programm",
           "Voller Pfad zu llama-server.exe (z. B. PrismML-Build).", max_laenge=400),
    Option("lokalki_modell", "text", "", G, "Modelldatei (.gguf)", "Voller Pfad zur GGUF-Datei.", max_laenge=400),
    Option("lokalki_bildmodul", "text", "", G, "Bild-Modul (mmproj)",
           "Voller Pfad zur mmproj-Datei, die zum Modell gehört. Damit versteht das lokale Modell Bilder. Es läuft auf "
           "dem Prozessor; soll es in die Grafikkarte, schreib --mmproj-offload in die weiteren Startoptionen. Leer = "
           "ohne Bilder. Wirkt beim nächsten Laden.", max_laenge=400),
    Option("lokalki_name", "text", "bonsai-2.5-27b", G, "Modellname in Jarvis", max_laenge=80),
    Option("lokalki_port", "int", 8080, G, "Port", minimum=1024, maximum=65535),
    Option("lokalki_argumente", "text", STANDARD_ARGS, G, "Weitere Startoptionen",
           "-lm none: Modell nur in der Grafikkarte, nicht zusätzlich im Arbeitsspeicher. "
           "--sleep-idle-seconds 300: nach 5 Minuten ohne Frage gibt der Server die Grafikkarte von selbst frei.",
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
HARNESS_SKRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(jarvis.__file__))),
                              "dienst", "bonsai-harness.ps1")
HARNESS_MODI = {"code": "Claude Code mit Bonsai", "chat": "Bonsai-Chat im Browser"}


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


def gpu_lage(g):
    """Status fields from a gpu() result: free graphics memory (None if unknown) and whether it is short."""
    frei = g["gesamt_mb"] - g["belegt_mb"] if g else None
    return {"gpu_frei_mb": frei, "gpu_knapp": frei is not None and frei < GPU_KNAPP_MB}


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
    bildmodul = (s.get("lokalki_bildmodul") or "").strip().strip('"')
    if bildmodul and (not os.path.isfile(bildmodul) or not bildmodul.lower().endswith(".gguf")):
        return "Bild-Modul (mmproj, .gguf) nicht gefunden. Pfad prüfen oder das Feld leer lassen."
    if prozesse(prog):
        return ""
    # before the own options: llama.cpp takes the last word, so they can overrule BILD_ARGS
    bild = ["--mmproj", bildmodul] + BILD_ARGS.split() if bildmodul else []
    befehl = [prog, "-m", modell, "--alias", s.get("lokalki_name") or "lokal", "--host", "127.0.0.1",
              "--port", str(s.get("lokalki_port") or 8080)] + bild + \
        shlex.split(s.get("lokalki_argumente") or "", posix=False)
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


def _hole(port, pfad):
    status, _, daten = netz.anfrage("http://127.0.0.1:%d%s" % (int(port), pfad), erlaubt=(netz.PC,), zeit=2,
                                    grenze=1_000_000)
    if status != 200:
        raise ValueError("HTTP %d" % status)
    return daten.decode("utf-8", "replace")


def _zaehler(text):
    """Activity counters from /metrics: they change exactly when the server has worked on a request."""
    werte = dict(z.split()[:2] for z in text.splitlines() if z.startswith("llamacpp:") and len(z.split()) >= 2)
    marke = tuple(werte.get("llamacpp:" + n) for n in ("prompt_tokens_total", "tokens_predicted_total", "n_decode_total"))
    return marke, float(werte.get("llamacpp:requests_processing") or 0) > 0


def kontext(port, merker):
    """Context use of the llama-server: {"belegt": tokens or None, "max": n_ctx, "schlaeft": bool}, None if unknown.

    GET /slots counts as work for --sleep-idle-seconds: polling it would keep the model in the graphics card for ever.
    /props and /metrics do not, so /slots is only asked after the metrics counters show new activity.
    """
    try:
        props = json.loads(_hole(port, "/props"))
        n_ctx = int(props["default_generation_settings"]["n_ctx"])
        if props.get("is_sleeping"):
            merker.clear()                       # sleeping unloads the context
            return {"belegt": 0, "max": n_ctx, "schlaeft": True}
    except Exception:
        merker.clear()
        return None
    ergebnis = {"belegt": None, "max": n_ctx, "schlaeft": False}
    try:
        marke, arbeitet = _zaehler(_hole(port, "/metrics"))
        if arbeitet or merker.get("marke") != (port, n_ctx, marke):
            slots = json.loads(_hole(port, "/slots"))
            # n_prompt_tokens = all tokens held by the slot (prompt and answer); show the fullest slot
            merker["belegt"] = max((int(s.get("n_prompt_tokens") or 0) for s in slots), default=0)
            merker["marke"] = (port, n_ctx, marke)
        ergebnis["belegt"] = merker["belegt"]
    except Exception:
        pass                                     # server started without --metrics, or busy
    return ergebnis


def harness_oeffnen(modus):
    """Runs the fixed launcher script, which opens its own window. Returns "" or an error text."""
    if not sys.platform.startswith("win"):
        return "Den Bonsai-Harness gibt es nur unter Windows."
    if not os.path.isfile(HARNESS_SKRIPT):
        return "Startskript dienst\\bonsai-harness.ps1 nicht gefunden."
    powershell = os.path.join(os.environ.get("SystemRoot") or "C:\\Windows", "System32", "WindowsPowerShell", "v1.0",
                              "powershell.exe")
    befehl = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", HARNESS_SKRIPT]
    if modus == "chat":
        befehl.append("-Chat")
    try:
        subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         cwd=os.path.dirname(HARNESS_SKRIPT), creationflags=_FLAGS, close_fds=True)
    except OSError as e:
        return "Der Bonsai-Harness ließ sich nicht starten (%s)." % type(e).__name__
    return ""


def aufwaermen(url, modell, system):
    """One tiny request (1 token) to the llama-server: wakes it from --sleep-idle-seconds (it loads the model again)
    and lets it read Jarvis' instructions once, so the first real question starts at once (prompt cache)."""
    nachrichten = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": "Hallo"}]
    body = {"model": modell or "lokal", "max_tokens": 1, "stream": False, "messages": nachrichten}
    with netz.oeffnen(url + "/chat/completions", (netz.PC,), body, zeit=240) as r:
        netz.lesen(r, 1_000_000)


def einrichten(app):
    log = os.path.join(app.daten, "lokalki.log")
    merker = {}
    weck = {"laeuft": False, "fehler": "", "ms": None}
    weck_sperre = threading.Lock()

    def lokal_url(s):
        return "http://127.0.0.1:%d/v1" % int(s.get("lokalki_port") or 8080)

    def stand():
        s = app.einstellungen.alle()
        ps = prozesse(s.get("lokalki_programm") or "")
        port = s.get("lokalki_port") or 8080
        ok = bool(ps) and bereit(port)
        g = gpu()
        return {**gpu_lage(g), "ok": True, "eingerichtet": _pfad_ok(s.get("lokalki_programm") or ""),
                "laeuft": bool(ps), "bereit": ok, "kontext": kontext(port, merker) if ok else None,
                "ram_mb": sum(p["ram_mb"] for p in ps), "gpu": g,
                "aktiv": s.get("anbieter") == "openai" and (s.get("openai_url") or "").rstrip("/") == lokal_url(s),
                "weckt": weck["laeuft"],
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

    def _wecken(s):
        t0 = time.time()
        bauen = app.dienste.get("vorwaerm_prompt")
        try:
            system = str(bauen(s)) if bauen else ""
        except Exception:
            system = ""
        fehler = ""
        try:
            aufwaermen(lokal_url(s), s.get("lokalki_name") or s.get("modell") or "", system)
        except Exception as e:                          # the real question will report it if the server stays away
            fehler = str(e)[:200] or type(e).__name__
        with weck_sperre:
            weck.update(laeuft=False, fehler=fehler, ms=int((time.time() - t0) * 1000))

    def wecken(a=None):
        """The voice path asks right after the wake word: is the local model ready to think? If it sleeps
        (--sleep-idle-seconds) or is still loading, one tiny request wakes it in the background. Returns at once:
        schlief = it was not ready, weckt = the wake-up request is running (poll /status until weckt is false)."""
        st = stand()
        k = st.get("kontext") or {}
        schlief = bool(st["aktiv"] and st["laeuft"] and (not st["bereit"] or k.get("schlaeft")))
        if schlief:
            with weck_sperre:
                if not weck["laeuft"]:
                    weck.update(laeuft=True, fehler="", ms=None)
                    threading.Thread(target=_wecken, args=(app.einstellungen.alle(),), daemon=True,
                                     name="lokalki-wecken").start()
        return dict(st, schlief=schlief, weckt=weck["laeuft"], weck_fehler=weck["fehler"], weck_ms=weck["ms"])

    app.dienste["lokalki"] = {"stand": stand, "freigeben": freigeben, "laden": laden, "wecken": wecken}
    app.route("GET", "/api/plugin/lokalki/status", lambda a: stand())
    app.route("POST", "/api/plugin/lokalki/freigeben", freigeben)
    app.route("POST", "/api/plugin/lokalki/laden", laden)
    app.route("POST", "/api/plugin/lokalki/wecken", wecken)

    def harness(a):
        modus = a.daten.get("modus") or "code"
        if not isinstance(modus, str) or modus not in HARNESS_MODI:
            return 400, {"ok": False, "fehler": "modus muss code oder chat sein."}
        fehler = harness_oeffnen(modus)
        if fehler:
            return 409, {"ok": False, "fehler": fehler}
        return {"ok": True, "modus": modus}
    app.route("POST", "/api/plugin/lokalki/harness", harness)

    def harness_werkzeug(ktx, args):
        modus = (args.get("modus") or "code").strip().lower()
        if modus not in HARNESS_MODI:
            raise WerkzeugFehler("modus muss code oder chat sein.")
        # same approval rules as the PC control (module pc): after foreign text always, else "ask before every action"
        grund = "In dieser Runde wurde fremder Text gelesen (Websuche oder Datei)" if ktx.fremd else \
            ("Vor jeder Aktion fragen ist an" if ktx.s.get("pc_nachfragen") else "")
        if grund and not ktx.app.freigaben.fragen(ktx.senden, "pc", "Programm starten: " + HARNESS_MODI[modus], grund,
                                                  aktion="programm"):
            return "NICHT AUSGEFÜHRT: Der Nutzer hat die Aktion nicht erlaubt."
        fehler = harness_oeffnen(modus)
        if fehler:
            return "NICHT AUSGEFÜHRT: " + fehler
        return "ERFOLGREICH: %s wird am PC geöffnet. Muss Bonsai erst laden, dauert es etwas." % HARNESS_MODI[modus]
    if "bonsai_harness_oeffnen" not in REGISTER:
        registrieren(Werkzeug("bonsai_harness_oeffnen", "Öffnet den Bonsai-Harness am PC: ein Fenster, in dem man mit "
                              "dem lokalen Modell Bonsai arbeitet. modus=code (Claude Code mit Bonsai, Standard) oder "
                              "chat (Chat im Browser).", {"modus": "code oder chat"}, harness_werkzeug, "pc",
                              verfuegbar=lambda k: bool(k.app.dienste.get("pc") and k.s.get("pc_an"))
                              and os.path.isfile(HARNESS_SKRIPT)))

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
