"""Face module: captures per angle, data from before the angles stays usable, and the "clearly a stranger" distance."""
import json
import os
import unittest

from helfer import ServerTest

BASIS = [0.01 * (i % 7) for i in range(128)]


def verschoben(um, stelle=0):
    """A face exactly `um` away from BASIS (in one of the 128 values)."""
    d = list(BASIS)
    d[stelle] += um
    return d


class WinkelTest(ServerTest):
    module = ("system", "gesicht")

    def setUp(self):
        self.app.einstellungen.aendern({"gesicht_an": True})
        self.pfad = os.path.join(self.app.daten, "gesichter.json")
        self.post("/api/gesicht/loeschen", {"alle": True})

    def datei(self):
        with open(self.pfad, encoding="utf-8") as f:
            return json.load(f)["personen"]

    def anlernen(self, d, winkel=None, name="Ralph"):
        koerper = {"name": name, "deskriptor": d}
        if winkel is not None:
            koerper["winkel"] = winkel
        return self.post("/api/gesicht/anlernen", koerper)

    def erkennen(self, d):
        return self.post("/api/gesicht/erkennen", {"deskriptor": d})[2]

    def test_alte_daten_bleiben_nutzbar(self):
        alt = {"personen": [{"name": "Ralph", "aufnahmen": [verschoben(0.0)] * 10, "erstellt": "2026-11-01"}]}
        with open(self.pfad, "w", encoding="utf-8") as f:
            json.dump(alt, f)
        j = self.erkennen(BASIS)
        self.assertEqual((j["name"], j["winkel"], j["fremd"]), ("Ralph", "", False))
        _, _, j = self.get("/api/gesicht")
        self.assertEqual(j["winkel_moeglich"], ["frontal", "links", "rechts"])
        self.assertEqual(j["personen"][0]["winkel"], {"frontal": 0, "links": 0, "rechts": 0})
        # a full set of old captures: the new angles come on top, nothing old goes
        for winkel in ("frontal", "links", "rechts"):
            for _ in range(3):
                s, _, j = self.anlernen(verschoben(1.0, 3), winkel)
                self.assertEqual(s, 200)
        self.assertEqual((j["aufnahmen"], j["winkel"], j["im_winkel"]), (19, "rechts", 3))
        p = self.datei()[0]
        self.assertEqual(p["aufnahmen"][:10], alt["personen"][0]["aufnahmen"])
        self.assertEqual(p["winkel"], [""] * 10 + ["frontal"] * 3 + ["links"] * 3 + ["rechts"] * 3)

    def test_je_winkel_begrenzt(self):
        self.anlernen(verschoben(0.1), "links")
        for i in range(9):
            _, _, j = self.anlernen(verschoben(0.5, i + 1), "frontal")
        self.assertEqual(j["im_winkel"], 6)
        for i in range(12):                                          # the chat page knows no angle: 10 as before
            _, _, j = self.anlernen(verschoben(0.3, i + 20))
        self.assertEqual((j["aufnahmen"], j["im_winkel"]), (17, 10))
        p = self.datei()[0]
        self.assertEqual(len(p["aufnahmen"]), len(p["winkel"]))
        links = [a for a, w in zip(p["aufnahmen"], p["winkel"]) if w == "links"]
        self.assertEqual(links, [[round(v, 6) for v in verschoben(0.1)]], "still there, with its own angle")
        frontal = [a for a, w in zip(p["aufnahmen"], p["winkel"]) if w == "frontal"]
        self.assertAlmostEqual(frontal[0][4], verschoben(0.5, 4)[4], 5, "the oldest of the same angle went")

    def test_unbekannter_winkel(self):
        for falsch in ("oben", 3, ["links"]):
            s, _, _ = self.anlernen(BASIS, falsch)
            self.assertEqual(s, 400, falsch)

    def test_winkel_und_abstand(self):
        self.anlernen(BASIS, "frontal")
        self.anlernen(verschoben(1.5, 5), "links")
        j = self.erkennen(verschoben(1.4, 5))
        self.assertEqual((j["name"], j["winkel"], j["abstand"]), ("Ralph", "links", 0.1))
        j = self.erkennen(verschoben(0.49))
        self.assertEqual((j["name"], j["fremd"]), ("Ralph", False))
        j = self.erkennen(verschoben(0.55))                          # no name, but not clearly a stranger either
        self.assertEqual((j["name"], j["fremd"], j["winkel"]), (None, False, "frontal"))
        j = self.erkennen(verschoben(0.7))
        self.assertEqual((j["name"], j["fremd"]), (None, True))

    def test_niemand_angelernt(self):
        j = self.erkennen(BASIS)
        self.assertEqual((j["name"], j["abstand"], j["fremd"]), (None, None, True))


if __name__ == "__main__":
    unittest.main()
