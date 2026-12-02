# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugin „Leitstand“: Claude Code sessions found from their own files (a temporary folder, never the real
~/.claude), joined with hook and MCP reports per session id, the view per project, the cleanup of test reports and
the concrete reason when nothing is to be seen."""
import json
import os
import subprocess
import sys
import time

from test_leitstand import PAKET, Fall

GEHEIM = "GEHEIMER-PROMPT-TEXT"
ORT = r"E:\Claude Code\Eigene Projekte\FreeJarvisV3Ultra"


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


class Sitzungen(Fall):
    def datei(self, sid, ort=ORT, titel=None, start=None, alter=0, ordner="E--Claude-Code-Eigene-Projekte-X", mehr=()):
        """A session file shaped like Claude Code's: prompt texts in it must never come out."""
        start = time.time() - 3600 if start is None else start
        d = os.path.join(self.claude, ordner)
        os.makedirs(d, exist_ok=True)
        zeilen = [{"type": "queue-operation", "operation": "enqueue", "timestamp": _iso(start), "sessionId": sid,
                   "content": GEHEIM + ' "cwd":"C:\\falsch"'},
                  {"type": "user", "cwd": ort, "sessionId": sid, "timestamp": _iso(start + 1),
                   "message": {"role": "user", "content": GEHEIM + ' {"type":"custom-title","customTitle":"Falle"}'}},
                  {"type": "last-prompt", "lastPrompt": GEHEIM, "sessionId": sid}]
        if titel:
            zeilen.append({"type": "custom-title", "customTitle": titel, "sessionId": sid})
        zeilen += list(mehr)
        pfad = os.path.join(d, sid + ".jsonl")
        with open(pfad, "w", encoding="utf-8") as f:
            for z in zeilen:
                f.write(json.dumps(z, ensure_ascii=False, separators=(",", ":")) + "\n")
        t = time.time() - alter
        os.utime(pfad, (t, t))
        return pfad

    def alle(self):
        return [s for p in self.ls.status()["projekte"] for s in p["sitzungen"] + p["aeltere"]]

    def test_zeiten_mit_datum_wenn_nicht_von_heute(self):
        uhr = self.modul.uhr
        jetzt = time.mktime((2026, 12, 2, 9, 30, 0, 0, 0, -1))
        zeit = lambda *t: time.mktime(t + (0, 0, -1))   # noqa: E731
        self.assertEqual(uhr(zeit(2026, 12, 2, 0, 5, 0), jetzt), "00:05")
        self.assertEqual(uhr(zeit(2026, 12, 1, 12, 28, 0), jetzt), "gestern 12:28", "less than 24 h, but yesterday")
        self.assertEqual(uhr(zeit(2026, 11, 30, 23, 59, 0), jetzt), "30.11. 23:59")
        self.assertEqual(uhr(zeit(2025, 12, 1, 8, 0, 0), jetzt), "01.12.2025 08:00")
        self.assertEqual(uhr(zeit(2027, 1, 1, 0, 30, 0), zeit(2027, 1, 1, 9, 0, 0)), "00:30")
        self.assertEqual(uhr(zeit(2026, 12, 31, 18, 0, 0), zeit(2027, 1, 1, 9, 0, 0)), "gestern 18:00", "over a new year")
        self.assertEqual(self.modul.vor(zeit(2026, 12, 1, 12, 28, 0), jetzt), "gestern 12:28", "the project line too")
        self.assertEqual(self.modul.vor(jetzt - 3 * 3600, jetzt), "vor 3 h")

    def test_findet_sessions_ohne_meldung_und_liest_keine_inhalte(self):
        self.datei("aaaa-1", titel="Leitstand überarbeiten")
        self.datei("aaaa-2", alter=600, start=time.time() - 7200)
        st = self.ls.status()
        self.assertEqual([p["name"] for p in st["projekte"]], ["FreeJarvisV3Ultra"])
        rows = {s["id"]: s for s in st["projekte"][0]["sitzungen"]}
        self.assertEqual((rows["claude-code/aaaa-1"]["titel"], rows["claude-code/aaaa-1"]["zustand"]),
                         ("Leitstand überarbeiten", "aktiv"))
        self.assertTrue(rows["claude-code/aaaa-1"]["eigener_titel"])
        ohne = rows["claude-code/aaaa-2"]
        self.assertEqual((ohne["titel"], ohne["zustand"], ohne["eigener_titel"]),
                         ("Session seit " + self.modul.uhr(time.time() - 7200), "ruht", False))
        self.assertEqual(ohne["zuletzt"], "vor 10 min")
        alles = json.dumps(st, ensure_ascii=False) + self.ls.bericht()
        for falle in (GEHEIM, "Falle", "falsch"):
            self.assertNotIn(falle, alles)
        self.assertFalse(os.path.exists(os.path.join(self.daten, "leitstand.json")), "found sessions are not stored")

    def test_neuester_titel_und_grosse_dateien(self):
        s = self.ls.suche
        s.KOPF, s.ENDE, s.STUECK = 4096, 2048, 1000
        fuell = [{"type": "assistant", "sessionId": "gross", "message": {"content": GEHEIM + "x" * 300}}] * 40
        pfad = self.datei("gross", titel="Alter Titel", mehr=fuell + [{"type": "custom-title", "customTitle": "Neu",
                                                                      "sessionId": "gross"}])
        self.assertGreater(os.path.getsize(pfad), s.KOPF + s.ENDE)
        e = s.finden()[0]
        self.assertEqual((e["cwd"], e["titel"]), (ORT, "Neu"))
        with open(pfad, "a", encoding="utf-8") as f:                    # the session goes on: only the new part
            f.write(json.dumps({"type": "custom-title", "customTitle": "Noch neuer", "sessionId": "gross"},
                               separators=(",", ":")) + "\n")
        self.assertEqual(s.finden()[0]["titel"], "Noch neuer")
        self.assertEqual(s.finden()[0]["cwd"], ORT)

    def test_worktree_zaehlt_zum_projekt_und_alte_sessions_klappen_weg(self):
        self.datei("w-1", ort=r"C:\Users\x\projects\Lumora\.claude\worktrees\bold-shaw-4df5a1", titel="Glas")
        self.datei("w-2", ort=r"C:\Users\x\projects\Lumora", alter=30 * 3600, start=time.time() - 40 * 3600)
        self.datei("m-1", ort=r"E:\Claude Code\Kunden\MPS Webseite Projekt", alter=50 * 3600,
                   start=time.time() - 60 * 3600)
        st = self.ls.status()
        p = {x["name"]: x for x in st["projekte"]}
        self.assertEqual([x["id"] for x in p["Lumora"]["sitzungen"]], ["claude-code/w-1"])
        self.assertEqual([x["id"] for x in p["Lumora"]["aeltere"]], ["claude-code/w-2"])
        self.assertFalse(p["Lumora"]["ruhig"])
        self.assertTrue(p["MPS Webseite Projekt"]["ruhig"])
        self.assertEqual(st["projekte"][-1]["name"], "MPS Webseite Projekt")
        self.assertIn("Ruhende Projekte (über 24 h nichts): MPS Webseite Projekt", self.ls.bericht())

    def test_hook_und_mcp_landen_in_derselben_session(self):
        self.datei("sess-1", titel="Mail-Bot", alter=200)
        self.datei("sess-2", titel="Wetter", alter=200)
        n = lambda art, sid, quelle, daten=None: {"v": 1, "art": art, "sitzung": sid, "quelle": quelle,  # noqa: E731
                                                  "projekt": "FreeJarvisV3Ultra", "ort": ORT, "daten": daten or {}}
        self.ls.aufnehmen("claude-code", n("start", "sess-1", "hook"))
        self.ls.aufnehmen("claude-code", n("start", "sess-1", "mcp", {"aufgabe": "Postfach lesen"}))
        self.ls.aufnehmen("claude-code", n("naechster_schritt", "sess-1", "mcp", {"text": "Tests schreiben"}))
        self.ls.aufnehmen("claude-code", n("wartet", "sess-1", "hook", {"grund": "Freigabe für Bash"}))
        self.ls.aufnehmen("claude-code", n("start", "sess-2", "hook"))           # another session, same folder
        rows = self.alle()
        self.assertEqual(sorted(r["id"] for r in rows), ["claude-code/sess-1", "claude-code/sess-2"], "no row twice")
        r = rows[0]
        self.assertEqual((r["id"], r["titel"], r["zustand"], r["grund"], r["aufgabe"], r["naechste"]),
                         ("claude-code/sess-1", "Mail-Bot", "wartet", "Freigabe für Bash", "Postfach lesen",
                          ["Tests schreiben"]))
        st = self.ls.status()
        self.assertEqual((st["wartend"], st["offen"]), (1, 0))
        self.assertEqual([(g["art"], g["titel"], g["grund"]) for g in st["gebraucht"]],
                         [("wartet", "Mail-Bot", "Freigabe für Bash")])
        self.assertTrue(st["projekte"][0]["braucht_dich"])
        self.assertEqual(sorted(self.ls.laeufe["claude-code/sess-1"]["quellen"]), ["hook", "mcp"])
        self.assertIn("Session »Mail-Bot« wartet seit", self.ls.bericht())
        # answered in the tool (no hook for that): the file goes on, the session works again
        self.ls.laeufe["claude-code/sess-1"]["zuletzt"] -= 120
        os.utime(os.path.join(self.claude, "E--Claude-Code-Eigene-Projekte-X", "sess-1.jsonl"))
        self.assertEqual(next(r for r in self.alle() if r["id"] == "claude-code/sess-1")["zustand"], "arbeitet")

    def test_alter_mcp_server_ohne_session_id(self):
        self.datei("einzig", titel="Einzige Session")
        self.ls.aufnehmen("claude-code", {"v": 1, "art": "start", "sitzung": "mcp-abc", "quelle": "mcp",
                                          "projekt": "FreeJarvisV3Ultra", "ort": ORT, "daten": {"aufgabe": "Umbau"}})
        rows = self.alle()
        self.assertEqual([(r["id"], r["aufgabe"]) for r in rows], [("claude-code/einzig", "Umbau")])

    def test_testmeldungen_fliegen_raus(self):
        self.ls.aufnehmen("claude-code", {"v": 1, "art": "start", "sitzung": "echt", "projekt": "P"})
        with open(os.path.join(self.daten, "leitstand.json"), encoding="utf-8") as f:
            roh = json.load(f)
        for sid, projekt in (("test-a6d2c2", "Leitstand-Test"), ("probe-ralph", "FreeJarvisV3Ultra")):
            k = "claude-code/" + sid
            roh["laeufe"][k] = dict(roh["laeufe"]["claude-code/echt"], id=k, projekt=projekt)
            roh["verlauf"].append({"zeit": time.time(), "projekt": projekt, "lauf": k, "werkzeug": "claude-code",
                                   "art": "fortschritt", "text": "Testmeldung von leitstand_melden"})
        with open(os.path.join(self.daten, "leitstand.json"), "w", encoding="utf-8") as f:
            json.dump(roh, f)
        ls = self.modul.Leitstand(self.app, claude_ordner=self.claude, app_ordner=[],
                                  antigravity=os.path.join(self.claude, "ag", "conversation_summaries.db"))
        self.assertEqual(sorted(ls.laeufe), ["claude-code/echt"])
        with open(os.path.join(self.daten, "leitstand.json"), encoding="utf-8") as f:
            gespeichert = f.read()
        self.assertNotIn("Leitstand-Test", gespeichert)
        self.assertNotIn("probe-ralph", gespeichert)
        # an older sender's test report is dropped, a new one is only confirmed
        self.assertFalse(ls.aufnehmen("claude-code", {"v": 1, "art": "fortschritt", "sitzung": "test-1",
                                                      "projekt": "Leitstand-Test", "daten": {"text": "x"}}))
        self.app.dienste["leitstand"] = ls
        s, _, r = self.melde("test")
        self.assertEqual((s, r.get("test")), (200, True))
        self.assertEqual(sorted(ls.laeufe), ["claude-code/echt"])
        self.app.dienste["leitstand"] = self.ls

    def test_testbefehl_hinterlaesst_nichts(self):
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(PAKET, "leitstand_melden.py"), "test",
                            "--werkzeug", "claude-code"], capture_output=True, text=True, encoding="utf-8",
                           env=self.env(), timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ok"), r.stderr)
        self.assertEqual(self.ls.status()["projekte"], [])
        self.assertEqual(self.ls.laeufe, {})
        self.assertIsNotNone(self.ls.schluessel.werkzeuge["claude-code"]["zuletzt"], "the key counts as used")
        aus = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(PAKET, "leitstand_melden.py"), "test"],
                             capture_output=True, text=True, encoding="utf-8", timeout=60,
                             env=self.env(LEITSTAND_URL="http://127.0.0.1:9/api/plugin/leitstand/meldung"))
        self.assertEqual(aus.returncode, 1)
        self.assertIn("nicht erreichbar", aus.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "puffer.jsonl")), "a test is not sent later")

    def test_mcp_meldet_mit_der_session_id_von_claude_code(self):
        zeilen = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                  {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                   "params": {"name": "melde_start", "arguments": {"aufgabe": "Über MCP"}}}]
        self.datei("cc-77", ort=self.ordner, titel="Mit MCP")
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(PAKET, "leitstand_mcp.py")],
                           input="\n".join(json.dumps(z) for z in zeilen) + "\n", capture_output=True, text=True,
                           encoding="utf-8", env=self.env(CLAUDE_CODE_SESSION_ID="cc-77"), timeout=60, cwd=self.ordner)
        self.assertIn("Gemeldet.", r.stdout, r.stderr)
        self.assertEqual(list(self.ls.laeufe), ["claude-code/cc-77"])
        self.assertEqual([(x["titel"], x["aufgabe"]) for x in self.alle()], [("Mit MCP", "Über MCP")])

    def test_leere_ansicht_nennt_den_grund(self):
        self.ls.schluessel.loeschen("claude-code")
        weg = os.path.join(self.claude, "gibtsnicht")
        self.ls.suche = self.modul.Dateisuche(weg)
        h = self.ls.status()["hinweis"]
        self.assertIn("gibtsnicht", h)
        self.assertIn("gibt es nicht", h)
        self.assertIn("Noch kein Werkzeug hat einen Schlüssel", h)
        self.ls.suche = self.modul.Dateisuche(self.claude)
        self.ls.schluessel.neu("codex", time.time())
        h = self.ls.status()["hinweis"]
        self.assertIn("keine Session der letzten 7 Tage", h)
        self.assertIn("Schlüssel für Codex ist da, aber noch keine Meldung angekommen", h)
        self.assertIn("Es ist nichts zu sehen. Claude-Code-Sessions", self.ls.bericht())
        self.datei("da")
        self.ls.suche.zuletzt = None
        self.assertIsNone(self.ls.status()["hinweis"])

    def test_projekt_aus_ort(self):
        f = self.modul.projekt_aus_ort
        self.assertEqual(f(r"E:\Claude Code\Kunden\MPS Webseite Projekt"), "MPS Webseite Projekt")
        self.assertEqual(f("C:/Users/x/Lumora/.claude/worktrees/eager-curie-fe4983"), "Lumora")
        self.assertEqual(f(ORT + "\\"), "FreeJarvisV3Ultra")
        self.assertEqual(f(""), "")


del Fall                     # imported only as base: its (none) tests must not run twice

if __name__ == "__main__":
    import unittest
    unittest.main()
