# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The memory routes the widget of the Zentrale edits notes with: add, change, delete, and who may use them."""
import os
import unittest

import helfer
from helfer import ServerTest
from jarvis.kern import geraete

SCHREIBEND = ("/api/gedaechtnis/merken", "/api/gedaechtnis/bearbeiten", "/api/gedaechtnis/loeschen")


class Routen(ServerTest):
    module = ("system", "gedaechtnis")

    def setUp(self):
        pfad = self.app.dienste["gedaechtnis"].pfad
        if os.path.exists(pfad):
            os.remove(pfad)

    def eintraege(self):
        s, _, j = self.get("/api/gedaechtnis")
        self.assertEqual(s, 200)
        return j["eintraege"]

    def anlegen(self, text="er trinkt Tee", thema=""):
        s, _, j = self.post("/api/gedaechtnis/merken", {"text": text, "thema": thema})
        self.assertEqual(s, 200, j)
        return j["eintrag"]

    def test_anlegen_aendern_loeschen(self):
        eins, zwei = self.anlegen(thema="Vorlieben"), self.anlegen("Montag ist Ruhetag")
        self.assertEqual((eins["text"], eins["thema"], eins["quelle"]), ("Er trinkt Tee", "Vorlieben", "nutzer"))
        s, _, j = self.post("/api/gedaechtnis/bearbeiten", {"id": eins["id"], "text": "Er trinkt  Kaffee", "thema": "<b>Küche</b>"})
        self.assertEqual(s, 200, j)
        self.assertEqual((j["eintrag"]["text"], j["eintrag"]["thema"]), ("Er trinkt Kaffee", "bKücheb"))
        self.assertEqual([e["text"] for e in self.eintraege()], ["Er trinkt Kaffee", "Montag ist Ruhetag"])
        s, _, j = self.post("/api/gedaechtnis/loeschen", {"id": eins["id"]})
        self.assertEqual((s, j["geloescht"]), (200, 1))
        self.assertEqual([e["id"] for e in self.eintraege()], [zwei["id"]])
        s, _, j = self.post("/api/gedaechtnis/loeschen", {"id": eins["id"]})
        self.assertEqual((s, j["geloescht"]), (200, 0))

    def test_falsche_angaben_aendern_nichts(self):
        eins = self.anlegen()
        for pfad, daten, status in (
                ("merken", {"text": "x"}, 400), ("merken", {}, 400),
                ("bearbeiten", {"id": eins["id"], "text": "x"}, 400),
                ("bearbeiten", {"id": eins["id"], "text": 5}, 400),
                ("bearbeiten", {"id": "../../x", "text": "neu und lang"}, 400),
                ("bearbeiten", {"id": "ffffffff", "text": "neu und lang"}, 404),
                ("loeschen", {}, 400), ("loeschen", {"id": ""}, 400), ("loeschen", {"stichwort": "Tee"}, 400),
                ("loeschen", {"id": 12345678}, 400)):
            s, _, _ = self.post("/api/gedaechtnis/" + pfad, daten)
            self.assertEqual(s, status, (pfad, daten))
        self.assertEqual(self.eintraege(), [eins])

    def test_nur_die_eigene_oberflaeche_schreibt(self):
        eins = self.anlegen()
        daten = {"id": eins["id"], "text": "von einer fremden Seite"}
        for pfad in SCHREIBEND:
            for kopf in ({"X-Jarvis": None}, {"Origin": "http://evil.example"}):
                s, _, _ = self.post(pfad, daten, kopf=kopf)
                self.assertEqual(s, 403, (pfad, kopf))
            s, _, _ = self.roh("GET", pfad)
            self.assertNotEqual(s, 200, pfad)
        self.assertEqual(self.eintraege(), [eins])

    def test_geraete_brauchen_das_recht(self):
        """A paired phone may read the notes; changing them needs the right "einstellungen"."""
        self.assertTrue(geraete.darf("GET", "/api/gedaechtnis", [])[0])
        for pfad in SCHREIBEND:
            self.assertFalse(geraete.darf("POST", pfad, [])[0], pfad)
            self.assertFalse(geraete.darf("POST", pfad, ["pc", "haus"])[0], pfad)
            self.assertTrue(geraete.darf("POST", pfad, ["einstellungen"])[0], pfad)


class Widget(unittest.TestCase):
    def test_widget_fragt_vor_dem_loeschen(self):
        with open(os.path.join(helfer.WURZEL, "web", "app", "widgets.js"), encoding="utf-8") as f:
            js = f.read()
        for pfad in SCHREIBEND:
            self.assertIn(pfad, js)
        self.assertEqual(js.count('"/api/gedaechtnis/loeschen"'), 1)
        self.assertLess(js.index("Wirklich löschen?"), js.index('"/api/gedaechtnis/loeschen"'),
                        "deleting only from the confirmation")
        self.assertNotIn("innerHTML", js)


if __name__ == "__main__":
    unittest.main()
