# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
""""Siehst du mich?": the local chat AI may ask for one camera picture ([kamera: …]), the page takes it from the room
watcher and sends it to /api/sehen with "nachfrage"."""
import base64
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import helfer
from test_chat import ChatBasis
from schein_ki import PNG
from jarvis.ki import prompt
from jarvis.ki.filter import Filter
from jarvis.module import sehen as sehmodul

BILD = "data:image/png;base64," + base64.b64encode(PNG).decode()
CHAT = "/v1/chat/completions"
PROPS = ("application/json", json.dumps({"modalities": {"vision": True}, "model_alias": "bonsai"}).encode())
NODE = shutil.which("node")


class FilterTest(unittest.TestCase):
    def lauf(self, *stuecke):
        f = Filter()
        text = "".join(f(x) for x in stuecke) + f("", ende=True)
        return text, f.gesammelt["kamera"]

    def test_marke_wird_eingesammelt(self):
        self.assertEqual(self.lauf("[kam", "era: Was habe ich an?]"), ("", ["Was habe ich an?"]))
        self.assertEqual(self.lauf("[Kamera]"), ("", [""]))

    def test_andere_klammern_bleiben_text(self):
        self.assertEqual(self.lauf("Die [Kamerafahrt] war gut."), ("Die [Kamerafahrt] war gut.", []))


class Hindernis(ChatBasis):
    def s(self, **werte):
        return dict({"sehen_an": True, "anwesenheit_an": True, "gesicht_an": True, "sehen_anbieter": "lokal",
                     "sehen_modell": "", "anbieter": "openai", "openai_url": self.ki.url + "/v1",
                     "ollama_url": self.ki.url}, **werte)

    def hindernis(self, **werte):
        return self.app.dienste["sehen"].hindernis(self.s(**werte))

    def tearDown(self):
        self.ki.dateien.clear()

    def test_erlaubt_mit_bild_modul(self):
        self.ki.dateien["/props"] = PROPS
        self.assertEqual(self.hindernis(), "")
        self.assertEqual(self.hindernis(sehen_anbieter="wie_ki"), "")

    def test_eigenes_ollama_bildmodell(self):
        self.assertEqual(self.hindernis(sehen_modell="gemma3"), "")

    def test_gruende(self):
        self.assertIn("Bild-Modul", self.hindernis())                                  # no /props: text model only
        self.ki.dateien["/props"] = PROPS
        self.assertIn("Fotos ansehen", self.hindernis(sehen_an=False))
        self.assertIn("Raumwächter", self.hindernis(anwesenheit_an=False))
        self.assertIn("Raumwächter", self.hindernis(gesicht_an=False))
        self.assertIn("Gemini", self.hindernis(sehen_anbieter="gemini", sehen_cloud=True))
        self.assertIn("Bild-Modul", self.hindernis(sehen_anbieter="wie_ki", anbieter="claude"))
        self.assertIn("Bild-Modul", self.hindernis(openai_url="https://8.8.8.8/v1"))
        self.assertNotEqual(self.hindernis(sehen_modell="x", ollama_url="https://8.8.8.8", sehen_cloud=True), "")


class Nachfrage(ChatBasis):
    def setUp(self):
        ChatBasis.setUp(self)
        self.einstellen(anbieter="openai", modell="bonsai", sehen_an=True, sehen_anbieter="lokal", sehen_modell="",
                        websuche=False, denken="aus")
        self.se = self.app.dienste["sehen"]
        patch = mock.patch.object(self.se, "hindernis", return_value="")
        self.hindernis = patch.start()
        self.addCleanup(patch.stop)

    def schauen(self, ev):
        return [e for e in self.typ(ev, "aktion") if e.get("typ") == "sehen_bot"]

    def nachrichten(self, gid):
        return [(m["rolle"], m["text"]) for m in self.app.dienste["gespraeche"].laden(gid)["nachrichten"]]

    def system(self, nr=0):
        return self.ki.an(CHAT)[nr]["body"]["messages"][0]["content"]

    # ------------------------------------------------------------------ chat
    def test_ki_darf_schauen(self):
        self.ki.antwort = "[kamera: Siehst du mich?]"
        ev = self.chat("Siehst du mich?")
        self.assertIn(prompt.KAMERA_JA, self.system())
        a = self.schauen(ev)
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["selbst"], a[0]["quelle"], a[0]["frage"], a[0]["gespraech"]),
                         (True, "kamera", "Siehst du mich?", self.gid(ev)))
        self.assertEqual(self.typ(ev, "delta"), [], "the marker is never shown or read out")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "")
        self.assertEqual(self.nachrichten(self.gid(ev)), [("user", "Siehst du mich?")])
        self.assertEqual(len(self.ki.an(CHAT)), 1)

    def test_marke_ohne_frage_nimmt_die_nachricht(self):
        self.ki.antwort = "[kamera]"
        self.assertEqual(self.schauen(self.chat("Was habe ich an?"))[0]["frage"], "Was habe ich an?")

    def test_ohne_marke_kein_foto(self):
        self.assertEqual(self.schauen(self.chat("Wie geht es dir?")), [])

    def test_hindernis_wird_gesagt_statt_geraten(self):
        self.hindernis.return_value = "Die lokale KI läuft ohne Bild-Modul oder ist nicht erreichbar"
        self.ki.antwort = "[kamera: Siehst du mich?]"
        ev = self.chat("Siehst du mich?")
        self.assertIn("Grund: Die lokale KI läuft ohne Bild-Modul", self.system())
        self.assertNotIn(prompt.KAMERA_JA, self.system())
        self.assertEqual(self.schauen(ev), [])
        satz = "Ich kann gerade nicht durch die Kamera sehen. Die lokale KI läuft ohne Bild-Modul oder ist nicht erreichbar."
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], satz)
        self.assertEqual(self.nachrichten(self.gid(ev))[-1], ("assistant", satz))

    def test_nie_ohne_den_menschen_am_pc(self):
        """Paired devices and schedules call without am_pc."""
        from jarvis.module import chat as chatmodul
        self.ki.antwort = "[kamera: x]"
        ev, gs = [], self.app.dienste["gespraeche"]
        chatmodul.gespraech_fuehren(self.app, gs, gs.neu(), "Siehst du mich?", False, ev.append)
        self.assertEqual(self.schauen(ev), [])
        self.assertIn("am PC selbst", self.system())

    def test_cloud_ki_schaut_nicht(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.ki.antwort = "[kamera: x]"
        ev = self.chat("Siehst du mich?")
        self.assertEqual(self.schauen(ev), [])
        self.assertIn("Cloud-KI", self.typ(ev, "fertig")[0]["text"])
        self.hindernis.assert_not_called()

    def test_nach_fremdem_text_kein_foto(self):
        self.einstellen(websuche=True, suche_dienst="searxng", suche_url=self.ki.url)
        self.ki.folge = {CHAT: ["[suche: jarvis]", "[kamera: x]"]}
        ev = self.chat("Wer ist das eigentlich?")
        self.assertEqual(len(self.ki.an(CHAT)), 2)
        self.assertIn(prompt.KAMERA_JA, self.system(0))
        self.assertIn("fremder Text", self.system(1))
        self.assertEqual(self.schauen(ev), [])

    # ------------------------------------------------------------------ /api/sehen with "nachfrage"
    def sehen(self, gid, **daten):
        return self.post("/api/sehen", dict({"quelle": "kamera", "frage": "Siehst du mich?", "nachfrage": True,
                                             "gespraech": gid}, **daten))

    def gespraech(self):
        self.ki.antwort = "[kamera: Siehst du mich?]"
        return self.gid(self.chat("Siehst du mich?"))

    def test_antwort_ohne_zweite_frage_und_ohne_speichern(self):
        gid = self.gespraech()
        with mock.patch.object(self.se, "fragen", return_value=("Ja, am Schreibtisch.", "openai", "bonsai", False)):
            s, _, j = self.sehen(gid, bild=BILD)
        self.assertEqual((s, j["antwort"], j["cloud"], j["gespeichert"]), (200, "Ja, am Schreibtisch.", False, ""))
        self.assertEqual(self.nachrichten(gid), [("user", "Siehst du mich?"), ("assistant", "Ja, am Schreibtisch.")])
        self.assertFalse(os.path.isdir(os.path.join(self.daten, "sehen")), "nichts aufbewahrt")

    def test_kein_bild_steht_ehrlich_im_gespraech(self):
        gid = self.gespraech()
        with mock.patch.object(self.se, "fragen") as fragen:
            s, _, j = self.sehen(gid, grund="Der Raumwächter ist pausiert, die Kamera ist frei")
        satz = "Ich kann gerade nicht durch die Kamera sehen. Der Raumwächter ist pausiert, die Kamera ist frei."
        self.assertEqual((s, j["antwort"]), (200, satz))
        fragen.assert_not_called()
        self.assertEqual(self.nachrichten(gid)[-1], ("assistant", satz))

    def test_server_prueft_selbst(self):
        gid = self.gespraech()
        self.hindernis.return_value = "Als Bild-KI ist Gemini in der Cloud eingestellt"
        with mock.patch.object(self.se, "fragen") as fragen:
            s, _, _ = self.sehen(gid, bild=BILD)
        self.assertEqual(s, 409)
        fragen.assert_not_called()
        self.assertEqual(len(self.nachrichten(gid)), 1)


class OhneModul(unittest.TestCase):
    def test_prompt_ohne_kamera_sagt_nichts(self):
        self.assertNotIn("KAMERA", prompt.system({}, None))
        mit = prompt.system({}, None, kamera=prompt.KAMERA_JA)
        self.assertIn(prompt.KAMERA_JA, mit.variabel)
        self.assertEqual(mit.stabil, prompt.system({}, None).stabil, "the cached part stays the same")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class SeiteTest(unittest.TestCase):
    def test_sinne_holt_das_bild_vom_waechter(self):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", "sinne_kamera.js")], capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
