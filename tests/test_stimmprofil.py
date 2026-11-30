""""Only react to my voice": the profile storage (jarvis/module/stimmprofil.py) and the check in the browser (node)."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helfer import ServerTest, WURZEL

from jarvis.app import STANDARD_MODULE
from jarvis.kern import geraete
from jarvis.kern.http import Anfrage, JarvisFehler
from jarvis.module import stimmprofil as sp

NODE = shutil.which("node")
PFAD = "/api/stimmprofil"


def profil(**anders):
    d = {"mitte": [0.5] * 96, "streuung": [2.0] * 96, "schwelle": 0.8, "aufnahmen": 15, "reden_sekunden": 20,
         "vorlagen": base64.b64encode(bytes(range(256)) * 9).decode()}          # two examples of 1152 bytes
    d.update(anders)
    return d


class Pruefen(unittest.TestCase):
    def test_nur_zahlen_in_der_richtigen_form(self):
        sauber = sp.modell_pruefen(dict(profil(), ton="aaaa", name="x" * 1000))
        self.assertEqual(set(sauber), {"mitte", "streuung", "schwelle", "vorlagen", "aufnahmen", "reden_sekunden"})
        falsch = [
            None, [], profil(mitte=[0.0] * 95), profil(mitte=["0"] * 96), profil(mitte=[float("nan")] * 96),
            profil(streuung=[0.0] * 96), profil(streuung=[True] * 96), profil(schwelle=0), profil(schwelle=2),
            profil(schwelle="0.8"), profil(vorlagen=""), profil(vorlagen="@@@@"), profil(vorlagen=base64.b64encode(
                b"x" * 1000).decode()), profil(vorlagen=base64.b64encode(b"x" * 1152 * 201).decode()), profil(vorlagen=7),
        ]
        for d in falsch:
            with self.assertRaises(ValueError, msg=str(d)[:80]):
                sp.modell_pruefen(d)


class Routen(ServerTest):
    module = ("system", "ki", "kosten", "gesicht", "sehen", "einrichtung", "stimmprofil")

    def setUp(self):
        self.post(PFAD + "/loeschen", {})
        self.app.einstellungen.aendern({sp.OPTION: True})

    def test_standard(self):
        self.assertIn("stimmprofil", STANDARD_MODULE)
        o = self.app.einstellungen.optionen[sp.OPTION]
        self.assertEqual((o.typ, o.standard, o.gruppe), ("bool", True, "geminilive"))
        self.assertIn("Nur auf meine Stimme reagieren", o.titel)
        s, _, j = self.get(PFAD)
        self.assertEqual((s, j), (200, {"ok": True, "an": True, "vorhanden": False}))
        self.assertEqual(self.get(PFAD + "/modell")[0], 404)

    def test_speichern_laden_loeschen(self):
        self.app.einstellungen.aendern({sp.OPTION: False})
        s, _, j = self.post(PFAD, profil())
        self.assertEqual(s, 200, j)
        self.assertTrue(j["an"] and j["vorhanden"] and j["id"] and j["erstellt"], "teaching switches the check on")
        self.assertEqual((j["aufnahmen"], j["schwelle"]), (15, 0.8))
        self.assertNotIn("vorlagen", j)
        _, _, m = self.get(PFAD + "/modell")
        self.assertEqual({k: m[k] for k in ("mitte", "streuung", "schwelle", "vorlagen")},
                         {k: profil()[k] for k in ("mitte", "streuung", "schwelle", "vorlagen")})
        self.assertEqual(m["id"], j["id"])
        pfad = os.path.join(self.daten, "stimmprofil.json")
        with open(pfad, encoding="utf-8") as f:
            self.assertEqual(set(json.load(f)), {"mitte", "streuung", "schwelle", "vorlagen", "aufnahmen",
                                                 "reden_sekunden", "id", "erstellt"})
        neu = self.post(PFAD, profil())[2]
        self.assertNotEqual(neu["id"], j["id"], "a new profile is noticed by the Zentrale")
        _, _, j = self.get("/api/einrichtung")
        self.assertEqual({x["id"]: x["status"] for x in j["schritte"]}["weckwort"], "erledigt")
        self.assertTrue(j["daten"]["weckwort"]["profil"]["vorhanden"])
        self.assertNotIn(profil()["vorlagen"][:60], json.dumps(j))
        self.assertEqual(self.post(PFAD + "/loeschen", {})[2], {"ok": True, "geloescht": True})
        self.assertFalse(os.path.exists(pfad))
        self.assertEqual(self.post(PFAD + "/loeschen", {})[2], {"ok": True, "geloescht": False})
        _, _, j = self.get("/api/einrichtung")
        self.assertEqual({x["id"]: x["status"] for x in j["schritte"]}["weckwort"], "offen")

    def test_falsches_wird_abgelehnt(self):
        for d in ({}, profil(mitte=[1.0]), profil(vorlagen="nein")):
            s, _, j = self.post(PFAD, d)
            self.assertEqual(s, 400, j)
        self.assertFalse(os.path.exists(os.path.join(self.daten, "stimmprofil.json")))

    def test_kaputte_datei_zaehlt_nicht(self):
        with open(os.path.join(self.daten, "stimmprofil.json"), "w", encoding="utf-8") as f:
            json.dump({"mitte": [1]}, f)
        self.assertFalse(self.get(PFAD)[2]["vorhanden"])

    def test_nur_mit_kopfzeile(self):
        s, _, _ = self.roh("POST", PFAD + "/loeschen", kopf={"Content-Type": "application/json"}, koerper=b"{}")
        self.assertEqual(s, 403)

    def test_nur_am_pc(self):
        geraet = {"id": "0" * 16, "name": "Handy", "rechte": list(geraete.RECHTE)}
        for methode, pfad in (("GET", PFAD), ("GET", PFAD + "/modell"), ("POST", PFAD), ("POST", PFAD + "/loeschen")):
            a = Anfrage(methode, pfad, {}, profil(), {}, self.app, geraet=geraet, heimnetz=True)
            with self.assertRaises(JarvisFehler) as f:
                self.app.routen[(methode, pfad)](a)
            self.assertEqual(f.exception.code, 403, pfad)


def sprechen(auftraege):
    """16 kHz WAVs with the Windows voices Zira and Hedda. False where one of them is missing."""
    if os.name != "nt":
        return False
    skript = ("$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono'); "
              "foreach ($a in (Get-Content -Raw -Encoding utf8 $env:JARVIS_LISTE | ConvertFrom-Json)) { "
              "$s.SelectVoice('Microsoft ' + $a.stimme + ' Desktop'); $s.Rate = $a.tempo; "
              "$s.SetOutputToWaveFile($a.datei, $f); $s.Speak($a.text); $s.SetOutputToNull() }; $s.Dispose()")
    liste = os.path.join(os.path.dirname(auftraege[0]["datei"]), "liste.json")
    with open(liste, "w", encoding="utf-8") as f:
        json.dump(auftraege, f)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", skript], capture_output=True,
                           timeout=120, env=dict(os.environ, JARVIS_LISTE=liste))
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and all(os.path.getsize(a["datei"]) > 8000 for a in auftraege)


@unittest.skipUnless(NODE, "node ist nicht installiert")
class ImBrowser(unittest.TestCase):
    def test_einsprechen_in_der_einrichtung(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "einrichtung_stimme.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 5, ausgabe)

    def test_stimmpruefung(self):
        sprueche = ("Hey Jarvis.", "Hey Jarvis!", "Hey Jarvis?", "Hey, Jarvis.", "Hey Jarvis,", "Hey, Jarvis!")
        with tempfile.TemporaryDirectory(prefix="jarvis-test-stimmen-") as tmp:
            auftraege = [{"stimme": stimme, "text": sprueche[i % 6], "tempo": (0, -2, 2, -1)[i // 6],
                          "datei": os.path.join(tmp, "%s-weck%d.wav" % (stimme.lower(), i))}
                         for stimme, anzahl in (("Zira", 24), ("Hedda", 12)) for i in range(anzahl)]
            auftraege.append({"stimme": "Zira", "tempo": 0, "datei": os.path.join(tmp, "zira-reden.wav"), "text":
                              "Ich habe heute lange mit dem Lieferanten telefoniert. Kannst du mir bitte die Liste "
                              "mit den Getränken für das Wochenende heraussuchen? Draußen ist es kalt geworden."})
            gesprochen = sprechen(auftraege)
            r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "stimmprofil.js")], capture_output=True, timeout=240,
                               env=dict(os.environ, JARVIS_STIMMEN=tmp if gesprochen else ""))
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 5 if gesprochen else 2, ausgabe)


if __name__ == "__main__":
    unittest.main()
