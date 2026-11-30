# Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""The watchdog: runs in the background, watches processor, memory, graphics card, drives, network and the biggest
programs, and speaks up in its widget.

What it may do on its own (and then writes one line about it):
  - unload the local AI after a long time without use, through the KI-Schalter's own function "freigeben"
  - end a left over helper process of this Jarvis (Whisper, Phonon) whose Jarvis is gone
Everything else is a question with the buttons „Ja, machen“ / „Nein, lassen“. The question waits in Jarvis' approval
system (kern/freigaben.py): only the click in the browser can answer it, no AI can. The only other thing it can do after
a "yes" is ask a program's windows to close. It never changes settings of Windows or autostarts, never deletes files,
reads no files except its own, and never touches Docker (schutz.py).
"""
import importlib.util
import os
import re
import threading
import time
import traceback

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern import dateien, netstats, phonon, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.ki import anbieter

NAME = "systemwaechter"
TITEL = "Systemwächter"
G = "systemwaechter"
_HERE = os.path.dirname(os.path.abspath(__file__))


def _part(name):
    """Another file of this plugin (the plugin folder is not a Python package)."""
    spec = importlib.util.spec_from_file_location("jarvis_plugin_systemwaechter_" + name,
                                                  os.path.join(_HERE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


schutz, messung, regeln = _part("schutz"), _part("messung"), _part("regeln")

OPTIONEN = [
    Option("systemwaechter_an", "bool", True, G, "Systemwächter",
           "Beobachtet im Hintergrund Prozessor, Speicher, Grafikkarte, Laufwerke und Netzwerk und meldet sich im Fenster "
           "„Systemwächter“."),
    Option("systemwaechter_selbst", "bool", True, G, "Harmloses selbst erledigen",
           "Ohne Frage darf er nur: die lokale KI entladen, wenn sie lange unbenutzt ist (Jarvis stellt dabei wie beim "
           "Knopf „Grafikkarte freigeben“ auf die Cloud-KI um), und liegengebliebene Hilfsprogramme von Jarvis beenden. "
           "Danach schreibt er eine Zeile. Alles andere fragt er."),
    Option("systemwaechter_bonsai_minuten", "int", 60, G, "Lokale KI selbst entladen nach (Minuten ohne Nutzung)",
           "Nur wenn das etwas bringt: Sie ist noch wach, oder sie schläft und belegt noch knappen Arbeitsspeicher.",
           minimum=15, maximum=1440),
    Option("systemwaechter_schliessen", "bool", True, G, "Programme zum Schließen vorschlagen",
           "Mit „Ja, machen“ bittet er das Programm, sich zu schließen. Er beendet es nicht mit Gewalt. Docker, Windows, "
           "Browser, Entwickler- und Sicherheitsprogramme sind immer ausgenommen."),
    Option("systemwaechter_tipps", "bool", True, G, "Auch Tipps geben",
           "Zum Beispiel: großes Programm ungenutzt, Netzwerkkabel frei, WLAN-Stick und Kamera am selben USB-Anschluss."),
    Option("systemwaechter_ram_gb", "float", 3.0, G, "Warnen unter freiem Arbeitsspeicher (GB)",
           "Gemeldet wird, wenn zwei Minuten lang weniger frei ist.", minimum=0.5, maximum=32.0),
    Option("systemwaechter_cpu", "int", 85, G, "Warnen über Prozessorlast (%)", "Als Mittelwert über die Zeit darunter.",
           minimum=50, maximum=100),
    Option("systemwaechter_cpu_minuten", "int", 5, G, "Prozessorlast mitteln über (Minuten)",
           "Kurze Spitzen werden so nicht gemeldet.", minimum=1, maximum=60),
    Option("systemwaechter_vram_mb", "int", 700, G, "Warnen unter freiem Grafikspeicher (MB)",
           "Gemeldet wird, wenn zwei Minuten lang weniger frei ist.", minimum=100, maximum=8000),
    Option("systemwaechter_platte_gb", "int", 20, G, "Warnen unter freiem Platz auf C: (GB)",
           "Er löscht nie etwas, er sagt nur Bescheid.", minimum=1, maximum=500),
    Option("systemwaechter_programm_gb", "float", 1.5, G, "Tipp ab Programmgröße (GB)",
           "So viel Arbeitsspeicher muss ein ungenutztes Programm belegen.", minimum=0.3, maximum=32.0),
    Option("systemwaechter_programm_stunden", "int", 48, G, "Tipp nach Stunden ohne Nutzung",
           "Ungenutzt heißt: nie im Vordergrund und fast ohne Rechenarbeit.", minimum=1, maximum=720),
    Option("systemwaechter_chat", "bool", True, G, "Auskunft im Chat",
           "Fragst du z. B. „Warum ruckelt YouTube?“, bekommt die KI den aktuellen Stand und die letzten Auffälligkeiten."),
    Option("systemwaechter_cloud", "bool", True, G, "Programmnamen an die Cloud-KI",
           "Aus: Eine KI aus dem Internet bekommt nur die Messwerte, nicht die Namen deiner Programme."),
]

WIDGET = "systemwaechter"
ASLEEP_HOLDS_GB = 0.5            # a sleeping local AI is only worth unloading if it still holds this much memory
TICK_S = 5
GAP_S = 120                      # a longer pause between two ticks was standby: start over measuring
EVERY = {"processes": 10, "gpu": 30, "llama": 30, "drives": 60, "wlan": 300, "usb": 3600, "helpers": 60, "rules": 30}
PROPOSAL_OPEN_S = 12 * 3600      # a question waits this long for a click
CLOSE_WAIT_S = 8
EVENT_AGE_S = 86400
KEEP = 30
CLOUD_NAMES = {"gemini": "Gemini", "openrouter": "OpenRouter", "claude": "Claude", "openai": "OpenAI"}
ASK_RE = re.compile(
    r"system ?w[äa]chter|\bruckel\w*|\bruckler\b|\blaggt?\b|\blagg(?:en|y)\b|"
    r"\b(?:pc|rechner|computer|internet|netz|wlan|youtube|video\w*|stream|spiel|browser)\b[^.?!]{0,60}"
    r"\b(?:langsam|träge|traege|lahm|hängt|haengt|stockt|puffert|hakt)\b|"
    r"\b(?:langsam|träge|traege|lahm|hängt|haengt|stockt|puffert|hakt)\b[^.?!]{0,60}"
    r"\b(?:pc|rechner|computer|internet|netz|wlan|youtube|video\w*|stream|spiel|browser)\b|"
    r"\bwas (?:frisst|braucht|belegt|zieht|verbraucht)\b[^.?!]{0,60}"
    r"\b(?:ram|speicher|arbeitsspeicher|grafik\w*|cpu|prozessor|leistung|bandbreite)\b", re.I)
_CAMERA_ADAPTER = re.compile(r"wi-?fi|wlan|wireless|802\.11", re.I)


def display_name(name):
    base = name[:-4] if name.lower().endswith(".exe") else name
    if schutz.stem(name) == "llama-server":
        return "Lokale KI (llama-server)"
    if base.lower().startswith("vmmem"):
        return "Docker/WSL (%s)" % base
    return base[:1].upper() + base[1:]


def clock_text(t):
    return time.strftime("%H:%M" if time.time() - t < 20 * 3600 else "%d.%m. %H:%M", time.localtime(t))


class Watchdog(object):
    def __init__(self, app, system, clock=time.time):
        self.app, self.system, self.clock = app, system, clock
        self.path = os.path.join(app.daten, "systemwaechter.json")
        saved = dateien.json_lesen(self.path, {})
        self.saved = saved if isinstance(saved, dict) else {}
        self.lock = threading.RLock()
        self.acting = threading.RLock()                 # one action at a time
        self.inbox = regeln.Inbox(self.saved.get("inbox"))
        self.memory = regeln.Apps(self.saved.get("apps"))
        self.done = self._entries("done")               # what was actually done: [{time, text}]
        self.events = self._entries("events")           # what was noticed: [{time, title, text}]
        self.jobs = {}                                  # message id -> waiting approval
        self.idle = regeln.IdleClock()
        self.last_tick = None
        self._start_over()

    def _entries(self, key):
        v = self.saved.get(key)
        return [e for e in v if isinstance(e, dict) and isinstance(e.get("time"), (int, float))
                and isinstance(e.get("text"), str)][-KEEP:] if isinstance(v, list) else []

    def _start_over(self):
        """Forget everything that only holds while measuring without a break."""
        self.sustain, self.cpu_window = regeln.Sustain(), regeln.CpuWindow()
        self.idle.reset()
        self.due = {}
        self.values = {"cpu": None, "cpu_avg": None, "ram": None, "gpu": None, "drives": [], "net": None, "wlan": []}
        self.apps, self.bonsai, self.usb, self.adapters = [], None, [], []
        self._cpu_before = {}                           # (pid, created) -> (time, cpu seconds)
        self._active_problems = set()
        self._gave_up = set()                           # helpers that could not be ended
        self._unload_tried = None
        self._ram_short = self._vram_short = 0          # seconds the shortage has lasted
        self.started = None

    def settings(self):
        return self.app.einstellungen.alle()

    def save(self):
        with self.lock:
            now = self.clock()
            data = dict(self.saved, inbox=self.inbox.saved(now), apps=self.memory.records, done=self.done[-KEEP:],
                        events=self.events[-KEEP:])
            self.saved = data
            try:
                dateien.json_schreiben(self.path, data)
            except OSError as e:
                protokoll.fehler("Systemwächter: Zustand nicht gespeichert (%s)." % type(e).__name__)

    def _enabled(self):
        """The plugin may have been switched off since the start; then nothing is done any more."""
        return bool(self.settings().get("systemwaechter_an")) and \
            any(p["id"] == NAME for p in self.app.plugins.aktive())

    def log(self, text):
        with self.lock:
            self.done = (self.done + [{"time": self.clock(), "text": text}])[-KEEP:]
        self.save()

    # ------------------------------------------------------------------ measuring
    def _is_due(self, what, now):
        if now - self.due.get(what, -EVERY[what]) < EVERY[what]:
            return False
        self.due[what] = now
        return True

    def tick(self):
        s, now = self.settings(), self.clock()
        if not s.get("systemwaechter_an"):
            for m in list(self.inbox.open.values()):
                self._withdraw(m["id"])
            self.last_tick = None
            return
        if self.last_tick is None or not 0 <= now - self.last_tick <= GAP_S:
            with self.lock:
                self._start_over()
            self.started = now
        self.last_tick = now
        window = 60 * s["systemwaechter_cpu_minuten"]
        cpu, ram, net = self.system.cpu(), self.system.ram(), self.system.network_state()
        with self.lock:
            self.cpu_window.add(cpu, now, window)
            self.values.update(cpu=cpu, cpu_avg=self.cpu_window.average(now, window), ram=ram)
            self.adapters = net.get("adapters") or []
            up = [a for a in self.adapters if a["up"]]
            rates = [a for a in up if a["rx"] is not None]
            self.values["net"] = {"rx": sum(a["rx"] for a in rates), "tx": sum(a["tx"] for a in rates),
                                  "peak": net.get("peak"), "kinds": sorted({a["kind"] for a in up})} if up else None
        if self._is_due("processes", now):
            self._measure_processes(s, now)
        if self._is_due("gpu", now):
            gpu = self.system.gpu()
            with self.lock:
                self.values["gpu"] = gpu
        if self._is_due("llama", now):
            self._measure_llama(s, now)
        if self._is_due("drives", now):
            drives = self.system.drives()
            with self.lock:
                self.values["drives"] = drives
        if self._is_due("wlan", now):
            wlan = self.system.wlan() if any(a["up"] and a["kind"] == netstats.WLAN for a in self.adapters) else []
            with self.lock:
                self.values["wlan"] = wlan
        if self._is_due("usb", now):
            usb = self.system.usb_devices()
            with self.lock:
                self.usb = usb
        free, gpu = ram[1] if ram else None, self.values["gpu"]
        self._ram_short = self.sustain.seconds("ram", free is not None and free < s["systemwaechter_ram_gb"], now)
        self._vram_short = self.sustain.seconds(
            "vram", bool(gpu) and gpu["total_mb"] - gpu["used_mb"] < s["systemwaechter_vram_mb"], now)
        if s.get("systemwaechter_selbst") and self._is_due("helpers", now):
            self.end_left_over_helpers()
        if now - self.started >= 60 and self._is_due("rules", now):
            self.evaluate()
            self.unload_if_unused()

    def _snapshot(self):
        s = self.settings()
        return schutz.Snapshot(self.system.processes(), self.system.path, self.system.command_line,
                               self.system.own_pid, self.system.own_session(), self.system.windows_dir, self.clock(),
                               whisper_path=(s.get("hoeren_programm") or "").strip(), worker_path=phonon.WORKER)

    def _measure_processes(self, s, now):
        snap = self._snapshot()
        foreground, windows = self.system.foreground_pid(), self.system.windows()
        cores, before = os.cpu_count() or 1, {}
        groups = {}
        for p in snap.procs:
            key = (p.pid, p.created)
            old = self._cpu_before.get(key)
            load = max(0.0, 100.0 * (p.cpu - old[1]) / (now - old[0]) / cores) if old and now > old[0] else 0.0
            before[key] = (now, p.cpu)
            path = snap.path_of(p) or ""
            g = groups.setdefault(path.lower() or p.name.lower(), {"name": display_name(p.name), "path": path,
                                                                   "ram": 0, "cpu": 0.0, "procs": []})
            g["ram"] += p.ram
            g["cpu"] += load
            g["procs"].append(p)
        self._cpu_before = before
        apps = []
        for g in groups.values():
            app = {"name": g["name"], "path": g["path"], "ram_gb": g["ram"] / 2 ** 30, "cpu": min(100.0, g["cpu"]),
                   "foreground": any(p.pid == foreground for p in g["procs"]), "closable": False, "tippable": False}
            # the rules are only asked for programs big or busy enough to be mentioned
            if app["ram_gb"] >= regeln.SMALL_GB or app["cpu"] >= regeln.USED_CPU:
                blocks = {schutz.close_block(p, snap) for p in g["procs"]}
                has_window = any(windows.get(p.pid) for p in g["procs"])
                app["closable"] = blocks == {""} and has_window
                browser = schutz.stem(g["procs"][0].name) in schutz.BROWSERS and \
                    not any(schutz.is_docker(p, snap) for p in g["procs"])
                app["tippable"] = bool(g["path"]) and (blocks == {""} or browser)
            apps.append(app)
        with self.lock:
            self.memory.update(apps, now, s["systemwaechter_programm_gb"])
            self.apps = apps

    def _llama_processes(self, s, snap):
        program = schutz.norm((s.get("lokalki_programm") or "").strip().strip('"'))
        if not program or "lokalki" not in self.app.dienste:
            return []
        return [p for p in snap.procs
                if schutz.stem(p.name) == "llama-server" and schutz.norm(snap.path_of(p)) == program]

    def _measure_llama(self, s, now):
        snap = self._snapshot()
        servers = self._llama_processes(s, snap)
        if not servers:
            with self.lock:
                self.idle.reset()
                self.bonsai = None
            return
        info = self.system.llama(s.get("lokalki_port") or 8080)
        harness = any(schutz.stem(p.name) in ("powershell", "pwsh") and
                      "bonsai-harness" in (snap.command_of(p) or "").lower() for p in snap.procs)
        with self.lock:
            idle = self.idle.update((servers[0].pid, servers[0].created), info, now)
            self.bonsai = {"idle_s": idle, "sleeping": bool(info and info["sleeping"]), "harness": harness,
                           "ram_gb": sum(p.ram for p in servers) / 2 ** 30}

    # ------------------------------------------------------------------ judging
    def _config(self, s):
        return {"ram_gb": s["systemwaechter_ram_gb"], "cpu": s["systemwaechter_cpu"],
                "cpu_minutes": s["systemwaechter_cpu_minuten"], "vram_mb": s["systemwaechter_vram_mb"],
                "disk_gb": s["systemwaechter_platte_gb"], "tips": s["systemwaechter_tipps"],
                "program_gb": s["systemwaechter_programm_gb"], "idle_h": s["systemwaechter_programm_stunden"],
                "offer_close": s["systemwaechter_schliessen"],
                "cloud_name": CLOUD_NAMES.get(s.get("lokalki_cloud_anbieter") or "gemini", "Cloud")}

    def view(self):
        s = self.settings()
        with self.lock:
            v, ram, gpu, b = self.values, self.values["ram"], self.values["gpu"], self.bonsai
            wlan_up = any(a["up"] and a["kind"] == netstats.WLAN for a in self.adapters)
            cable = [a for a in self.adapters if a["kind"] == netstats.ETHERNET]
            shared = None
            if wlan_up:
                sticks = [d for d in self.usb if d["kind"] == "netz" and _CAMERA_ADAPTER.search(d["name"])]
                shared = next(((w["name"], c["name"]) for w in sticks for c in self.usb
                               if c["kind"] == "kamera" and c["controller"] == w["controller"]), None)
            offer = bool(b and b["idle_s"] is not None and b["idle_s"] >= regeln.OFFER_IDLE_S and not b["harness"]
                         and not s.get("strikt_lokal"))
            return {"ram_free": ram[1] if ram else None, "ram_short_s": self._ram_short,
                    "vram_free": gpu["total_mb"] - gpu["used_mb"] if gpu else None,
                    "vram_short_s": self._vram_short, "cpu_avg": v["cpu_avg"], "drives": v["drives"],
                    "wlan": v["wlan"], "cable_free": bool(wlan_up and cable and not any(a["up"] for a in cable)),
                    "usb_shared": shared, "apps": [dict(a) for a in self.apps],
                    "bonsai": {"offer_ram": offer and self._holds_memory(b), "offer_vram": offer and not b["sleeping"],
                               "idle_s": b["idle_s"] or 0} if b else None}

    @staticmethod
    def _holds_memory(b):
        return not b["sleeping"] or b["ram_gb"] >= ASLEEP_HOLDS_GB

    def _still_possible(self, action):
        if action["type"] == "unload_bonsai":
            return self.bonsai is not None
        return any(a["path"].lower() == action["path"].lower() for a in self.apps)

    def evaluate(self):
        now, s = self.clock(), self.settings()
        view = self.view()
        with self.lock:
            found = regeln.findings(view, self._config(s),
                                    lambda topic, severity, action: self.inbox.allows(topic, severity, action, now))
            problems = [f for f in found if f["kind"] == "problem"]
            for f in problems:
                if f["topic"] not in self._active_problems:
                    # without the question at the end: that is not part of what was noticed
                    text = f["text"].split(" Soll ich ")[0].split(" Die lokale KI ist seit ")[0]
                    self.events.append({"time": now, "title": f["title"], "text": text})
            self._active_problems = {f["topic"] for f in problems}
            self.events = [e for e in self.events if now - e["time"] <= EVENT_AGE_S][-KEEP:]
            new, closed = self.inbox.update(found, now, self._still_possible)
        for m in closed:
            self._withdraw(m["id"])
        for m in new:
            if m["action"]:
                self._ask(m)
        self.save()

    # ------------------------------------------------------------------ questions (kern/freigaben.py)
    def _ask(self, message):
        job = {"fid": None, "answer": None, "result": "", "ready": threading.Event(), "done": threading.Event()}
        with self.lock:
            self.jobs[message["id"]] = job
        threading.Thread(target=self._wait, args=(message, job), daemon=True, name="jarvis-systemwaechter-frage").start()

    def _wait(self, message, job):
        def receive(event):
            if event.get("typ") == "freigabe":
                job["fid"] = event["id"]                # never leaves the server: devices answer through our route
                job["ready"].set()
        try:
            ok = self.app.freigaben.fragen(receive, "systemwaechter", message["text"], "Systemwächter",
                                           wartezeit=PROPOSAL_OPEN_S)
            if ok and job["answer"] is True:
                job["result"] = self.execute(message["action"])
            elif job["answer"] is None:                 # nobody answered, or the reason is gone
                with self.lock:
                    self.inbox.drop(message["id"])
        except Exception:
            job["result"] = "Das hat nicht geklappt. Details stehen in daten/fehler.log."
            protokoll.fehler("Systemwächter, Aktion:\n" + traceback.format_exc())
        finally:
            with self.lock:
                self.jobs.pop(message["id"], None)
            job["done"].set()

    def _withdraw(self, ident):
        with self.lock:
            self.inbox.drop(ident)
            job = self.jobs.get(ident)
        if job and job["ready"].wait(2):
            self.app.freigaben.antworten(job["fid"], False)     # job["answer"] stays None: nothing happens

    def answer(self, ident, yes):
        """The click in the widget. Returns the result text, or None if the message is no longer open."""
        with self.lock:
            message, job = self.inbox.by_id(ident), self.jobs.get(ident)
        if message is None:
            return None
        asks = message["action"] is not None
        if asks and not (job and job["ready"].wait(5)):
            return None
        with self.lock:
            if self.inbox.answer(ident, yes, self.clock()) is None:
                return None                                     # a second click
            if asks:
                job["answer"] = bool(yes)
        self.save()
        if not asks:
            return "Gemerkt, ich melde das vorerst nicht mehr."
        if not self.app.freigaben.antworten(job["fid"], yes):
            return None
        if not yes:
            return "In Ordnung, ich lasse es und frage vorerst nicht mehr."
        if not job["done"].wait(40):
            return "Läuft noch."
        return job["result"]

    # ------------------------------------------------------------------ doing
    def execute(self, action):
        """Only after the user's "yes"."""
        if not self._enabled():
            return "Nicht ausgeführt: Der Systemwächter ist ausgeschaltet."
        with self.acting:
            if action["type"] == "unload_bonsai":
                return self._unload("von dir bestätigt")
            if action["type"] == "close_program":
                return self._close(action)
        return "Nicht ausgeführt: unbekannte Aktion."

    def _close(self, action):
        name = action["name"]
        if not self.settings().get("systemwaechter_schliessen"):
            return "Nicht ausgeführt: Programme schließen ist ausgeschaltet."
        snap = self._snapshot()                                 # look again: minutes may have passed since the question
        targets = [p for p in snap.procs if schutz.norm(snap.path_of(p)) == schutz.norm(action["path"])]
        if not targets:
            return "%s läuft nicht mehr." % name
        blocks = sorted({schutz.close_block(p, snap) for p in targets} - {""})
        if blocks:
            return "Nicht ausgeführt: %s ist tabu (%s)." % (name, ", ".join(blocks))
        windows = self.system.windows()
        handles = [h for p in targets for h in windows.get(p.pid, ())]
        if not handles or not self.system.close_windows(handles):
            return "Nicht ausgeführt: %s hat kein Fenster, das ich schließen kann." % name
        waiting = {(p.pid, p.created) for p in targets}
        for _ in range(CLOSE_WAIT_S):
            self.system.sleep(1)
            if not waiting & {(p.pid, p.created) for p in self.system.processes()}:
                self.log("%s geschlossen (von dir bestätigt)." % name)
                return "%s ist geschlossen." % name
        text = "%s wurde gebeten zu schließen, läuft aber noch (vielleicht fragt es nach dem Speichern)." % name
        self.log(text)
        return text

    def _unload(self, why):
        """Through the KI-Schalter's own function. It switches Jarvis to the cloud model; if Jarvis was not using the
        local one anyway, the user's choice of model is put back."""
        service, s = self.app.dienste.get("lokalki"), self.settings()
        if not service:
            return "Nicht ausgeführt: Das Plugin KI-Schalter ist aus."
        if s.get("strikt_lokal"):
            return "Nicht ausgeführt: „Strikt lokal“ ist an, ich stelle nicht auf die Cloud um."
        self._measure_llama(s, self.clock())
        if self.bonsai is None:
            return "Die lokale KI läuft nicht mehr."
        if self.bonsai["harness"]:
            return "Nicht ausgeführt: Der Bonsai-Harness ist offen."
        local = "http://127.0.0.1:%d/v1" % int(s.get("lokalki_port") or 8080)
        used = s.get("anbieter") == "openai" and (s.get("openai_url") or "").rstrip("/") == local
        before = {"anbieter": s.get("anbieter"), "modell": s.get("modell")}
        result = service["freigeben"]()
        if not used:
            _, changed = self.app.einstellungen.aendern(before)
            for fn in self.app.bei_aenderung:
                try:
                    fn(changed)
                except Exception:
                    pass
        if not (isinstance(result, dict) and result.get("beendet")):
            text = "Die lokale KI ließ sich nicht entladen."
        else:
            cloud = CLOUD_NAMES.get(s.get("lokalki_cloud_anbieter") or "gemini", "die Cloud-KI")
            text = "Lokale KI entladen (%s). %s" % (why, "Jarvis antwortet jetzt über %s." % cloud if used
                                                    else "Deine Modellwahl bleibt wie sie war.")
            with self.lock:
                self.bonsai = None
                self.idle.reset()
        self.log(text)
        return text

    def unload_if_unused(self):
        """On its own: only a long unused local AI, and only if unloading it gains something."""
        s, now = self.settings(), self.clock()
        b, view = self.bonsai, self.view()
        if not (s.get("systemwaechter_selbst") and b and b["idle_s"] is not None and not b["harness"]
                and not s.get("strikt_lokal") and b["idle_s"] >= 60 * s["systemwaechter_bonsai_minuten"]):
            return
        short = view["ram_free"] is not None and view["ram_free"] < s["systemwaechter_ram_gb"]
        if b["sleeping"] and not (short and self._holds_memory(b)):
            return          # asleep the graphics card is free already; without a gain unloading would only switch the AI
        if self.inbox.refused("unload_bonsai", now) or (self._unload_tried and now - self._unload_tried < 3600):
            return
        if not self._enabled():
            return
        with self.acting:
            self._measure_llama(s, self.clock())     # a question may just have arrived
            b = self.bonsai
            if b and b["idle_s"] is not None and b["idle_s"] >= 60 * s["systemwaechter_bonsai_minuten"]:
                self._unload_tried = now
                self._unload("%d Minuten unbenutzt" % (b["idle_s"] // 60))

    def end_left_over_helpers(self):
        """On its own: helpers of this Jarvis installation whose Jarvis is gone (schutz.helper_kind)."""
        with self.acting:
            snap = self._snapshot()
            left = [(p, kind) for p, kind in ((p, schutz.helper_kind(p, snap)) for p in snap.procs)
                    if kind and (p.pid, p.created) not in self._gave_up]
            if not left or not self._enabled():
                return
            for p, kind in left:
                if self.system.terminate(p, snap.path_of(p)):
                    self.log("Liegengebliebenes Hilfsprogramm von Jarvis beendet: %s (Prozess %d, %d MB frei geworden)."
                             % (kind, p.pid, p.ram // 2 ** 20))
                else:
                    self._gave_up.add((p.pid, p.created))

    # ------------------------------------------------------------------ telling
    def top(self, key, n=5):
        with self.lock:
            apps = sorted(self.apps, key=lambda a: -a[key])[:n]
        return [{"name": a["name"], "ram_gb": round(a["ram_gb"], 1), "cpu": round(a["cpu"])} for a in apps
                if a[key] >= (0.05 if key == "ram_gb" else 1)]

    def status(self):
        s = self.settings()
        top = {"ram": self.top("ram_gb"), "cpu": self.top("cpu")}
        with self.lock:
            v, ram, gpu, b = self.values, self.values["ram"], self.values["gpu"], self.bonsai
            return {"ok": True, "active": bool(s.get("systemwaechter_an")), "measuring": self.last_tick is not None,
                    "values": {"cpu": None if v["cpu"] is None else round(v["cpu"]),
                               "ram_free": round(ram[1], 1) if ram else None,
                               "ram_total": round(ram[0], 1) if ram else None, "gpu": gpu},
                    "top": top,
                    "bonsai": {"idle_min": None if b["idle_s"] is None else int(b["idle_s"] // 60),
                               "sleeping": b["sleeping"]} if b else None,
                    "messages": [{"id": m["id"], "kind": m["kind"], "title": m["title"], "text": m["text"],
                                  "question": m["action"] is not None, "time": clock_text(m["time"])}
                                 for m in sorted(self.inbox.open.values(),
                                                 key=lambda m: (m["kind"] != "problem", -m["time"]))],
                    "done": [{"time": clock_text(e["time"]), "text": e["text"]} for e in reversed(self.done[-8:])]}

    def report(self, names=True):
        """The current state and the latest anomalies as text for an AI. Without `names` no program is named."""
        if self.last_tick is None:
            return "SYSTEMWÄCHTER: Er misst gerade nicht (ausgeschaltet oder eben erst gestartet)."
        s, now = self.settings(), self.clock()

        def gb(x):
            return regeln.number(x) + " GB"
        with self.lock:
            v, b = self.values, self.bonsai
            lines = ["SYSTEMWÄCHTER, echte Messwerte dieses PCs von %s Uhr:" % clock_text(self.last_tick)]
            if v["cpu"] is not None:
                average = "" if v["cpu_avg"] is None else \
                    " (Mittel der letzten %d Minuten: %d %%)" % (s["systemwaechter_cpu_minuten"], v["cpu_avg"])
                lines.append("Prozessor: %d %%%s." % (v["cpu"], average))
            if v["ram"]:
                lines.append("Arbeitsspeicher: %s frei von %s." % (gb(v["ram"][1]), gb(v["ram"][0])))
            g = v["gpu"]
            if g:
                lines.append("Grafikkarte: %s Last, %d von %d MB Speicher belegt%s." % (
                    "unbekannte" if g["load"] is None else "%d %%" % g["load"], g["used_mb"], g["total_mb"],
                    "" if g["temperature"] is None else ", %d Grad" % g["temperature"]))
            if v["drives"]:
                lines.append("Laufwerke: %s." % ", ".join("%s %d von %d GB frei" % (d["name"], d["frei"], d["gesamt"])
                                                          for d in v["drives"]))
            n = v["net"]
            if n:
                peak = n.get("peak")
                lines.append("Netzwerk (%s): Empfang %s, Senden %s Mbit/s%s." % (
                    " und ".join("WLAN" if k == netstats.WLAN else "Kabel" if k == netstats.ETHERNET else "Mobilfunk"
                                 for k in n["kinds"]), regeln.number(n["rx"]), regeln.number(n["tx"]),
                    ", Spitze der letzten 5 Minuten: Empfang %s" % regeln.number(peak["rx"]) if peak else ""))
                for w in v["wlan"]:
                    lines.append("WLAN-Signal: %d %%%s." % (w["signal"], ", " + w["band"] if w.get("band") else ""))
            else:
                lines.append("Netzwerk: keine aktive Verbindung.")
            if b:
                lines.append("Lokale KI: läuft%s, %s." % (", schläft" if b["sleeping"] else "",
                             "Nutzung nicht messbar" if b["idle_s"] is None else
                             "seit %d Minuten unbenutzt" % (b["idle_s"] // 60)))
        if names:
            ram, cpu = self.top("ram_gb"), self.top("cpu")
            if ram:
                lines.append("Größte Verbraucher Arbeitsspeicher: %s." % ", ".join(
                    "%s %s" % (a["name"], gb(a["ram_gb"])) for a in ram))
            lines.append("Größte Verbraucher Prozessor: %s." % (", ".join(
                "%s %d %%" % (a["name"], a["cpu"]) for a in cpu) or "kein Programm fällt auf"))
        with self.lock:
            events = [e for e in self.events if now - e["time"] <= EVENT_AGE_S][-8:]
            open_ = list(self.inbox.open.values())
            done = self.done[-5:]
        lines.append("Auffälligkeiten der letzten 24 Stunden: %s" % ("; ".join(
            "%s %s" % (clock_text(e["time"]), e["text"] if names else e.get("title", "")) for e in events)
            or "keine."))
        if open_:
            lines.append("Offene Meldungen im Fenster „Systemwächter“: %s" % " | ".join(
                m["text"] if names else m["title"] for m in open_))
        if done and names:
            lines.append("Zuletzt erledigt: %s" % " | ".join("%s %s" % (clock_text(e["time"]), e["text"])
                                                           for e in done))
        lines.append("Antworte nur mit diesen Werten. Nenne eine Ursache nur als Vermutung, wenn die Werte sie nicht "
                     "belegen. Du führst hier nichts aus: Vorschläge bestätigt der Nutzer im Fenster „Systemwächter“.")
        return "\n".join(lines)

    def zur_frage(self, text, s):
        """Called by the chat (module befehle): the report if the sentence asks about the PC's performance, else ""."""
        if not (s.get("systemwaechter_an") and s.get("systemwaechter_chat") and ASK_RE.search(text or "")):
            return ""
        names = bool(s.get("systemwaechter_cloud")) or not anbieter.ist_cloud(s, s.get("anbieter"))
        return self.report(names)

    def run(self):
        """Background loop. A failed reading must not end it."""
        reported = 0.0
        while True:
            try:
                self.tick()
            except Exception:
                if time.monotonic() - reported > 3600 or not reported:
                    reported = time.monotonic()
                    protokoll.fehler("Systemwächter:\n" + traceback.format_exc())
            time.sleep(TICK_S)


def _tool(ktx, args):
    watchdog = ktx.app.dienste.get(NAME)
    if not watchdog:
        raise WerkzeugFehler("Der Systemwächter ist aus.")
    return watchdog.report(names=not ktx.cloud or bool(ktx.s.get("systemwaechter_cloud")))


def _show_widget_once(app, watchdog):
    """The first time, the widget is switched on, so that questions can be seen. Switching it off again is respected."""
    if watchdog.saved.get("widget_shown"):
        return
    widgets = list(app.einstellungen.wert("widgets") or [])
    if WIDGET not in widgets:
        app.einstellungen.aendern({"widgets": widgets + [WIDGET]})
    watchdog.saved["widget_shown"] = True
    watchdog.save()


def einrichten(app):
    watchdog = Watchdog(app, messung.System())
    app.dienste[NAME] = watchdog

    def answer(a):
        ident, yes = a.daten.get("id"), a.daten.get("ja")
        if not isinstance(ident, str) or not isinstance(yes, bool):
            return 400, {"ok": False, "fehler": "Erwartet werden id und ja."}
        result = watchdog.answer(ident, yes)
        if result is None:
            return 409, {"ok": False, "fehler": "Diese Meldung ist nicht mehr aktuell."}
        return {"ok": True, "text": result}

    app.route("GET", "/api/plugin/systemwaechter/status", lambda a: watchdog.status())
    app.route("POST", "/api/plugin/systemwaechter/antwort", answer)
    if NAME not in REGISTER:
        registrieren(Werkzeug(
            NAME, "Aktueller Zustand dieses PCs vom Systemwächter: Prozessor, Arbeitsspeicher, Grafikkarte, Laufwerke, "
            "Netzwerk, größte Verbraucher und Auffälligkeiten. Nutze es bei Fragen wie „Warum ruckelt YouTube?“ oder "
            "„Warum ist der Rechner langsam?“. Liest nur.", {}, _tool, "lesen",
            verfuegbar=lambda k: bool(k.app.dienste.get(NAME) and k.s.get("systemwaechter_an")
                                      and k.s.get("systemwaechter_chat"))))
    _show_widget_once(app, watchdog)
    app.hintergrund.append(watchdog.run)
