# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugin „Leitstand“: Antigravity conversations from its own list (a small test SQLite shaped like
~/.gemini/antigravity/conversation_summaries.db, never the real one). Titled conversations become sessions,
sub-agents count to their conversation, untitled top conversations get a date, the workspace joins the related
project, the state comes from the run status, texts are never read, and the database is opened read-only and read
again only when it changed."""
import hashlib
import json
import os
import sqlite3
import time
from unittest import mock

import test_leitstand
import test_leitstand_sitzungen as sitzungen
from test_leitstand_sitzungen import GEHEIM

SCHEMA = ("CREATE TABLE `conversation_summaries` (`conversation_id` text,`title` text NOT NULL DEFAULT \"\","
          "`preview` text NOT NULL DEFAULT \"\",`step_count` integer NOT NULL DEFAULT 0,`last_modified_time` datetime "
          "NOT NULL,`workspace_uris` text NOT NULL,`status` text NOT NULL DEFAULT \"\",`parent_conversation_id` text "
          "NOT NULL DEFAULT \"\",`nesting_depth` integer NOT NULL DEFAULT 0,`not_fully_idle` numeric NOT NULL DEFAULT "
          "false,`killed` numeric NOT NULL DEFAULT false,`last_user_input_time` datetime NOT NULL,`raw_summary` blob,"
          "PRIMARY KEY (`conversation_id`))")
SHIFT = "file:///e%3A/Antigravity2/ShiftProPlanner"


def _summe(pfad):
    with open(pfad, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _zeit(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) + ".0360859+00:00"


class Antigravity(test_leitstand.Fall):
    datei = sitzungen.Sitzungen.datei

    def setUp(self):
        super().setUp()
        self.db = self.ls.antigravity.pfad
        os.makedirs(os.path.join(os.path.dirname(self.db), "conversations"))

    def gespraech(self, cid, titel="", alter=600, schritte=10, uris=(SHIFT,), status="CASCADE_RUN_STATUS_IDLE",
                  eltern="", killed=0, unruhig=0):
        neu = not os.path.exists(self.db)
        con = sqlite3.connect(self.db)
        if neu:
            con.execute(SCHEMA)
            con.execute("CREATE VIRTUAL TABLE conversations_fts USING fts5(body)")
        con.execute("INSERT OR REPLACE INTO conversation_summaries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, titel, GEHEIM + " Vorschau", schritte, _zeit(time.time() - alter), json.dumps(list(uris)),
                     status, eltern, 1 if eltern else 0, unruhig, killed, "0001-01-01 00:00:00+00:00",
                     (GEHEIM + " Zusammenfassung").encode()))
        con.execute("INSERT INTO conversations_fts VALUES (?)", (GEHEIM,))
        con.commit()
        con.close()

    def alle(self):
        st = self.ls.status()
        return st, {s["id"]: (p["name"], s) for p in st["projekte"] for s in p["sitzungen"] + p["aeltere"]}

    def test_gespraeche_als_sessions_im_verwandten_projekt(self):
        self.datei("cc-1", ort=r"E:\Antigravity2\ShiftPro", ordner="E--Antigravity2-ShiftPro", alter=3 * 86400,
                   titel="Landingpage")
        self.gespraech("conv-1", titel="Landingpage Redesign", schritte=745)
        for i in range(3):
            self.gespraech("sub-%d" % i, eltern="conv-1", schritte=20, alter=900 + i)
        self.gespraech("conv-2", titel="Leitung", alter=5000)
        with open(os.path.join(os.path.dirname(self.db), "conversations", "conv-1.pb"), "wb") as f:
            f.write(b"\x00" + GEHEIM.encode())
        st, alle = self.alle()
        self.assertEqual([p["name"] for p in st["projekte"]], ["ShiftPro"], "ShiftProPlanner joins ShiftPro")
        self.assertEqual(sorted(alle), ["antigravity/conv-1", "antigravity/conv-2", "claude-code/cc-1"],
                         "sub-agents are no rows of their own")
        _, s = alle["antigravity/conv-1"]
        self.assertEqual((s["titel"], s["werkzeug"], s["name"], s["zustand"]),
                         ("Landingpage Redesign", "antigravity", "Antigravity", "ruht"))
        self.assertEqual(s["schritte"], {"schritte": 745, "unter": 3, "schritte_unter": 60})
        self.assertEqual(s["ort"], r"E:\Antigravity2\ShiftProPlanner")
        self.assertIsNone(s["verbrauch"], "no token numbers from Antigravity")
        self.assertAlmostEqual(s["start_ts"], time.time(), delta=60, msg="start: creation time of the conversation file")
        self.assertIn("Landingpage Redesign", self.ls.bericht())
        alles = json.dumps(st, ensure_ascii=False) + self.ls.bericht()
        self.assertNotIn(GEHEIM, alles)

    def test_zustand_titel_und_alter(self):
        self.gespraech("laeuft", titel="Baut gerade", status="CASCADE_RUN_STATUS_RUNNING")
        self.gespraech("unruhig", titel="Halb fertig", unruhig=1)
        self.gespraech("weg", titel="Abgebrochen", killed=1)
        self.gespraech("frisch", titel="Gerade benutzt", alter=30)
        self.gespraech("ohne", alter=2 * 86400, uris=["file:///C:/Users/x/antigravity/LineUp-Pro"])
        self.gespraech("uralt", titel="Mai", alter=60 * 86400, uris=["file:///e%3A/Antigravity2/LineUpPro"])
        st, alle = self.alle()
        zust = {k.split("/")[1]: s["zustand"] for k, (_, s) in alle.items()}
        self.assertEqual(zust, {"laeuft": "arbeitet", "unruhig": "arbeitet", "weg": "beendet", "frisch": "aktiv",
                                "ohne": "ruht"}, "older than the window of 7 days: not shown")
        name, ohne = alle["antigravity/ohne"]
        self.assertEqual(name, "LineUp-Pro")
        self.assertFalse(ohne["eigener_titel"])
        self.assertEqual(ohne["titel"], "Gespräch vom " + time.strftime("%d.%m.%Y", time.localtime(time.time() - 2 * 86400)))
        self.assertTrue(any(s["id"] == "antigravity/laeuft" for p in st["projekte"] for s in p["sitzungen"]))
        self.assertEqual(st["arbeitend"], 3)

    def test_meldung_und_gespraech_sind_eine_session(self):
        k = self.ls.schluessel.neu("antigravity", time.time())
        self.gespraech("conv-9", titel="Mit Meldung")
        self.ls.aufnehmen("antigravity", {"v": 1, "art": "start", "sitzung": "conv-9", "quelle": "hook",
                                          "ort": r"E:\Antigravity2\ShiftProPlanner", "projekt": "ShiftProPlanner",
                                          "daten": {"aufgabe": "Preise einbauen"}})
        self.assertTrue(k)
        _, alle = self.alle()
        self.assertEqual(list(alle), ["antigravity/conv-9"])
        _, s = alle["antigravity/conv-9"]
        self.assertEqual((s["titel"], s["zustand"], s["aufgabe"]), ("Mit Meldung", "arbeitet", "Preise einbauen"))

    def test_nur_lesend_und_nur_bei_aenderung(self):
        self.gespraech("conv-1", titel="Eins")
        vorher = _summe(self.db)
        echt = self.ls.antigravity._lesen
        with mock.patch.object(self.ls.antigravity, "_lesen", side_effect=echt) as lesen:
            self.alle()
            self.alle()
            self.assertEqual(lesen.call_count, 1, "unchanged: not read again")
            self.gespraech("conv-2", titel="Zwei")
            _, alle = self.alle()
            self.assertEqual(lesen.call_count, 2)
        self.assertIn("antigravity/conv-2", alle)
        self.gespraech("conv-3", titel="Drei")
        h = _summe(self.db)
        self.assertNotEqual(vorher, h)                  # the test itself wrote
        self.alle()
        self.assertEqual(h, _summe(self.db), "Jarvis never writes")
        with mock.patch.object(sqlite3, "connect", wraps=sqlite3.connect) as verbinden:
            self.ls.antigravity.sig = None
            self.alle()
        uri = verbinden.call_args[0][0]
        self.assertTrue(uri.startswith("file:") and uri.endswith("?mode=ro") and verbinden.call_args[1]["uri"])

    def test_ohne_oder_kaputte_datenbank(self):
        self.assertEqual(self.alle()[1], {})
        self.assertEqual(self.ls.antigravity.grund, "fehlt")
        with open(self.db, "wb") as f:
            f.write(b"kein sqlite")
        self.assertEqual(self.alle()[1], {})
        self.assertEqual(self.ls.antigravity.grund, "unlesbar")

    def test_ort_und_projektname(self):
        m = self.modul
        self.assertEqual(m.ort_aus_uri("file:///e%3A/Antigravity2/ShiftProPlanner"), r"E:\Antigravity2\ShiftProPlanner")
        self.assertEqual(m.ort_aus_uri("file://C:\\Users\\rbreu\\antigravity\\LineUp-Pro"), r"C:\Users\rbreu\antigravity\LineUp-Pro")
        self.assertEqual(m.ort_aus_uri("https://x"), "")
        namen = {"ShiftPro", "LineUpPro", "MPS", "Lumora"}
        self.assertEqual(m.verwandtes_projekt("ShiftProPlanner", namen), "ShiftPro")
        self.assertEqual(m.verwandtes_projekt("LineUp-Pro", namen), "LineUpPro")
        self.assertEqual(m.verwandtes_projekt("MPS-Shop", namen), "MPS-Shop", "too short a name joins nothing")
        self.assertEqual(m.verwandtes_projekt("Neu", namen), "Neu")
