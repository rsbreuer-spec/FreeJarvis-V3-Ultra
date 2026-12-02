# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugin „Leitstand“: only what is in the sidebar of the Claude desktop app (its session list in a temporary folder,
never the real one): archived sessions and sessions the app does not list are left out, one row per app session
even with several transcripts, the app's title, Temp and scratchpad folders never count, worktrees belong to their
repository. And the page index.html is part of the plugin."""
import json
import os
import shutil
import tempfile
import time

from test_leitstand import WURZEL, Fall
from test_leitstand_sitzungen import Sitzungen as _Vorlage

ORT = r"E:\Claude Code\Eigene Projekte\FreeJarvisV3Ultra"


class Seitenleiste(Fall):
    datei = _Vorlage.datei

    def setUp(self):
        super().setUp()
        self.app_dir = tempfile.mkdtemp(prefix="leitstand-app-")
        self.ls.leiste = self.modul.Seitenleiste([self.app_dir])
        self.ls.leiste.PAUSE_S = 0

    def tearDown(self):
        shutil.rmtree(self.app_dir, ignore_errors=True)
        super().tearDown()

    def app_sitzung(self, lid, cli, titel="", ort=ORT, archiviert=False, alter=60, letzte=None, mehr=None):
        """A session file of the desktop app; everything but the few fields read is noise that must stay out."""
        d = {"sessionId": lid, "cliSessionId": cli, "cwd": ort, "originCwd": ort, "createdAt": (time.time() - 7200) * 1000,
             "lastActivityAt": (time.time() - alter) * 1000, "isArchived": archiviert, "title": titel,
             "postTurnSummary": {"text": "GEHEIM-ZUSAMMENFASSUNG"}, "lastAssistantCliSessionId": letzte or cli}
        d.update(mehr or {})
        with open(os.path.join(self.app_dir, lid + ".json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def zeilen(self):
        st = self.ls.status()
        return {p["name"]: [(s["id"], s["titel"]) for s in p["sitzungen"] + p["aeltere"]] for p in st["projekte"]}

    def test_nur_sichtbare_sessions(self):
        self.datei("cli-sichtbar", titel="Alter Titel im Transkript")
        self.datei("cli-archiv", titel="Archiviert")
        self.datei("cli-archiv-idx", titel="Archiviert über die Liste")
        self.datei("cli-fremd", titel="Nur im Terminal, nicht in der App")
        self.app_sitzung("local_a", "cli-sichtbar", titel="Leitstand überarbeiten")
        self.app_sitzung("local_b", "cli-archiv", archiviert=True)
        self.app_sitzung("local_c", "cli-archiv-idx")
        with open(os.path.join(self.app_dir, "archived-sessions.idx"), "w", encoding="utf-8") as f:
            json.dump({"v": 1, "archived": ["local_c"]}, f)
        self.ls.aufnehmen("claude-code", {"v": 1, "art": "wartet", "sitzung": "cli-archiv", "quelle": "hook",
                                          "projekt": "FreeJarvisV3Ultra", "ort": ORT, "daten": {"grund": "x"}})
        self.assertEqual(self.zeilen(), {"FreeJarvisV3Ultra": [("claude-code/local_a", "Leitstand überarbeiten")]})
        st = self.ls.status()
        self.assertEqual((st["wartend"], st["gebraucht"]), (0, []), "an archived session does not need the user")
        self.assertNotIn("GEHEIM", json.dumps(st, ensure_ascii=False) + self.ls.bericht())

    def test_eine_zeile_auch_mit_zwei_transkripten(self):
        self.datei("alt-1", titel="x", alter=3600)
        self.datei("neu-2", titel="y")
        self.app_sitzung("local_z", "alt-1", titel="Mail-Bot", letzte="neu-2")
        self.ls.aufnehmen("claude-code", {"v": 1, "art": "start", "sitzung": "neu-2", "quelle": "mcp",
                                          "projekt": "FreeJarvisV3Ultra", "ort": ORT, "daten": {"aufgabe": "Postfach"}})
        st = self.ls.status()
        rows = [s for p in st["projekte"] for s in p["sitzungen"]]
        self.assertEqual([(s["id"], s["titel"], s["aufgabe"], s["zustand"]) for s in rows],
                         [("claude-code/local_z", "Mail-Bot", "Postfach", "arbeitet")])

    def test_ohne_transkript_aus_der_app(self):
        self.app_sitzung("local_m", "cli-weg", titel="MPS: Kontaktformular", ort=r"E:\Claude Code\Kunden\MPS PROJEKT",
                 alter=3 * 86400)
        self.app_sitzung("local_uralt", "cli-uralt", titel="Uralt", alter=30 * 86400)
        p = {x["name"]: x for x in self.ls.status()["projekte"]}
        self.assertEqual(list(p), ["MPS PROJEKT"])
        self.assertEqual([s["titel"] for s in p["MPS PROJEKT"]["aeltere"]], ["MPS: Kontaktformular"])
        self.assertTrue(p["MPS PROJEKT"]["ruhig"])

    def test_temp_und_scratchpad_zaehlen_nie(self):
        tmp = os.path.join(tempfile.gettempdir(), "claude", "x", "scratchpad", "e2e", "wegwerf", "DemoShop")
        self.datei("t-1", ort=tmp, titel="DemoShop")
        self.datei("t-2", ort=r"C:\Users\x\AppData\Local\Temp", titel="Temp")
        self.datei("t-3", ort=r"C:\Users\x\AppData\Local\Claude-Data\c\scratch-workspaces\a\b", titel="Scratch")
        self.datei("w-1", ort=r"C:\Users\x\Lumora\.claude\worktrees\bold-shaw-4df5a1", titel="Glas")
        for lid, cli in (("local_1", "t-1"), ("local_2", "t-2"), ("local_3", "t-3"), ("local_4", "w-1")):
            self.app_sitzung(lid, cli, ort="")                  # the folder from the transcript
        self.ls.aufnehmen("antigravity", {"v": 1, "art": "start", "sitzung": "ag-1", "quelle": "hook",
                                          "projekt": "Temp", "ort": r"C:\Users\x\AppData\Local\Temp"})
        self.ls.aufnehmen("antigravity", {"v": 1, "art": "start", "sitzung": "ag-2", "quelle": "hook",
                                          "projekt": "Shop", "ort": r"E:\Projekte\Shop"})
        self.assertEqual(self.zeilen(), {"Lumora": [("claude-code/local_4", "Glas")],
                                         "Shop": [("antigravity/ag-2", "Session seit " + self.modul.uhr(time.time()))]})
        f = self.modul.ist_wegwerf
        self.assertTrue(f(tmp))
        self.assertFalse(f(ORT))
        self.assertFalse(f(""))

    def test_ohne_app_bleibt_alles_wie_bisher(self):
        self.ls.leiste = self.modul.Seitenleiste([os.path.join(self.app_dir, "gibtsnicht")])
        self.datei("frei", titel="Terminal-Session")
        self.assertEqual(self.zeilen(), {"FreeJarvisV3Ultra": [("claude-code/frei", "Terminal-Session")]})

    def test_geaenderte_app_datei_wird_neu_gelesen(self):
        self.datei("cli-1", titel="t")
        self.app_sitzung("local_q", "cli-1", titel="Erst")
        self.assertEqual(self.zeilen()["FreeJarvisV3Ultra"][0][1], "Erst")
        time.sleep(0.02)
        self.app_sitzung("local_q", "cli-1", titel="Dann archiviert", archiviert=True, mehr={"x": 1})
        self.assertEqual(self.zeilen(), {})


class Seite(Fall):
    def test_eigene_seite(self):
        with open(os.path.join(WURZEL, "plugins", "leitstand", "plugin.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual(m["seite"], "index.html")
        self.assertEqual(m["zentrale"], ["ansicht.js", "leitstand.js"])
        s, _, roh = self.roh("GET", "/plugins/leitstand/web/index.html")
        self.assertEqual(s, 200)
        html = roh if isinstance(roh, str) else roh.decode("utf-8")
        for teil in ("/plugins/leitstand/web/ansicht.js", "/plugins/leitstand/web/seite.js", 'id="projekte"',
                     'data-filter="ruhend"', "← Zentrale"):
            self.assertIn(teil, html)
        self.assertNotIn("<script>", html, "no inline script (CSP)")


del Fall, _Vorlage

if __name__ == "__main__":
    import unittest
    unittest.main()
