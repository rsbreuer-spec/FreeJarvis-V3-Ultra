# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugin „Systemwächter“: the hard limits (never Docker, nothing that cannot be assigned, nothing without a click),
the rules for messages, what it does on its own, the routes and the chat. The computer is always a fake one; only the
class Echt reads (never changes) the real process list."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import helfer
from helfer import WURZEL, ServerTest
from jarvis.agenten.schleife import Kontext
from jarvis.agenten.werkzeuge import REGISTER
from jarvis.app import App
from jarvis.kern import geraete, phonon
from jarvis.kern import plugins as plugins_mod
from jarvis import VERSION

PLUGIN = os.path.join(WURZEL, "plugins", "systemwaechter")
NODE = shutil.which("node")


def _part(name):
    spec = importlib.util.spec_from_file_location("jarvis_test_sw_" + name, os.path.join(PLUGIN, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


schutz, messung, regeln = _part("schutz"), _part("messung"), _part("regeln")
Proc = messung.Proc

START = 1_800_000_000.0
GB = 2 ** 30
LLAMA = r"E:\ki\llama-server.exe"
WHISPER = r"E:\ki\whisper\whisper-server.exe"
WHISPER_CMD = WHISPER + " -m ggml-small.bin -ng -t 8 -l de --host 127.0.0.1 --port 5111"
PHONON_CMD = r'E:\stimme\venv\Scripts\python.exe -I "%s" modell stimmen 4' % phonon.WORKER
GEHEIM = "sk-geheim-1234567890abcdef"


class Uhr(object):
    def __init__(self):
        self.t = START

    def __call__(self):
        return self.t


class Rechner(object):
    """A computer in memory. add() puts a process on it."""
    own_pid = 100
    windows_dir = r"C:\Windows"

    def __init__(self):
        self.procs, self.paths, self.commands, self.handles = {}, {}, {}, {}
        self.closed, self.terminated = [], []
        self.foreground = None
        self.cpu_value, self.ram_value = 10.0, (31.6, 12.0)
        self.gpu_value = {"load": 5, "used_mb": 4000, "total_mb": 16311, "temperature": 50}
        self.drive_list = [{"name": "C:", "frei": 100, "gesamt": 439}]
        self.adapters = [{"name": "WLAN", "kind": "wlan", "up": True, "link": 433, "rx": 1.0, "tx": 0.5}]
        self.wlan_list = [{"ssid": "Heim", "signal": 90, "band": "5 GHz", "rx_rate": 433}]
        self.llama_info = None
        self.closes = True                                  # a program asked to close does so
        self.add(100, "python.exe", r"E:\py\python.exe", command="python -m jarvis")

    def add(self, pid, name, path, ram=0.1, parent=4, session=1, age=10000, command="", window=False):
        self.procs[pid] = Proc(pid, parent, name, START - age, 0.0, int(ram * GB), session)
        self.paths[pid], self.commands[pid] = path, command
        if window:
            self.handles[pid] = [pid * 10]
        return self.procs[pid]

    def remove(self, pid):
        for d in (self.procs, self.handles):
            d.pop(pid, None)

    def cpu(self):
        return self.cpu_value

    def ram(self):
        return self.ram_value

    def drives(self):
        return self.drive_list

    def network_state(self):
        return {"available": True, "adapters": self.adapters, "peak": {"rx": 40.0, "tx": 2.0}, "history": []}

    def wlan(self):
        return self.wlan_list

    def gpu(self):
        return self.gpu_value

    def llama(self, port):
        return self.llama_info

    def processes(self):
        return list(self.procs.values())

    def own_session(self):
        return 1

    def path(self, p):
        return self.paths.get(p.pid)

    def command_line(self, p):
        return self.commands.get(p.pid)

    def foreground_pid(self):
        return self.foreground

    def windows(self):
        return dict(self.handles)

    def close_windows(self, handles):
        self.closed.extend(handles)
        if self.closes:
            for h in handles:
                self.remove(h // 10)
        return len(handles)

    def terminate(self, p, path):
        self.terminated.append(p.pid)
        self.remove(p.pid)
        return True

    def sleep(self, seconds):
        pass

def snapshot(r, **kw):
    kw.setdefault("whisper_path", WHISPER)
    kw.setdefault("worker_path", phonon.WORKER)
    return schutz.Snapshot(r.processes(), r.path, r.command_line, r.own_pid, 1, r.windows_dir, START, **kw)


# ---------------------------------------------------------------------------------------------------------- hard limits
class Grenzen(unittest.TestCase):
    def setUp(self):
        self.r = Rechner()

    def block(self, p):
        return schutz.close_block(p, snapshot(self.r))

    def test_docker_nie(self):
        r = self.r
        desktop = r.add(200, "Docker Desktop.exe", r"C:\Program Files\Docker\Docker\Docker Desktop.exe", window=True)
        backend = r.add(201, "com.docker.backend.exe", r"C:\Program Files\Docker\Docker\resources\com.docker.backend.exe")
        # harmless names below Docker, and Docker without a readable path
        kind = r.add(202, "notepad.exe", r"C:\Tools\notepad.exe", parent=201, age=100, window=True)
        enkel = r.add(203, "editor.exe", r"C:\Tools\editor.exe", parent=202, age=50, window=True)
        vm = r.add(204, "vmmemWSL", None, session=1)
        wsl = r.add(205, "wslservice.exe", None, session=0)
        ordner = r.add(206, "helper.exe", r"C:\Program Files\Docker\cli-plugins\helper.exe", window=True)
        aufruf = r.add(207, "tool.exe", r"C:\Tools\tool.exe", command="tool.exe --docker-socket x", window=True)
        for p in (desktop, backend, kind, enkel, vm, wsl, ordner, aufruf):
            self.assertEqual(self.block(p), "Docker", p.name)
            self.assertIsNone(schutz.helper_kind(p, snapshot(r)), p.name)

    def test_whisper_unter_docker_bleibt(self):
        self.r.add(201, "com.docker.backend.exe", r"C:\Docker\com.docker.backend.exe")
        p = self.r.add(300, "whisper-server.exe", WHISPER, parent=201, age=500, command=WHISPER_CMD)
        self.assertIsNone(schutz.helper_kind(p, snapshot(self.r)))

    def test_geschuetzte_programme(self):
        r = self.r
        faelle = [
            (r.add(300, "explorer.exe", r"C:\Windows\explorer.exe"), "geschützt"),
            (r.add(301, "chrome.exe", r"C:\Program Files\Google\chrome.exe"), "geschützt"),
            (r.add(302, "claude.exe", r"C:\x\claude.exe"), "geschützt"),
            (r.add(303, "KeePassXC.exe", r"C:\x\KeePassXC.exe"), "geschützt"),
            (r.add(304, "llama-server.exe", LLAMA), "geschützt"),
            (r.add(305, "unbekannt.exe", None), "nicht sicher zuzuordnen"),
            (r.add(306, "dienst.exe", r"C:\x\dienst.exe", session=0), "Dienst oder anderer Benutzer"),
            (r.add(308, "calc.exe", r"C:\Windows\System32\calc.exe"), "Windows"),
            (r.add(309, "a.exe", r"C:\x\anders.exe"), "nicht sicher zuzuordnen"),
            (r.add(310, "helfer.exe", r"C:\x\helfer.exe", parent=100, age=100), "Jarvis"),
            (r.procs[100], "geschützt"),
        ]
        for p, grund in faelle:
            self.assertEqual(self.block(p), grund, p.name)
        self.assertEqual(self.block(r.add(400, "blender.exe", r"D:\Blender\blender.exe")), "")

    def test_eigene_familie(self):
        self.r.add(90, "start.exe", r"C:\x\start.exe", age=20000)
        self.r.procs[100].parent = 90
        self.assertEqual(self.block(self.r.procs[90]), "Jarvis")

    def test_liegengebliebene_helfer(self):
        r = self.r
        kind = lambda p: schutz.helper_kind(p, snapshot(r))
        self.assertEqual(kind(r.add(500, "whisper-server.exe", WHISPER, parent=999, command=WHISPER_CMD)), "Whisper")
        self.assertEqual(kind(r.add(501, "python.exe", r"E:\stimme\venv\Scripts\python.exe", parent=999,
                                    command=PHONON_CMD)), "Phonon")
        # a "parent" that is younger only reuses the number of the dead one
        r.add(998, "neu.exe", r"C:\x\neu.exe", age=10)
        self.assertEqual(kind(r.add(502, "whisper-server.exe", WHISPER, parent=998, command=WHISPER_CMD)), "Whisper")
        nein = [
            r.add(510, "whisper-server.exe", WHISPER, parent=998, age=5, command=WHISPER_CMD),            # just started
            r.add(511, "whisper-server.exe", r"D:\anders\whisper-server.exe", command=WHISPER_CMD),     # other program
            r.add(512, "whisper-server.exe", WHISPER, command=WHISPER + " -m x.bin --port 9000"),       # by hand
            r.add(513, "whisper-server.exe", WHISPER, parent=100, age=500, command=WHISPER_CMD),        # ours, in use
            r.add(514, "python.exe", r"E:\py\python.exe", command=r"python.exe -I D:\other\jarvis\kern\phonon_worker.py a"),
            r.add(515, "python.exe", r"E:\py\python.exe", command='python.exe x.py "%s"' % phonon.WORKER),
            r.add(516, "python.exe", r"E:\py\python.exe", command=None),
            r.add(517, "whisper-server.exe", WHISPER, session=0, command=WHISPER_CMD),
            r.add(518, "llama-server.exe", LLAMA, command=LLAMA + " -m x"),
        ]
        r.add(520, "launcher.exe", r"C:\x\launcher.exe", age=20000)
        nein.append(r.add(521, "whisper-server.exe", WHISPER, parent=520, command=WHISPER_CMD))          # parent lives
        for p in nein:
            self.assertIsNone(kind(p), "%d %s" % (p.pid, p.name))
        ohne = snapshot(r, whisper_path="", worker_path="")
        self.assertIsNone(schutz.helper_kind(r.procs[500], ohne))


# -------------------------------------------------------------------------------------------------------------- rules
def app_(name, ram=2.0, cpu=0.0, foreground=False, closable=True):
    return {"name": name, "path": r"C:\x\%s.exe" % name, "ram_gb": ram, "cpu": cpu, "foreground": foreground,
            "closable": closable}


CFG = {"ram_gb": 3.0, "cpu": 85, "cpu_minutes": 5, "vram_mb": 700, "disk_gb": 20, "tips": True, "offer_close": True,
       "cloud_name": "Gemini"}


def sicht(**kw):
    v = {"ram_free": 10.0, "ram_short_s": 0, "vram_free": 9000, "vram_total": 16311, "vram_short_s": 0, "cpu_avg": 10,
         "drives": [], "wlan": [], "wlan_weak_s": 0, "cable_free": False, "apps": [], "bonsai": None}
    v.update(kw)
    return v


def nach_thema(found):
    return {f["topic"]: f for f in found}


class Regeln(unittest.TestCase):
    def test_nichts_los(self):
        self.assertEqual(regeln.findings(sicht(), CFG), [])

    def test_ram_erst_wenn_er_anhaelt(self):
        self.assertEqual(regeln.findings(sicht(ram_free=2.0, ram_short_s=60), CFG), [])
        f = nach_thema(regeln.findings(sicht(ram_free=2.0, ram_short_s=130, apps=[
            app_("Chrome", 4.0, closable=False), app_("Vorne", 3.5, foreground=True), app_("Rechnet", 3.2, cpu=30),
            app_("Blender", 3.0)]), CFG))["ram"]
        self.assertEqual(f["action"]["name"], "Blender")
        self.assertIn("Soll ich Blender schließen?", f["text"])
        self.assertIn("Chrome (4,0 GB)", f["text"])

    def test_ram_zuerst_die_lokale_ki(self):
        v = sicht(ram_free=2.0, ram_short_s=130, apps=[app_("Blender")],
                  bonsai={"offer_ram": True, "offer_awake": False, "idle_s": 900})
        f = nach_thema(regeln.findings(v, CFG))["ram"]
        self.assertEqual(f["action"], {"type": "unload_bonsai"})
        self.assertIn("seit 15 Minuten unbenutzt", f["text"])

    def test_nur_fragen_wenn_es_etwas_bringt(self):
        v = sicht(ram_free=2.0, ram_short_s=130, bonsai={"offer_ram": False, "offer_awake": False, "idle_s": 900})
        self.assertIsNone(regeln.findings(v, CFG)[0]["action"])

    def test_schliessen_abschaltbar(self):
        v = sicht(ram_free=2.0, ram_short_s=130, apps=[app_("Blender")])
        self.assertIsNone(regeln.findings(v, dict(CFG, offer_close=False))[0]["action"])

    def test_uebrige_schwellen(self):
        v = sicht(cpu_avg=92, vram_free=300, vram_short_s=200, drives=[{"name": "C:", "frei": 12, "gesamt": 439},
                  {"name": "D:", "frei": 3, "gesamt": 400}], wlan=[{"signal": 31, "rx_rate": 58.5}], wlan_weak_s=400,
                  cable_free=True, apps=[app_("Render", cpu=80)])
        f = nach_thema(regeln.findings(v, CFG))
        self.assertEqual(sorted(f), ["cpu", "disk:C", "vram", "wlan"])
        self.assertEqual({x["kind"] for x in f.values()}, {"problem"})
        self.assertEqual(f["cpu"]["action"]["name"], "Render")
        self.assertIsNone(f["disk:C"]["action"])
        self.assertIsNone(f["vram"]["action"])
        # every message names the reading that proves it
        self.assertIn("92 %", f["cpu"]["text"])
        self.assertIn("12 GB von 439 GB", f["disk:C"]["text"])
        self.assertIn("seit 3 Minuten fast voll: noch 300 MB von 16311 MB", f["vram"]["text"])
        self.assertIn("zuletzt 31 % (Empfangsrate 58 Mbit/s). Der Anschluss für ein Netzwerkkabel ist frei.",
                      f["wlan"]["text"])

    def test_kein_tipp_ohne_messwert(self):
        v = sicht(cable_free=True, wlan=[{"signal": 90, "rx_rate": 433}], apps=[app_("Gross", 6.0)])
        self.assertEqual(regeln.findings(v, CFG), [], "a free cable port or a big program alone is no problem")

    def test_wlan_erst_wenn_es_anhaelt(self):
        v = sicht(wlan=[{"signal": 31, "rx_rate": None}], wlan_weak_s=300)
        self.assertEqual(regeln.findings(v, CFG), [])
        text = regeln.findings(dict(v, wlan_weak_s=360), CFG)[0]["text"]
        self.assertEqual(text, "Das WLAN-Signal ist seit 6 Minuten schwach: zuletzt 31 %.")

    def test_ki_tipp(self):
        v = sicht(vram_free=1200, bonsai={"offer_ram": False, "offer_awake": True, "idle_s": 1500})
        f = regeln.findings(v, CFG)
        self.assertEqual([(x["topic"], x["kind"]) for x in f], [("bonsai", "tipp")])
        self.assertEqual(f[0]["action"], {"type": "unload_bonsai", "awake_only": True})
        self.assertIn("seit 25 Minuten unbenutzt und trotzdem noch wach", f[0]["text"])
        self.assertIn("14,8 GB von 15,9 GB belegt", f[0]["text"])
        self.assertEqual(regeln.findings(v, dict(CFG, tips=False)), [])
        self.assertEqual(regeln.findings(v, CFG, lambda topic, severity, action: False), [], "after a no: silent")

    def test_eine_frage_zur_ki(self):
        v = sicht(ram_free=2.0, ram_short_s=130, bonsai={"offer_ram": True, "offer_awake": True, "idle_s": 1500})
        self.assertEqual([f["topic"] for f in regeln.findings(v, CFG)], ["ram"])

    def test_cpu_mittel(self):
        w = regeln.CpuWindow()
        for t in range(0, 200, 5):
            w.add(95, t, 300)
        self.assertIsNone(w.average(200, 300))
        for t in range(200, 305, 5):
            w.add(95, t, 300)
        self.assertEqual(w.average(300, 300), 95)

    def test_ki_uhr(self):
        u, info = regeln.IdleClock(), {"sleeping": False, "counters": ("1", "2", "3"), "busy": False}
        self.assertEqual(u.update(1, info, 0), 0)
        self.assertEqual(u.update(1, info, 100), 100)
        self.assertEqual(u.update(1, {"sleeping": True, "counters": None, "busy": False}, 700), 700)
        self.assertEqual(u.update(1, dict(info, counters=("2", "2", "3")), 800), 0)
        self.assertEqual(u.update(1, dict(info, counters=("2", "2", "3"), busy=True), 900), 0)
        self.assertEqual(u.update(2, info, 1000), 0, "a new process starts over")
        self.assertIsNone(u.update(2, None, 1100))
        self.assertIsNone(u.update(2, dict(info, counters=None), 1200), "without --metrics use cannot be seen")


def befund(topic="ram", severity=-2.0, step=1.0, action=None, text="t"):
    return {"topic": topic, "kind": "problem", "title": topic, "text": text, "severity": severity, "step": step,
            "action": action}


UNLOAD = {"type": "unload_bonsai"}


class Meldungen(unittest.TestCase):
    def test_eine_je_thema_und_stunde(self):
        i = regeln.Inbox()
        self.assertEqual(len(i.update([befund()], 0)[0]), 1)
        self.assertEqual(i.update([befund()], 30)[0], [])
        i.update([], 60)
        closed = i.update([], 60 + regeln.RESOLVE_S)[1]
        self.assertEqual(len(closed), 1)
        self.assertEqual(i.update([befund()], 1800)[0], [], "same topic within the hour")
        self.assertEqual(len(i.update([befund()], 3601)[0]), 1)

    def test_kurz_weg_bleibt_stehen(self):
        i = regeln.Inbox()
        ident = i.update([befund()], 0)[0][0]["id"]
        i.update([], 30)
        i.update([befund()], 60)
        i.update([], 90)
        self.assertEqual(i.by_id(ident)["id"], ident)

    def test_nein_gilt_sieben_tage(self):
        i = regeln.Inbox()
        m = i.update([befund(action=UNLOAD)], 0)[0][0]
        self.assertIsNotNone(i.answer(m["id"], False, 10))
        self.assertIsNone(i.answer(m["id"], True, 11), "only once")
        self.assertEqual(i.update([befund(severity=-1.5, action=UNLOAD)], 86400)[0], [], "a little worse")
        neu = regeln.Inbox(json.loads(json.dumps(i.saved(86400))))
        self.assertEqual(neu.update([befund(action=UNLOAD)], 3 * 86400)[0], [], "remembered after a restart")
        self.assertEqual(len(neu.update([befund(action=UNLOAD)], 10 + regeln.REJECT_S)[0]), 1)

    def test_deutlich_schlimmer_fragt_wieder(self):
        i = regeln.Inbox()
        i.answer(i.update([befund(severity=-2.0)], 0)[0][0]["id"], False, 0)
        self.assertEqual(len(i.update([befund(severity=-0.9)], 7200)[0]), 1)

    def test_verstanden_wird_gemerkt(self):
        i = regeln.Inbox()
        m = i.update([befund("usb", 0, None)], 0)[0][0]
        i.answer(m["id"], True, 0)
        self.assertEqual(i.update([befund("usb", 0, None)], 86400)[0], [])

    def test_abgelehnte_aktion(self):
        i = regeln.Inbox()
        i.answer(i.update([befund(action=UNLOAD)], 0)[0][0]["id"], False, 0)
        self.assertFalse(i.allows("vram", -100, UNLOAD, 100))
        self.assertTrue(i.refused("unload_bonsai", 100))
        self.assertFalse(i.allows("ram", -2.0, UNLOAD, 100))
        self.assertTrue(i.allows("ram", -0.5, UNLOAD, 100), "much worse: may be asked again")
        self.assertTrue(i.allows("ram", -2.0, UNLOAD, regeln.REJECT_S + 1))

    def test_unmoegliche_frage_verschwindet(self):
        i = regeln.Inbox()
        i.update([befund(action=UNLOAD)], 0)
        closed = i.update([befund(action=UNLOAD)], 30, lambda a: False)[1]
        self.assertEqual(len(closed), 1)
        self.assertEqual(i.open, {})


# ------------------------------------------------------------------------------------------------------------ watchdog
def _app_mit_plugins(daten, module):
    pg = plugins_mod.Plugins(daten, VERSION)
    for pid in ("lokalki", "systemwaechter"):
        pg.schalten(pid, True, True)
    return App(daten, module=module, plugins=True)


class Fall(ServerTest):
    """The real plugins in a real Jarvis, on a computer in memory. The KI-Schalter's "freigeben" is recorded."""
    module = ("system", "geraete", "ki", "befehle", "stimme", "hoeren")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="jarvis-waechter-")
        for pid in ("lokalki", "systemwaechter"):
            shutil.copytree(os.path.join(WURZEL, "plugins", pid), os.path.join(cls.tmp, "plugins", pid),
                            ignore=shutil.ignore_patterns("__pycache__"))
        cls.umgebung = mock.patch.dict(os.environ, {"JARVIS_PLUGINS": os.path.join(cls.tmp, "plugins")})
        cls.umgebung.start()
        with mock.patch.object(helfer, "App", _app_mit_plugins):
            super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.umgebung.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        werte = {k: o.standard for k, o in self.app.einstellungen.optionen.items() if k.startswith("systemwaechter_")}
        werte.update({"lokalki_programm": LLAMA, "lokalki_port": 8080, "hoeren_programm": "", "strikt_lokal": False,
                      "anbieter": "openai", "openai_url": "http://127.0.0.1:8080/v1", "modell": "bonsai",
                      "lokalki_cloud_anbieter": "gemini", "lokalki_cloud_modell": ""})
        self.assertFalse(self.app.einstellungen.aendern(werte)[0])
        path = os.path.join(self.daten, "systemwaechter.json")
        if os.path.exists(path):
            os.remove(path)
        self.modul = self.app.plugins.geladen["systemwaechter"]["modul"]
        self.r, self.uhr = Rechner(), Uhr()
        self.w = self.modul.Watchdog(self.app, self.r, self.uhr)
        self.app.dienste["systemwaechter"] = self.w
        self.freigegeben = []
        self.app.dienste["lokalki"] = {"freigeben": self.freigeben}

    def tearDown(self):
        for m in list(self.w.inbox.open.values()):
            self.w._withdraw(m["id"])

    def freigeben(self):
        self.freigegeben.append(self.uhr.t)
        self.r.remove(700)
        self.app.einstellungen.aendern({"anbieter": "gemini", "modell": ""})
        return {"ok": True, "beendet": 1}

    def lauf(self, sekunden):
        for _ in range(int(sekunden // 5)):
            self.uhr.t += 5
            self.w.tick()

    def bonsai(self, sleeping=False, counters=("5", "5", "5")):
        self.r.add(700, "llama-server.exe", LLAMA, ram=2.0)
        self.r.llama_info = {"sleeping": sleeping, "counters": None if sleeping else counters, "busy": False}

    def meldung(self, topic):
        m = self.w.inbox.open[topic]
        if m["action"]:
            self.assertTrue(self.w.jobs[m["id"]]["ready"].wait(5))
        return m


class Selbst(Fall):
    def test_ungenutzte_ki_entladen(self):
        self.bonsai()
        self.lauf(59 * 60)
        self.assertEqual(self.freigegeben, [])
        self.lauf(4 * 60)
        self.assertEqual(len(self.freigegeben), 1)
        self.assertIn("Lokale KI entladen", self.w.done[-1]["text"])
        self.assertIn("Minuten unbenutzt", self.w.done[-1]["text"])
        self.assertEqual(self.app.einstellungen.wert("anbieter"), "gemini")
        self.assertEqual(self.r.terminated, [], "only through the KI-Schalter")

    def test_andere_modellwahl_bleibt(self):
        self.app.einstellungen.aendern({"anbieter": "claude", "modell": "claude-x"})
        self.bonsai()
        self.lauf(63 * 60)
        self.assertEqual(len(self.freigegeben), 1)
        s = self.app.einstellungen.alle()
        self.assertEqual((s["anbieter"], s["modell"]), ("claude", "claude-x"))
        self.assertIn("Modellwahl bleibt", self.w.done[-1]["text"])

    def test_nutzung_setzt_die_uhr_zurueck(self):
        self.bonsai()
        self.lauf(50 * 60)
        self.r.llama_info["counters"] = ("9", "9", "9")
        self.lauf(50 * 60)
        self.assertEqual(self.freigegeben, [])

    def test_nicht_entladen(self):
        faelle = {
            "ausgeschaltet": lambda: self.app.einstellungen.aendern({"systemwaechter_selbst": False}),
            "strikt lokal": lambda: self.app.einstellungen.aendern({"strikt_lokal": True}),
            "Harness offen": lambda: self.r.add(800, "powershell.exe", r"C:\Windows\powershell.exe",
                                                command=r"powershell -File E:\j\dienst\bonsai-harness.ps1"),
            "schläft, nichts knapp": lambda: self.r.llama_info.update(sleeping=True, counters=None),
            "ohne --metrics": lambda: self.r.llama_info.update(counters=None),
            "Nein gesagt": lambda: self.w.inbox.rejected.update(
                ram={"until": START + 10 ** 6, "severity": 0, "step": 1, "action": "unload_bonsai"}),
        }
        for name, einrichten in faelle.items():
            with self.subTest(name):
                self.setUp()
                self.bonsai()
                einrichten()
                self.lauf(70 * 60)
                self.assertEqual(self.freigegeben, [])
                self.tearDown()

    def test_schlafend_bei_knappem_speicher(self):
        self.bonsai(sleeping=True)
        self.r.ram_value = (31.6, 2.0)
        self.w.inbox.posted["ram"] = START + 10 ** 6                 # no question in between
        self.lauf(63 * 60)
        self.assertEqual(len(self.freigegeben), 1)

    def test_schlafend_ohne_gewinn_bleibt(self):
        self.r.add(700, "llama-server.exe", LLAMA, ram=0.1)
        self.r.llama_info = {"sleeping": True, "counters": None, "busy": False}
        self.r.ram_value = (31.6, 2.0)
        self.lauf(70 * 60)
        self.assertEqual(self.freigegeben, [])
        self.assertIsNone(self.w.inbox.open.get("ram", {"action": None})["action"])

    def test_abgeschaltetes_plugin_tut_nichts(self):
        self.bonsai()
        self.r.add(500, "whisper-server.exe", WHISPER, command=WHISPER_CMD)
        self.app.einstellungen.aendern({"hoeren_programm": WHISPER})
        with mock.patch.object(self.app.plugins, "aktive", return_value=[]):
            self.lauf(70 * 60)
        self.assertEqual((self.freigegeben, self.r.terminated), ([], []))

    def test_waechter_aus(self):
        self.app.einstellungen.aendern({"systemwaechter_an": False})
        self.bonsai()
        self.r.ram_value = (31.6, 1.0)
        self.lauf(70 * 60)
        self.assertEqual((self.freigegeben, self.w.inbox.open), ([], {}))

    def test_nach_standby_von_vorn(self):
        self.bonsai()
        self.lauf(50 * 60)
        self.uhr.t += 8 * 3600
        self.lauf(30 * 60)
        self.assertEqual(self.freigegeben, [])

    def test_nur_eigene_helfer_beenden(self):
        self.app.einstellungen.aendern({"hoeren_programm": WHISPER})
        self.r.add(500, "whisper-server.exe", WHISPER, ram=0.5, parent=999, command=WHISPER_CMD)
        self.r.add(201, "com.docker.backend.exe", r"C:\Docker\com.docker.backend.exe", ram=3.0)
        self.r.add(204, "vmmemWSL", None, ram=8.0, session=1)
        self.r.add(600, "fremd.exe", r"C:\x\fremd.exe", ram=9.0, parent=999, window=True)
        self.r.ram_value = (31.6, 0.6)
        self.lauf(30 * 60)
        self.assertEqual(self.r.terminated, [500])
        self.assertEqual(self.r.closed, [], "nothing is closed without a click")
        self.assertIn("Whisper", self.w.done[-1]["text"])
        self.assertIn("512 MB", self.w.done[-1]["text"])


class Fragen(Fall):
    def knapp(self):
        self.r.add(600, "blender.exe", r"D:\Blender\blender.exe", ram=6.0, window=True)
        self.r.ram_value = (31.6, 2.0)
        self.lauf(4 * 60)
        return self.meldung("ram")

    def test_erst_der_klick(self):
        m = self.knapp()
        self.assertEqual(m["action"]["name"], "Blender")
        time.sleep(0.2)
        self.assertEqual(self.r.closed, [])
        text = self.w.answer(m["id"], True)
        self.assertEqual((self.r.closed, text), ([6000], "Blender ist geschlossen."))
        self.assertEqual(self.r.terminated, [])
        self.assertIn("von dir bestätigt", self.w.done[-1]["text"])
        self.assertIsNone(self.w.answer(m["id"], True), "a second click does nothing")
        self.assertEqual(self.app.freigaben.offen(), [])

    def test_nein(self):
        m = self.knapp()
        self.assertIn("lasse es", self.w.answer(m["id"], False))
        self.lauf(2 * 3600)
        self.assertEqual((self.r.closed, self.w.inbox.open), ([], {}))
        self.r.ram_value = (31.6, 0.5)                              # clearly worse
        self.lauf(60)
        self.assertIn("ram", self.w.inbox.open)

    def test_programm_fragt_nach_dem_speichern(self):
        self.r.closes = False
        m = self.knapp()
        self.assertIn("läuft aber noch", self.w.answer(m["id"], True))
        self.assertEqual(self.r.terminated, [])

    def test_beim_ausfuehren_neu_geprueft(self):
        m = self.knapp()
        self.r.add(201, "com.docker.backend.exe", r"C:\Docker\com.docker.backend.exe", age=20000)
        self.r.procs[600].parent = 201                              # now it belongs to Docker
        self.assertIn("tabu", self.w.answer(m["id"], True))
        self.assertEqual(self.r.closed, [])

    def test_programm_schon_weg(self):
        m = self.knapp()
        self.r.remove(600)
        self.assertIn("läuft nicht mehr", self.w.answer(m["id"], True))

    def test_gefaelschte_aktion(self):
        for action in ({"type": "terminate", "pid": 201}, {"type": "autostart"}):
            self.assertIn("unbekannte Aktion", self.w.execute(action))
        self.r.add(201, "Docker Desktop.exe", r"C:\Docker\Docker Desktop.exe", window=True)
        text = self.w.execute({"type": "close_program", "name": "Docker", "path": r"C:\Docker\Docker Desktop.exe"})
        self.assertIn("tabu (Docker)", text)
        self.assertEqual((self.r.closed, self.r.terminated), ([], []))

    def test_ki_entladen_nach_ja(self):
        self.bonsai()
        self.r.ram_value = (31.6, 2.0)
        self.lauf(12 * 60)
        # the first question may have come before the AI had been idle long enough: the next one after an hour offers it
        self.w.inbox.posted.clear()
        for m in list(self.w.inbox.open.values()):
            self.w._withdraw(m["id"])
        self.lauf(30)
        m = self.meldung("ram")
        self.assertEqual(m["action"], {"type": "unload_bonsai"})
        self.assertEqual(self.freigegeben, [])
        self.assertIn("Lokale KI entladen (von dir bestätigt)", self.w.answer(m["id"], True))
        self.assertEqual(len(self.freigegeben), 1)

    def test_grund_weg_frage_weg(self):
        m = self.knapp()
        self.r.ram_value = (31.6, 12.0)
        self.lauf(12 * 60)
        self.assertIsNone(self.w.answer(m["id"], True))
        for _ in range(50):
            if not self.app.freigaben.offen():
                break
            time.sleep(0.05)
        self.assertEqual((self.app.freigaben.offen(), self.r.closed), ([], []))

    def test_ruhiger_rechner_bleibt_still(self):
        # free cable port, weak-looking setups and a big unused program: nothing a reading would prove
        self.r.adapters.append({"name": "Ethernet", "kind": "ethernet", "up": False, "link": None, "rx": None, "tx": None})
        self.r.add(600, "gross.exe", r"D:\x\gross.exe", ram=6.0, window=True)
        self.lauf(3 * 3600)
        self.assertEqual(self.w.inbox.open, {})


class Grafikspeicher(Fall):
    """The local AI fills the graphics card on purpose."""

    def voll(self):
        self.r.gpu_value = {"load": 5, "used_mb": 15900, "total_mb": 16311, "temperature": 50}

    def nutzen(self, minuten):
        for i in range(minuten * 2):
            self.r.llama_info["counters"] = (str(i), "5", "5")
            self.lauf(30)

    def test_wache_ki_ist_kein_alarm(self):
        self.voll()
        self.bonsai()
        self.nutzen(40)
        self.assertEqual(self.w.inbox.open, {})
        self.assertEqual(self.w.events, [])

    def test_voll_ohne_ki(self):
        self.voll()
        self.lauf(4 * 60)
        m = self.w.inbox.open["vram"]
        self.assertIn("noch 411 MB von 16311 MB", m["text"])
        self.assertNotIn("lokale KI", m["text"])

    def test_voll_obwohl_die_ki_schlaeft(self):
        self.voll()
        self.bonsai(sleeping=True)
        self.lauf(4 * 60)
        self.assertIn("sie schläft", self.w.inbox.open["vram"]["text"])

    def test_die_zeit_zaehlt_erst_ab_dem_einschlafen(self):
        self.voll()
        self.bonsai()
        self.nutzen(10)
        self.r.llama_info = {"sleeping": True, "counters": None, "busy": False}
        self.lauf(90)
        self.assertEqual(self.w.inbox.open, {})
        self.lauf(120)
        self.assertIn("vram", self.w.inbox.open)

    def test_tipp_wenn_sie_nicht_einschlaeft(self):
        self.voll()
        self.bonsai()
        self.lauf(19 * 60)
        self.assertEqual(self.w.inbox.open, {})
        self.lauf(3 * 60)
        self.assertEqual(list(self.w.inbox.open), ["bonsai"])
        self.assertEqual(self.meldung("bonsai")["kind"], "tipp")
        self.assertEqual(self.freigegeben, [], "only a question")

    def test_tipp_weg_sobald_sie_schlaeft_oder_arbeitet(self):
        for name, info in (("schläft", {"sleeping": True, "counters": None, "busy": False}),
                           ("arbeitet", {"sleeping": False, "counters": ("8", "8", "8"), "busy": True})):
            with self.subTest(name):
                self.setUp()
                self.bonsai()
                self.lauf(22 * 60)
                m = self.meldung("bonsai")
                self.r.llama_info = info
                self.lauf(60)
                self.assertNotIn("bonsai", self.w.inbox.open)
                self.assertIsNone(self.w.answer(m["id"], True))
                self.assertEqual(self.freigegeben, [])
                self.tearDown()

    def test_ja_entlaedt(self):
        self.bonsai()
        self.lauf(22 * 60)
        self.assertIn("Lokale KI entladen (von dir bestätigt)", self.w.answer(self.meldung("bonsai")["id"], True))
        self.assertEqual(len(self.freigegeben), 1)

    def test_nein_gilt_auch_fuers_selbst_entladen(self):
        self.bonsai()
        self.lauf(22 * 60)
        self.w.answer(self.meldung("bonsai")["id"], False)
        self.lauf(3 * 3600)
        self.assertEqual((self.freigegeben, self.w.inbox.open), ([], {}))


class Wlan(Fall):
    def schwach(self):
        self.r.wlan_list = [{"ssid": "Heim", "signal": 35, "band": "5 GHz", "rx_rate": 87}]

    def test_ein_ausreisser_zaehlt_nicht(self):
        self.schwach()
        self.lauf(2 * 60)
        self.r.wlan_list = [{"ssid": "Heim", "signal": 90, "band": "5 GHz", "rx_rate": 433}]
        self.lauf(20 * 60)
        self.assertEqual(self.w.inbox.open, {})

    def test_anhaltend_schwach(self):
        self.schwach()
        self.lauf(5 * 60)
        self.assertEqual(self.w.inbox.open, {})
        self.lauf(2 * 60)
        self.assertIn("35 % (Empfangsrate 87 Mbit/s)", self.w.inbox.open["wlan"]["text"])


class Routen(Fall):
    def knapp(self):
        self.r.add(600, "blender.exe", r"D:\Blender\blender.exe", ram=6.0, window=True,
                   command="blender.exe --token " + GEHEIM)
        self.r.add(601, "powershell.exe", r"C:\Windows\powershell.exe", ram=1.0,
                   command="powershell -File x.ps1 -Key %s C:\\projekt\\.env" % GEHEIM)
        self.r.ram_value = (31.6, 2.0)
        self.lauf(4 * 60)
        self.app.dienste["systemwaechter"] = self.w
        return self.meldung("ram")

    def test_status_und_antwort(self):
        s, _, j = self.get("/api/plugin/systemwaechter/status")
        self.assertEqual((s, j["ok"]), (200, True))
        for daten in ({}, {"id": 1, "ja": True}, {"id": "x", "ja": "ja"}):
            self.assertEqual(self.post("/api/plugin/systemwaechter/antwort", daten)[0], 400, daten)
        self.assertEqual(self.post("/api/plugin/systemwaechter/antwort", {"id": "x", "ja": True})[0], 409)

    def test_klick_nur_mit_kennzeichen_der_seite(self):
        s, _, _ = self.roh("POST", "/api/plugin/systemwaechter/antwort",
                           kopf={"Content-Type": "application/json"}, koerper=b'{"id":"x","ja":true}')
        self.assertEqual(s, 403)

    def test_keine_geheimnisse_und_keine_freigabe_nummer(self):
        m = self.knapp()
        text = json.dumps(self.w.status(), ensure_ascii=False) + self.w.report(True)
        for verboten in (GEHEIM, ".env", "--token", r"D:\Blender"):
            self.assertNotIn(verboten, text)
        fid = self.w.jobs[m["id"]]["fid"]
        self.assertIn(fid, self.app.freigaben.offen())
        self.assertNotIn(fid, text)
        with open(os.path.join(self.daten, "systemwaechter.json"), encoding="utf-8") as f:
            gespeichert = f.read()
        self.assertNotIn(GEHEIM, gespeichert)

    def test_gekoppelte_geraete_ohne_pc_recht(self):
        nutzung, nur_pc = self.app.plugins.geraete_routen()
        for methode, pfad in (("GET", "status"), ("POST", "antwort")):
            pfad = "/api/plugin/systemwaechter/" + pfad
            self.assertFalse(geraete.darf(methode, pfad, [], nutzung, nur_pc)[0])
            self.assertFalse(geraete.darf(methode, pfad, ["einstellungen"], nutzung, nur_pc)[0])
            self.assertTrue(geraete.darf(methode, pfad, ["pc"], nutzung, nur_pc)[0])
        self.assertIs(self.app.plugins.geraete_ohne_pc()["systemwaechter_chat"], False)

    def test_skript_und_kein_widget_von_selbst(self):
        self.assertIn("/plugins/systemwaechter/web/systemwaechter.js", self.app.plugins.zentrale_skripte())
        self.assertNotIn("systemwaechter", self.app.einstellungen.wert("widgets"), "opened by a click on its bot only")


class Chat(Fall):
    def messen(self):
        self.r.add(600, "blender.exe", r"D:\Blender\blender.exe", ram=6.0, window=True)
        self.r.ram_value = (31.6, 2.0)
        self.lauf(4 * 60)

    def test_fragen_werden_erkannt(self):
        for satz in ("Warum ruckelt YouTube?", "Das Video stockt dauernd", "Warum ist mein Rechner so langsam?",
                     "Mein Internet ist heute lahm", "Was frisst meinen Arbeitsspeicher?", "Frag den Systemwächter"):
            self.assertTrue(self.modul.ASK_RE.search(satz), satz)
        for satz in ("Was hängt an der Wand?", "Wie langsam ist eine Schnecke?", "Öffne YouTube", "Wie wird das Wetter?",
                     "Erzähl mir etwas über Computer. Schnecken sind langsam."):
            self.assertFalse(self.modul.ASK_RE.search(satz), satz)

    def test_chat_bekommt_den_stand(self):
        self.messen()
        e = self.app.dienste["befehle"].erkennen("Warum ruckelt YouTube?", self.app.einstellungen.alle())
        text = "\n".join(e.kontext)
        for teil in ("SYSTEMWÄCHTER", "Blender", "Arbeitsspeicher: 2,0 GB frei", "Auffälligkeiten", "WLAN-Signal: 90 %"):
            self.assertIn(teil, text)
        self.assertEqual(e.kurz, "", "the AI has to phrase the answer")
        self.assertEqual(e.aktionen, [])

    def test_andere_saetze_unveraendert(self):
        self.messen()
        e = self.app.dienste["befehle"].erkennen("Öffne YouTube", self.app.einstellungen.alle())
        self.assertNotIn("SYSTEMWÄCHTER", "\n".join(e.kontext))
        self.app.einstellungen.aendern({"systemwaechter_chat": False})
        self.assertEqual(self.w.zur_frage("Warum ruckelt YouTube?", self.app.einstellungen.alle()), "")

    def test_cloud_ohne_programmnamen(self):
        self.messen()
        self.app.einstellungen.aendern({"anbieter": "gemini", "systemwaechter_cloud": False})
        text = self.w.zur_frage("Warum ruckelt YouTube?", self.app.einstellungen.alle())
        self.assertIn("Arbeitsspeicher knapp", text)
        self.assertNotIn("Blender", text)

    def test_werkzeug(self):
        self.messen()
        w = REGISTER["systemwaechter"]
        self.assertEqual((w.risiko, w.parameter), ("lesen", {}))
        s = self.app.einstellungen.alle()
        ktx = Kontext(self.app, s, lambda x: None, True, "")
        self.assertTrue(w.verfuegbar(ktx))
        self.assertIn("Blender", w.funktion(ktx, {}))
        ktx.s = dict(s, systemwaechter_cloud=False)
        self.assertNotIn("Blender", w.funktion(ktx, {}))
        ktx.s = dict(s, systemwaechter_chat=False)
        self.assertFalse(w.verfuegbar(ktx))
        self.assertEqual((self.r.closed, self.r.terminated), ([], []))

    def test_noch_nicht_gemessen(self):
        self.assertIn("misst gerade nicht", self.w.report())


# ------------------------------------------------------------------------------------------------------------- readers
class Leser(unittest.TestCase):
    def test_grafikkarte(self):
        self.assertEqual(messung.parse_gpu("12, 4371, 16311, 52\n"),
                         {"load": 12, "used_mb": 4371, "total_mb": 16311, "temperature": 52})
        self.assertEqual(messung.parse_gpu("[N/A], 1, 2, [N/A]")["load"], None)
        for kaputt in ("", "NVIDIA-SMI has failed", "1, 2"):
            self.assertIsNone(messung.parse_gpu(kaputt))

    def test_ki_zaehler(self):
        text = ("# HELP x\nllamacpp:prompt_tokens_total 10\nllamacpp:tokens_predicted_total 20\n"
                "llamacpp:n_decode_total 3\nllamacpp:requests_processing 1\n")
        self.assertEqual(messung.parse_metrics(text), {"counters": ("10", "20", "3"), "busy": True})
        self.assertIsNone(messung.parse_metrics("nichts")["counters"])

    def test_nie_slots(self):
        with open(os.path.join(PLUGIN, "messung.py"), encoding="utf-8") as f:
            self.assertNotIn('"/slots"', f.read(), "/slots would keep the model in the graphics card")

    def test_beenden_nur_an_einer_stelle(self):
        with open(os.path.join(PLUGIN, "modul.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("system.terminate("), 1)
        self.assertEqual(text.count("system.close_windows("), 1)
        for verboten in ("subprocess", "taskkill", "os.kill", "os.remove", "shutil.rmtree", "winreg"):
            self.assertNotIn(verboten, text)

    def test_oberflaeche_ohne_html(self):
        with open(os.path.join(PLUGIN, "web", "systemwaechter.js"), encoding="utf-8") as f:
            js = f.read()
        for verboten in ("innerHTML", "insertAdjacentHTML", "eval(", "new Function", "/api/freigabe"):
            self.assertNotIn(verboten, js)
        self.assertIn("Ja, machen", js)
        self.assertIn("Nein, lassen", js)
        self.assertIn("{ aufKlick: true }", js)
        self.assertNotIn("J.toast(\"Systemwächter", js, "news only light the dot on the bot")

    @unittest.skipUnless(NODE, "node ist nicht installiert")
    def test_bot_und_punkt(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "systemwaechter_bot.js")], capture_output=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))

    @unittest.skipUnless(NODE, "node ist nicht installiert")
    def test_skripte_gueltig(self):
        for datei in (os.path.join(PLUGIN, "web", "systemwaechter.js"), os.path.join(WURZEL, "web", "app", "widgets.js"),
                      os.path.join(WURZEL, "web", "app", "bots-umlauf.js")):
            r = subprocess.run([NODE, "--check", datei], capture_output=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))

    @unittest.skipUnless(os.name == "nt", "nur Windows")
    def test_echte_prozessliste_nur_lesen(self):
        system = messung.System()
        eigene = next(p for p in system.processes() if p.pid == os.getpid())
        self.assertEqual(eigene.name.lower(), os.path.basename(system.path(eigene)).lower())
        self.assertGreater(eigene.ram, 1024 * 1024)
        self.assertLess(abs(time.time() - eigene.created), 3600)
        self.assertIn("python", system.command_line(eigene).lower())
        self.assertIsNotNone(system.windows())

    @unittest.skipUnless(os.name == "nt", "nur Windows")
    def test_beenden_prueft_den_prozess(self):
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            system = messung.System()
            p = next(x for x in system.processes() if x.pid == kind.pid)
            path = system.path(p)
            falsch = Proc(p.pid, p.parent, p.name, p.created - 100)          # another process with the same number
            self.assertFalse(system.terminate(falsch, path))
            self.assertFalse(system.terminate(p, r"C:\anderes\programm.exe"))
            self.assertIsNone(kind.poll())
            self.assertTrue(system.terminate(p, path))
            kind.wait(10)
        finally:
            if kind.poll() is None:
                kind.kill()


if __name__ == "__main__":
    unittest.main()
