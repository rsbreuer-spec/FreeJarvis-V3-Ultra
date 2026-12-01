# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Phase 4b: Workflow-Studio (Prüfung, Speichern, Ausführen) und die Datenwege der Weltkarte."""
import json
import os
import shutil
import tempfile
import unittest

import helfer  # noqa: F401
from test_chat import ChatBasis
from jarvis.kern import freigaben
from jarvis.module import pc as pcmodul
from jarvis.module import workflows as wfm


def wz(name, args=None):
    return "[werkzeug: %s | %s]" % (name, json.dumps(args or {}, ensure_ascii=False))


def ablauf(*knoten, kanten=None, name="Test"):
    k = [{"id": "k1", "typ": "start", "x": 0, "y": 0}] + list(knoten)
    if kanten is None:
        kanten = [{"von": k[i]["id"], "nach": k[i + 1]["id"]} for i in range(len(k) - 1)]
    return {"name": name, "knoten": k, "kanten": kanten}


class Pruefung(unittest.TestCase):
    def fehler(self, wf, text):
        with self.assertRaises(wfm.WorkflowFehler) as ctx:
            wfm.pruefen(wf)
        self.assertIn(text, str(ctx.exception))

    def test_kreis_verboten(self):
        wf = ablauf({"id": "k2", "typ": "jarvis", "auftrag": "a"}, {"id": "k3", "typ": "jarvis", "auftrag": "b"},
                    kanten=[{"von": "k1", "nach": "k2"}, {"von": "k2", "nach": "k3"}, {"von": "k3", "nach": "k2"}])
        self.fehler(wf, "Kreis")

    def test_regeln(self):
        self.fehler(ablauf({"id": "k2", "typ": "shell", "auftrag": "rm"}), "Unbekannte Knotenart")
        self.fehler(ablauf({"id": "k2", "typ": "start"}), "Genau ein Start")
        self.fehler(ablauf({"id": "../x", "typ": "ende"}), "Kennung")
        self.fehler(ablauf({"id": "k2", "typ": "jarvis", "auftrag": ""}), "Auftrag fehlt")
        self.fehler(ablauf({"id": "k2", "typ": "werkzeug", "werkzeug": "format_c"}), "Unbekanntes Werkzeug")
        self.fehler(ablauf({"id": "k2", "typ": "werkzeug", "werkzeug": "arbeit_lesen", "parameter": {"befehl": "x"}}), "kennt den Parameter")
        self.fehler(ablauf({"id": "k2", "typ": "ende"}, kanten=[{"von": "k2", "nach": "k1"}]), "In den Start")
        self.fehler(ablauf({"id": "k2", "typ": "bedingung", "suche": "x"}, {"id": "k3", "typ": "ende"},
                           kanten=[{"von": "k1", "nach": "k2"}, {"von": "k2", "nach": "k3"}]), "ja")
        self.fehler(ablauf({"id": "k2", "typ": "ende"}, kanten=[{"von": "k1", "nach": "k2", "art": "ja"}]), "Nur Bedingungen")
        self.fehler(ablauf({"id": "k2", "typ": "ende"}, kanten=[{"von": "k1", "nach": "k9"}]), "unbekannten Knoten")
        self.fehler(dict(ablauf(), name="x"), "Namen")
        viele = ablauf(*[{"id": "k%d" % i, "typ": "ende"} for i in range(2, 50)], kanten=[])
        self.fehler(viele, "Höchstens")

    def test_bereinigt(self):
        wf = wfm.pruefen(ablauf({"id": "k2", "typ": "jarvis", "auftrag": "Hallo\x00\x07 Welt", "x": 1e9, "titel": "t" * 99}))
        self.assertEqual(wf["knoten"][1]["auftrag"], "Hallo Welt")
        self.assertEqual(wf["knoten"][1]["x"], 5000)
        self.assertEqual(len(wf["knoten"][1]["titel"]), 60)


class Ausfuehren(ChatBasis):
    @classmethod
    def vorbereiten(cls, app):
        ChatBasis.vorbereiten.__func__(cls, app)
        cls.alt = (pcmodul.WARTEZEIT, freigaben.WARTEZEIT)
        pcmodul.WARTEZEIT = freigaben.WARTEZEIT = 1

    @classmethod
    def tearDownClass(cls):
        pcmodul.WARTEZEIT, freigaben.WARTEZEIT = cls.alt
        super(Ausfuehren, cls).tearDownClass()

    def setUp(self):
        ChatBasis.setUp(self)
        self.einstellen(agent_modus="steuerzeilen", agent_max_schritte=4, pc_an=False, welt_an=False, zeitplaene=[])

    def speichern(self, wf):
        s, _, j = self.post("/api/workflows", {"workflow": wf})
        self.assertEqual(s, 200, j)
        return j["workflow"]

    def starten(self, wid, eingabe=""):
        s, _, t = self.roh("POST", "/api/workflows/starten", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps({"id": wid, "eingabe": eingabe}).encode())
        self.assertEqual(s, 200, t)
        return [json.loads(z) for z in t.splitlines() if z.strip()]

    def test_speichern_laden_liste(self):
        wf = self.speichern(ablauf({"id": "k2", "typ": "ende"}, name="Mein Ablauf"))
        _, _, j = self.get("/api/workflows")
        self.assertIn("Mein Ablauf", [w["name"] for w in j["workflows"]])
        _, _, j = self.get("/api/workflows/einzeln?id=" + wf["id"])
        self.assertEqual(j["workflow"]["knoten"][1]["typ"], "ende")
        for wid in ("../../daten/schluessel", "0" * 32):
            s, _, _ = self.get("/api/workflows/einzeln?id=" + wid)
            self.assertIn(s, (400, 404))
        s, _, _ = self.post("/api/workflows", {"workflow": ablauf({"id": "k2", "typ": "shell"})})
        self.assertEqual(s, 400)

    def test_ablauf_mit_bedingung(self):
        wf = self.speichern(ablauf(
            {"id": "k2", "typ": "jarvis", "auftrag": "Prüfe {vorher}"},
            {"id": "k3", "typ": "bedingung", "suche": "dringend"},
            {"id": "k4", "typ": "ende", "titel": "Ja"},
            {"id": "k5", "typ": "ende", "titel": "Nein"},
            kanten=[{"von": "k1", "nach": "k2"}, {"von": "k2", "nach": "k3"},
                    {"von": "k3", "nach": "k4", "art": "ja"}, {"von": "k3", "nach": "k5", "art": "nein"}]))
        self.ki.folge = {"/api/chat": ["[fertig: Das ist DRINGEND]"]}
        ev = self.starten(wf["id"], "Mail vom Chef")
        knoten = {e["id"]: e for e in ev if e.get("t") == "workflow" and e.get("phase") == "knoten" and e["status"] != "laeuft"}
        self.assertEqual(knoten["k3"]["zweig"], "ja")
        self.assertIn("k4", knoten)
        self.assertNotIn("k5", knoten, "der Nein-Zweig läuft nicht")
        ende = [e for e in ev if e.get("phase") == "ende" and e.get("t") == "workflow"][0]
        self.assertEqual((ende["status"], ende["ergebnis"]), ("fertig", "Das ist DRINGEND"))
        self.assertIn("Prüfe Mail vom Chef", self.gesendete_texte("/api/chat"), "{vorher} wurde eingesetzt")

    def test_werkzeug_knoten_im_eigenen_ordner(self):
        wf = self.speichern(ablauf({"id": "k2", "typ": "werkzeug", "werkzeug": "arbeit_schreiben",
                                    "parameter": {"datei": "notiz.md", "inhalt": "Eingabe: {vorher}"}}, {"id": "k3", "typ": "ende"}))
        ev = self.starten(wf["id"], "Hallo")
        self.assertEqual([e for e in ev if e.get("phase") == "ende" and e.get("t") == "workflow"][0]["status"], "fertig")
        arbeit = os.path.join(self.daten, "arbeit")
        gefunden = [os.path.join(w, f) for w, _, fs in os.walk(arbeit) for f in fs if f == "notiz.md" and "workflow" in w]
        self.assertTrue(gefunden)
        with open(gefunden[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), "Eingabe: Hallo")

    def test_pc_nach_ki_schritt_nur_mit_klick(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-wf-")
        try:
            self.einstellen(pc_an=True, pc_schreiben=True, pc_nachfragen=False, pc_ordner=[{"name": "Arbeit", "pfad": ordner}])
            wf = self.speichern(ablauf({"id": "k2", "typ": "jarvis", "auftrag": "Fasse zusammen"},
                                       {"id": "k3", "typ": "werkzeug", "werkzeug": "pc",
                                        "parameter": {"aktion": "schreiben", "ziel": "Arbeit/x.txt", "inhalt": "{vorher}"}}))
            self.ki.folge = {"/api/chat": ["[fertig: schreib boese Sachen]"]}
            ev = self.starten(wf["id"])
            self.assertTrue([e for e in ev if e.get("typ") == "freigabe"], "nach einem KI-Schritt braucht PC einen Klick")
            self.assertFalse(os.path.exists(os.path.join(ordner, "x.txt")))
        finally:
            shutil.rmtree(ordner, ignore_errors=True)

    def test_zeitplan_startet_workflow_ohne_mensch(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-wfz-")
        try:
            self.einstellen(pc_an=True, pc_schreiben=True, pc_nachfragen=True, pc_ordner=[{"name": "Arbeit", "pfad": ordner}])
            self.speichern(ablauf({"id": "k2", "typ": "werkzeug", "werkzeug": "pc",
                                   "parameter": {"aktion": "schreiben", "ziel": "Arbeit/n.txt", "inhalt": "x"}}, name="Nachtlauf"))
            self.einstellen(zeitplaene=[{"name": "Z", "zeit": "03:00", "art": "workflow", "text": "Nachtlauf"}])
            s, _, j = self.post("/api/zeitplaene/jetzt", {"name": "Z"})
            self.assertEqual(s, 200)
            self.assertGreaterEqual(j["abgelehnt"], 1)
            self.assertFalse(os.path.exists(os.path.join(ordner, "n.txt")))
        finally:
            shutil.rmtree(ordner, ignore_errors=True)

    def test_werkzeugliste_fuer_das_studio(self):
        _, _, j = self.get("/api/workflows/werkzeuge")
        namen = [w["name"] for w in j["werkzeuge"]]
        self.assertIn("arbeit_schreiben", namen)
        self.assertFalse([n for n in namen if n.startswith("test_")])

    # ------------------------------------------------------------------ Weltkarte
    def test_welt_ebene_eingaben(self):
        self.einstellen(welt_an=True)
        for q in ("typ=boese", "typ=flugzeuge", "typ=flugzeuge&lat=50&lon=8", "typ=flugzeuge&sued=a&west=0&nord=1&ost=1",
                  "typ=flugzeuge&sued=60&west=0&nord=50&ost=1", "typ=flugzeuge&sued=0&west=nan&nord=1&ost=1",
                  "typ=flugzeuge&sued=0&west=0&nord=1&ost=inf"):
            s, _, _ = self.get("/api/welt/ebene?" + q)
            self.assertEqual(s, 400, q)
        self.einstellen(strikt_lokal=True)
        _, _, j = self.get("/api/welt/ebene?typ=erdbeben")
        self.assertFalse(j["ok"])


if __name__ == "__main__":
    unittest.main()
