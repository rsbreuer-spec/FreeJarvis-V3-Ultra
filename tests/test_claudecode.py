"""Tests for the Claude Code plugin (plugins/claudecode): project list/status and the headless CLI call."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helfer import WURZEL

from jarvis.agenten.werkzeuge import WerkzeugFehler

PLUGIN = os.path.join(WURZEL, "plugins", "claudecode", "modul.py")


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_claudecode_test", PLUGIN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Ktx(object):
    def __init__(self, s):
        self.s = s


class ClaudeCodeTest(unittest.TestCase):
    def setUp(self):
        self.m = _modul()
        self.wurzel = tempfile.mkdtemp(prefix="jarvis-projekte-")
        for n in ("MPS Webseite", "SEO Dashboard", "_to_delete", "Lumora-rc54-wt"):
            os.makedirs(os.path.join(self.wurzel, n))
        with open(os.path.join(self.wurzel, "MPS Webseite", "TASKS.md"), "w", encoding="utf-8") as f:
            f.write("Stand: 20.11.2026\n## Offen\n- [ ] Kontaktformular testen\n- [ ] SEO-Titel\n- [x] Logo\n")
        self.s = {"claudecode_ordner": self.wurzel + "\n" + os.path.join(self.wurzel, "gibtsnicht"),
                  "claudecode_pfad": "", "claudecode_minuten": 1, "claudecode_an": True}
        self.ktx = Ktx(self.s)

    def tearDown(self):
        shutil.rmtree(self.wurzel, True)

    def test_liste_ohne_versteckte(self):
        t = self.m.projekte_liste(self.ktx, {})
        self.assertIn("MPS Webseite: 2 offen, 1 erledigt", t)
        self.assertIn("SEO Dashboard: keine TASKS.md", t)
        self.assertNotIn("_to_delete", t)
        self.assertNotIn("-wt", t)

    def test_stand_und_suche(self):
        t = self.m.projekt_stand(self.ktx, {"projekt": "mps"})
        self.assertIn("Stand: 20.11.2026", t)
        self.assertIn("- Kontaktformular testen", t)
        with self.assertRaises(WerkzeugFehler):
            self.m.projekt_stand(self.ktx, {"projekt": "gibt es nicht"})
        with self.assertRaises(WerkzeugFehler):
            self.m.projekt_stand(self.ktx, {"projekt": "../.."})

    def test_claude_plan_modus_und_fortsetzen(self):
        prog = os.path.join(self.wurzel, "claude.exe")
        open(prog, "w").close()
        self.s["claudecode_pfad"] = prog
        aufrufe = []

        def fake(befehl, ordner, sek):
            aufrufe.append((befehl, ordner))
            return 0, json.dumps({"result": "Plan: erst Formular, dann SEO.", "session_id": "abc", "is_error": False})
        with mock.patch.object(self.m, "ausfuehren", fake):
            t = self.m.claude_code_fragen(self.ktx, {"projekt": "MPS", "frage": "Was als Nächstes?"})
            self.m.claude_code_fragen(self.ktx, {"projekt": "MPS", "frage": "Und dann?", "weiter": "ja"})
        self.assertIn("Plan: erst Formular", t)
        befehl, ordner = aufrufe[0]
        self.assertEqual(ordner, os.path.join(self.wurzel, "MPS Webseite"))
        self.assertEqual(befehl[befehl.index("--permission-mode") + 1], "plan")
        self.assertNotIn("--resume", befehl)
        self.assertEqual(aufrufe[1][0][-2:], ["--resume", "abc"])

    def test_nicht_angemeldet(self):
        prog = os.path.join(self.wurzel, "claude.exe")
        open(prog, "w").close()
        self.s["claudecode_pfad"] = prog
        with mock.patch.object(self.m, "ausfuehren",
                               return_value=(1, json.dumps({"is_error": True, "result": "Not logged in · Please run /login"}))):
            t = self.m.claude_code_fragen(self.ktx, {"projekt": "SEO", "frage": "x"})
        self.assertTrue(t.startswith("NICHT AUSGEFÜHRT"))
        self.assertIn("/login", t)

    def test_falsches_programm_abgelehnt(self):
        boese = os.path.join(self.wurzel, "cmd.exe")
        open(boese, "w").close()
        self.s["claudecode_pfad"] = boese
        self.assertEqual(self.m.claude_programm(self.s), "")


if __name__ == "__main__":
    unittest.main()
