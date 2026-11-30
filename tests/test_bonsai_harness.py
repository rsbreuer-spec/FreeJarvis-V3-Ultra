"""Bonsai-Harness launcher (dienst/bonsai-harness.ps1): environment only for its own process, own Claude Code
configuration folder, one new window. Nothing is started for real."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helfer import WURZEL

SKRIPT = os.path.join(WURZEL, "dienst", "bonsai-harness.ps1")
VBS = os.path.join(WURZEL, "dienst", "bonsai-harness.vbs")
MODELL_VARIABLEN = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                    "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL", "ANTHROPIC_SMALL_FAST_MODEL",
                    "CLAUDE_CODE_SUBAGENT_MODEL")


def _ps(text):
    return "'" + text.replace("'", "''") + "'"


class HarnessDateienTest(unittest.TestCase):
    def test_nur_ascii(self):
        for pfad in (SKRIPT, VBS):
            with open(pfad, "rb") as f:
                f.read().decode("ascii")

    def test_nichts_dauerhaftes(self):
        with open(SKRIPT, encoding="ascii") as f:
            s = f.read()
        for verboten in ("SetEnvironmentVariable", "setx", "HKCU", "HKLM", "ScheduledTask", "Set-ExecutionPolicy",
                         "--dangerously-skip-permissions", "bypassPermissions"):
            self.assertNotIn(verboten, s)


@unittest.skipUnless(shutil.which("powershell"), "Windows PowerShell only")
class HarnessSkriptTest(unittest.TestCase):
    def setUp(self):
        self.heim = tempfile.mkdtemp(prefix="jarvis-harness-")
        self.addCleanup(shutil.rmtree, self.heim, True)

    def ausfuehren(self, befehl):
        umgebung = dict(os.environ, USERPROFILE=self.heim, ANTHROPIC_API_KEY="sk-echt", CLAUDE_CODE_OAUTH_TOKEN="echt",
                        CLAUDE_CODE_USE_BEDROCK="1", ANTHROPIC_BASE_URL="https://example.invalid", CLAUDECODE="1")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", befehl],
                           capture_output=True, timeout=120, env=umgebung)
        aus = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, aus + r.stderr.decode("utf-8", "replace"))
        return aus

    def test_syntax(self):
        befehl = ("$f = $null; [void][System.Management.Automation.Language.Parser]::ParseFile(%s, [ref]$null, "
                  "[ref]$f); $f | ForEach-Object { $_.ToString() }; exit $f.Count" % _ps(SKRIPT))
        self.ausfuehren(befehl)

    def test_umgebung_zeigt_nur_auf_bonsai(self):
        aus = self.ausfuehren(
            ". %s; Set-BonsaiUmgebung; $h = @{}; Get-ChildItem env: | Where-Object { $_.Name -match "
            "'^(ANTHROPIC|CLAUDE|DISABLE|ENABLE|API_TIMEOUT)' } | ForEach-Object { $h[$_.Name] = $_.Value }; "
            "$h['ARGUMENTE'] = (Get-ClaudeArgumente) -join ' '; $h | ConvertTo-Json -Compress" % _ps(SKRIPT))
        u = json.loads(aus.strip().splitlines()[-1])
        self.assertEqual(u["ANTHROPIC_BASE_URL"], "http://127.0.0.1:8080")
        self.assertTrue(u["ANTHROPIC_AUTH_TOKEN"])
        for name in MODELL_VARIABLEN:
            self.assertEqual(u[name], "bonsai-2.5-27b", name)
        for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDECODE"):
            self.assertNotIn(name, u)
        self.assertEqual(os.path.normcase(u["CLAUDE_CONFIG_DIR"]),
                         os.path.normcase(os.path.join(self.heim, ".claude-bonsai")))
        self.assertEqual(u["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "98304")
        for name in ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING",
                     "DISABLE_AUTOUPDATER"):
            self.assertEqual(u[name], "1", name)
        self.assertIn("-mid_conv_system", u["CLAUDE_CODE_MODEL_CAPABILITIES"])
        self.assertIn("--strict-mcp-config", u["ARGUMENTE"])

    def test_eigene_einstellungen_werden_nicht_ueberschrieben(self):
        datei = os.path.join(self.heim, ".claude-bonsai", "settings.json")
        befehl = ". %s; Set-BonsaiUmgebung; Initialize-BonsaiEinstellungen" % _ps(SKRIPT)
        self.ausfuehren(befehl)
        with open(datei, encoding="utf-8") as f:
            s = json.load(f)
        self.assertTrue(s["skipWebFetchPreflight"])
        self.assertTrue(s["claudeMdExcludes"][0].endswith("/.claude/**"))
        with open(datei, "w", encoding="utf-8") as f:
            f.write('{"eigen": 1}')
        self.ausfuehren(befehl)
        with open(datei, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"eigen": 1})
        self.assertFalse(os.path.exists(os.path.join(self.heim, ".claude")))

    def test_oeffnet_ein_fenster_und_legt_die_werkstatt_an(self):
        # a function named like the cmdlet replaces it, so no window opens
        aus = self.ausfuehren(
            "function Start-Process { param($FilePath, $ArgumentList, $WorkingDirectory) "
            "Write-Output ('START ' + $FilePath + ' ' + $ArgumentList) }; & %s" % _ps(SKRIPT))
        starts = [z for z in aus.splitlines() if z.startswith("START ")]
        self.assertEqual(len(starts), 1, aus)
        self.assertIn("-ImFenster", starts[0])
        self.assertNotIn("-Chat", starts[0])
        self.assertTrue(os.path.isdir(os.path.join(self.heim, "Bonsai-Werkstatt")))


if __name__ == "__main__":
    unittest.main()
