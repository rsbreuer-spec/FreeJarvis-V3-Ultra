"""Start/stop scripts in dienst/: one set of llama-server options, harmless autostart, launcher."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helfer import WURZEL

sys.path.insert(0, os.path.join(WURZEL, "dienst"))
import jarvis_dienst  # noqa: E402

SKRIPTE = ("jarvis-config.ps1", "jarvis-start.ps1", "jarvis-stopp.ps1", "jarvis-start.vbs")


def lesen(*teile):
    with open(os.path.join(WURZEL, *teile), encoding="utf-8-sig") as f:
        return f.read()


class DienstTest(unittest.TestCase):
    def test_startoptionen_ueberall_gleich(self):
        konfig = re.search(r"BonsaiArgumente\s*=\s*'([^']+)'", lesen("dienst", "jarvis-config.ps1")).group(1).split()
        quelle = lesen("plugins", "lokalki", "modul.py")
        block = re.search(r"STANDARD_ARGS = \((.*?)\)\n", quelle, re.S).group(1)
        plugin = "".join(re.findall(r'"([^"]*)"', block)).split()
        bonsai = [c for c in json.loads(lesen(".claude", "launch.json"))["configurations"] if c["name"] == "bonsai"][0]
        args = bonsai["runtimeArgs"]
        launch = args[args.index("-ngl"):]
        self.assertEqual(konfig, plugin)
        self.assertEqual(launch, plugin)
        self.assertEqual(plugin[plugin.index("-c") + 1], "98304")
        self.assertIn("--metrics", plugin)

    def test_bild_modul_ueberall_gleich(self):
        text = lesen("dienst", "jarvis-config.ps1")
        konfig = re.search(r"BonsaiBildArgumente\s*=\s*'([^']+)'", text).group(1)
        datei = re.search(r"BonsaiBildModul\s*=\s*'([^']*)'", text).group(1)
        plugin = re.search(r'BILD_ARGS = "([^"]+)"', lesen("plugins", "lokalki", "modul.py")).group(1)
        self.assertEqual(konfig, plugin)
        bonsai = [c for c in json.loads(lesen(".claude", "launch.json"))["configurations"] if c["name"] == "bonsai"][0]
        args = bonsai["runtimeArgs"]
        self.assertEqual(args[args.index("--mmproj"):args.index("-ngl")], ["--mmproj", datei] + plugin.split())

    def test_skripte_nur_ascii(self):
        for name in SKRIPTE:
            with open(os.path.join(WURZEL, "dienst", name), "rb") as f:
                f.read().decode("ascii")

    def test_modellpfade_nur_in_der_konfiguration(self):
        for name in SKRIPTE[1:]:
            self.assertNotIn("KI-Modelle", lesen("dienst", name), name)

    def test_autostart_nur_im_autostart_ordner(self):
        s = lesen("dienst", "jarvis-start.ps1")
        self.assertIn('GetFolderPath("Startup")', s)
        for verboten in ("HKLM", "HKCU", "CurrentVersion\\Run", "ScheduledTask", "schtasks", "New-Service", "RunAs",
                         "Set-ExecutionPolicy"):
            self.assertNotIn(verboten, s)

    @unittest.skipUnless(shutil.which("powershell"), "Windows PowerShell only")
    def test_powershell_syntax(self):
        for name in SKRIPTE[:3]:
            pfad = os.path.join(WURZEL, "dienst", name).replace("'", "''")
            befehl = ("$f = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, "
                      "[ref]$f); $f | ForEach-Object { $_.ToString() }; exit $f.Count" % pfad)
            r = subprocess.run(["powershell", "-NoProfile", "-Command", befehl], capture_output=True, timeout=60)
            self.assertEqual(r.returncode, 0, name + ": " + r.stdout.decode("utf-8", "replace"))

    def test_starter_schreibt_protokoll(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-dienst-")
        self.addCleanup(shutil.rmtree, ordner, True)
        with mock.patch.object(jarvis_dienst.subprocess, "call", return_value=0) as call:
            self.assertEqual(jarvis_dienst.main(["--port", "5099"], wurzel=ordner), 0)
        self.assertEqual(call.call_args[0][0][1:], ["-m", "jarvis", "--kein-browser", "--port", "5099"])
        self.assertEqual(call.call_args[1]["cwd"], ordner)
        self.assertTrue(os.path.isfile(os.path.join(ordner, "daten", "jarvis.log")))


if __name__ == "__main__":
    unittest.main()
