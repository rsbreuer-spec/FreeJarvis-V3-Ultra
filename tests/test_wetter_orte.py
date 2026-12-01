# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Weather for the right place: several search results, regions, misheard names and follow-up questions.

The conversation of 2026-12-01: Ralph asked for Sorso on Sardinia, the speech recognition heard "Soso" and "Sausol",
the search took Sorsogon (Philippines), and two follow-ups got the weather of the home place."""
import datetime
import json
import shutil
import tempfile
import threading
import unittest
import urllib.parse

from test_chat import ChatBasis

from jarvis.agenten import schleife
from jarvis.module import befehle, wetter


def ort(name, admin1, land, lat, lon, einwohner=None):
    return {"name": name, "admin1": admin1, "country": land, "latitude": lat, "longitude": lon, "population": einwohner}


SORSO = ort("Sorso", "Sardinien", "Italien", 40.8, 8.57, 11419)
SORSOGON = ort("Sorsogon", "Bicol-Region", "Philippinen", 12.97, 124.0, 187670)
SARDINIEN = ort("Sardinien", "Sardinien", "Italien", 40.0, 9.0, 1670219)
SOSO_US = ort("Soso", "Mississippi", "Vereinigte Staaten", 31.75, -89.27, 403)
SOSO_FI = ort("Soso", "Nordösterbotten", "Finnland", 65.0, 25.5)
SOSO_KR = ort("Soso", "Chungcheongnam-do", "Südkorea", 36.9, 126.6)
PALMA = ort("Palma de Mallorca", "Balearische Inseln", "Spanien", 39.57, 2.65, 438234)
GEO = {
    "sorso": [SORSOGON, SORSO, ort("Sor Sor", "Kürdəmir", "Aserbaidschan", 40.4, 48.2)],
    "soso": [SOSO_US, SOSO_FI, SOSO_KR],
    "sos": [ort("Sos", "Neuguitanien", "Frankreich", 44.05, 0.08, 689), SOSO_US],
    "sor": [ort("Sorocaba", "São Paulo", "Brasilien", -23.5, -47.46, 762172), SORSOGON,
            ort("Sora", "Latium", "Italien", 41.72, 13.61), SORSO],
    "sardinien": [SARDINIEN],
    "sausol": [ort("Sausolannurkka", "Österbotten", "Finnland", 63.1, 21.6)],
    "palma": [PALMA, ort("Palma", "Sizilien", "Italien", 37.95, 12.51, 725)],
    "mallorca": [ort("Mallorca", "Balearische Inseln", "Spanien", 39.6, 2.98, 862397)],
    "frankfurt": [ort("Frankfurt am Main", "Hessen", "Deutschland", 50.11, 8.68, 650000),
                  ort("Frankfurt", "Bayern", "Deutschland", 49.68, 10.53),
                  ort("Frankfurt (Oder)", "Brandenburg", "Deutschland", 52.35, 14.55, 57107)],
    "vaihingen an der enz": [ort("Vaihingen an der Enz", "Baden-Württemberg", "Deutschland", 48.93, 8.96, 29000)],
}

GESPRAECH = ("Wie viel Grad sind es gerade auf Sardinien in Soso?",
             "Wie ist es dann so, sonnig oder regnerisch oder bedeckt?",
             "Und in Sausol, wie ist es da?",
             "Und warum nicht? Das kriegt man doch bei Wetter.com sofort.")


class Basis(ChatBasis):
    def setUp(self):
        ChatBasis.setUp(self)
        self.einstellen(ort="Vaihingen an der Enz", websuche=False)
        self.w = self.app.dienste["wetter"]
        self.gesucht, self.abrufe = [], []
        alt = wetter.netz.json_anfrage
        self.addCleanup(setattr, wetter.netz, "json_anfrage", alt)
        heute = datetime.date.today()

        def antwort(url, **kw):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if url.startswith(wetter.GEO_URL):
                self.gesucht.append(q["name"][0])
                return {"results": GEO.get(q["name"][0].lower(), [])}
            self.abrufe.append((q["latitude"][0], q["longitude"][0]))
            tage = [(heute + datetime.timedelta(days=i)).isoformat() for i in range(8)]
            return {"current": {"time": tage[0] + "T14:30", "temperature_2m": 15.4, "apparent_temperature": 14.1,
                                "weather_code": 1, "wind_speed_10m": 9, "is_day": 1},
                    "hourly": {"time": [], "temperature_2m": []},
                    "daily": {"time": tage, "weather_code": [1] * 8, "temperature_2m_max": [17] * 8,
                              "temperature_2m_min": [9] * 8, "precipitation_probability_max": [5] * 8,
                              "precipitation_sum": [0.0] * 8, "wind_speed_10m_max": [20] * 8}}
        wetter.netz.json_anfrage = antwort


class Ortssuche(Basis):
    def test_sorso_ist_auf_sardinien_nicht_auf_den_philippinen(self):
        self.assertEqual(self.w.ort_finden("Sorso")["admin1"], "Sardinien")
        r = self.w.jetzt("Sorso")
        self.assertEqual((r["ort"], r["gebiet"], r["land"]), ("Sorso", "Sardinien", "Italien"))
        self.assertEqual(self.abrufe, [("40.8", "8.57")])
        self.assertEqual(wetter.gemerkter_ort(r), "Sorso, Sardinien")

    def test_mit_region(self):
        for anfrage in ("Sorso, Sardinien", "Sorso Sardinien", "Sorso, Italien", "Sorso in Italien"):
            self.assertIs(self.w.ort_finden(anfrage), SORSO, anfrage)

    def test_verhoerter_name_in_der_region(self):
        self.assertIs(self.w.ort_finden("Soso, Sardinien"), SORSO, "the r was swallowed")
        self.assertIs(self.w.ort_finden("Sausol, Sardinien"), SORSO)
        r = self.w.jetzt("Soso, Sardinien")
        self.assertEqual(r["ort"], "Sorso")

    def test_region_die_keine_verwaltung_ist(self):
        self.assertIs(self.w.ort_finden("Palma, Mallorca"), PALMA)

    def test_unsicher_wird_nachgefragt(self):
        r = self.w.jetzt("Soso")
        self.assertTrue(r["unbekannt"])
        self.assertEqual(len(r["vorschlaege"]), 3)
        self.assertEqual(self.abrufe, [], "no weather for a guessed place")
        kurz = wetter.kurzsatz(r)
        self.assertTrue(kurz.startswith("Welchen Ort meinst du: Soso (Mississippi, Vereinigte Staaten) oder"), kurz)
        self.assertIn("Frag kurz nach", wetter.satz(r))
        self.assertIn("Welchen Ort meinst du", wetter.kurzsatz(self.w.jetzt("Sausol")))
        with self.assertRaises(wetter.OrtUnbekannt):
            self.w.ort_finden("Xyz, Sardinien")

    def test_grosse_stadt_vor_weiler_gleichen_namens(self):
        self.assertEqual(self.w.ort_finden("Frankfurt")["name"], "Frankfurt am Main")

    def test_klang(self):
        for a, b in (("Soso", "Sorso"), ("Sausol", "Sorso"), ("sorso", "Sorso")):
            self.assertTrue(wetter.klingt_gleich(a, b), (a, b))
        for a, b in (("Rom", "Sorso"), ("Ulm", "Sorso"), ("Sorso", "")):
            self.assertFalse(wetter.klingt_gleich(a, b), (a, b))


class Saetze(unittest.TestCase):
    def test_ort_und_region(self):
        for satz, erwartet in (
                ("Wie viel Grad sind es gerade auf Sardinien in Soso?", ("Soso", True, "Sardinien")),
                ("Wetter in Sorso auf Sardinien", ("Sorso", True, "Sardinien")),
                ("Regnet es auf Mallorca?", ("Mallorca", False, "")),
                ("Wetter in München", ("München", True, "")),
                ("Wird es auf jeden Fall regnen?", ("", False, "")),
                ("Wie ist es dann so, sonnig oder regnerisch oder bedeckt?", ("", False, ""))):
            self.assertEqual(wetter.ort_und_region(satz), erwartet, satz)

    def test_wetter_als_wort_einer_adresse_ist_keine_wetterfrage(self):
        u = GESPRAECH[3].lower()
        self.assertIsNone(befehle.WETTER_RE.search(befehle.ADRESSE_RE.sub(" ", u)))
        self.assertTrue(befehle.WETTER_RE.search(GESPRAECH[0].lower()), "wie viel Grad")

    def test_folgefragen(self):
        for satz in ("Und in Sausol, wie ist es da?", "Und morgen?", "und in Rom?", "Wie sieht es dort aus?"):
            self.assertTrue(befehle.folgefrage(satz.lower(), "Sorso, Sardinien"), satz)
            self.assertFalse(befehle.folgefrage(satz.lower(), ""), "only right after a weather answer")
        for satz in ("Und warum nicht?", "Wie ist es mit dem Projekt?", "Und in Ordnung ist das nicht"):
            self.assertFalse(befehle.folgefrage(satz.lower(), "Sorso, Sardinien"), satz)

    def test_gemerkter_ort_verfaellt(self):
        jetzt = datetime.datetime(2026, 12, 1, 12, 0)
        vorher = [{"rolle": "user", "text": "x", "zeit": "2026-12-01T11:50:00", "wetter_ort": "Sorso, Sardinien"},
                  {"rolle": "assistant", "text": "In Sorso ...", "zeit": "2026-12-01T11:50:01"},
                  {"rolle": "user", "text": "Und warum?", "zeit": "2026-12-01T11:55:00"}]
        self.assertEqual(befehle.gemerkter_wetter_ort(vorher, jetzt), "Sorso, Sardinien")
        self.assertEqual(befehle.gemerkter_wetter_ort(vorher, jetzt + datetime.timedelta(minutes=10)), "")
        self.assertEqual(befehle.gemerkter_wetter_ort([], jetzt), "")


class Gespraech(Basis):
    """The four turns of the real conversation in one chat (Sparmodus on, as at Ralph's). Every turn stays with Sorso
    or goes to the AI with the whole conversation."""

    def zug(self, satz, gid=None):
        ev = self.chat(satz, gespraech=gid) if gid else self.chat(satz)
        return ev, self.typ(ev, "fertig")[0]["text"]

    def system(self, i=-1):
        return self.ki.an("/api/chat")[i]["body"]["messages"][0]["content"]

    def test_das_ganze_gespraech(self):
        ev, text = self.zug(GESPRAECH[0])
        gid = self.gid(ev)
        self.assertTrue(text.startswith("In Sorso sind es 15 Grad"), text)
        self.assertEqual(self.ki.an("/api/chat"), [], "a question that stands on its own: no AI needed")

        for i, satz in enumerate(GESPRAECH[1:3], 1):
            ev, text = self.zug(satz, gid)
            self.assertEqual(text, "Hallo Welt", "a follow-up goes to the AI: %s" % satz)
            self.assertEqual(len(self.ki.an("/api/chat")), i)
            system = self.system()
            self.assertIn("Wetter in Sorso jetzt", system, satz)
            self.assertNotIn("Vaihingen", system, satz)
            verlauf = json.dumps(self.ki.an("/api/chat")[-1]["body"]["messages"], ensure_ascii=False)
            self.assertIn(GESPRAECH[0], verlauf, "the AI sees the turns before")
            self.assertIn("In Sorso sind es 15 Grad", verlauf, "including the answer without AI")
        self.assertEqual(set(self.abrufe), {("40.8", "8.57")}, "never Vaihingen, never Sorsogon")

        ev, text = self.zug(GESPRAECH[3], gid)
        self.assertEqual(text, "Hallo Welt", "no weather question: the AI answers")
        self.assertNotIn("Wetter in", self.system())
        self.assertEqual(self.typ(ev, "aktion"), [])
        verlauf = json.dumps(self.ki.an("/api/chat")[-1]["body"]["messages"], ensure_ascii=False)
        self.assertIn(GESPRAECH[2], verlauf)

    def test_cloud_ki_sieht_die_wetterantwort_ohne_ki(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev, text = self.zug(GESPRAECH[0])
        self.assertTrue(text.startswith("In Sorso"))
        self.assertEqual(self.ki.an("/v1/messages"), [])
        self.zug(GESPRAECH[1], self.gid(ev))
        gesendet = self.gesendete_texte("/v1/messages")
        self.assertIn(GESPRAECH[0], gesendet)
        self.assertIn("In Sorso sind es 15 Grad", gesendet)

    def test_heimatwetter_ohne_ki_bleibt_lokal(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev, text = self.zug("Wie ist das Wetter?")
        self.assertTrue(text.startswith("In Vaihingen an der Enz"))
        self.zug("Erzähl mir einen Witz", self.gid(ev))
        self.assertNotIn("Wie ist das Wetter?", self.gesendete_texte("/v1/messages"), "the home place stays local")

    def test_ki_hat_gerade_uebers_wetter_geredet(self):
        ev, _ = self.zug("Und wie wird das Wetter in Sorso?")
        self.assertEqual(len(self.ki.an("/api/chat")), 1, "'Und …' goes to the AI")
        self.zug("Wie wird das Wetter in Frankfurt?", self.gid(ev))
        self.assertEqual(len(self.ki.an("/api/chat")), 2, "the AI was talking about the weather: it goes on")
        self.assertIn("Wetter in Frankfurt am Main jetzt", self.system())

    def test_ohne_vorgespraech_gilt_der_wohnort(self):
        _, text = self.zug("Wie ist das Wetter heute, sonnig oder bedeckt?")
        self.assertTrue(text.startswith("In Vaihingen an der Enz sind es"), text)
        self.zug(GESPRAECH[2])
        self.assertNotIn("Wetter in", self.system(), "'wie ist es da' alone is no weather question")

    def test_merk_dir_das_geht_an_die_ki(self):
        ev, text = self.zug("Merk dir das")
        self.assertEqual(text, "Hallo Welt")
        self.assertNotIn("das", [n["text"] for n in self.app.dienste["gedaechtnis"].alle()])
        _, text = self.zug("Merk dir, dass ich Sorso mag")
        self.assertTrue(text.startswith("Gemerkt"), text)


# sentence -> (place in the answer, several days?) with Sparmodus, answered without AI
SAETZE = (
    ("Wie ist das Wetter in New York?", "New York City", False),
    ("Wie ist das Wetter in New York und die nächsten 3 Tage?", "New York City", True),
    ("Wetter in Kapstadt morgen", "Kapstadt", False),
    ("Regnet es diese Woche auf Mallorca?", "Mallorca", True),
    ("Wie warm wird es heute in Sorso auf Sardinien?", "Sorso", False),
    ("Wie viel Grad hat es in Sorso?", "Sorso", False),
    ("Wird es am Wochenende in Palma auf Mallorca regnen?", "Palma de Mallorca", True),
    ("Wie ist das Wetter in Sorso in Italien?", "Sorso", False),
)


class Weltweit(Basis):
    def setUp(self):
        Basis.setUp(self)
        GEO.setdefault("new york", [ort("New York City", "New York", "Vereinigte Staaten", 40.71, -74.0, 8804190)])
        GEO.setdefault("kapstadt", [ort("Kapstadt", "Westkap", "Südafrika", -33.92, 18.42, 3433441)])

    def test_satztabelle(self):
        for satz, name, mehrere in SAETZE:
            ev = self.chat(satz)
            text = self.typ(ev, "fertig")[0]["text"]
            self.assertTrue(text.startswith("In %s " % name), (satz, text))
            w = self.typ(ev, "aktion")[0]["wetter"]
            self.assertEqual(bool(w.get("mehrere")), mehrere, satz)
        self.assertEqual(self.ki.an("/api/chat"), [], "all of them stand on their own")

    def test_jetzt_und_die_naechsten_tage_in_einer_antwort(self):
        text = self.typ(self.chat(SAETZE[1][0]), "fertig")[0]["text"]
        self.assertTrue(text.startswith("In New York City sind es jetzt 15 Grad, überwiegend klar."), text)
        self.assertIn("Temperaturen von 9 bis 17 Grad", text)
        w = self.w.jetzt("New York", "die nächsten 3 Tage")
        self.assertEqual([t["name"] for t in w["mehrere"]][:2], ["heute", "morgen"])
        self.assertEqual(len(w["mehrere"]), 4)

    def test_blosse_ortsnennung_als_rueckfrage(self):
        ev = self.chat("Wie ist das Wetter in Sorso?")
        self.chat("Und in New York?", gespraech=self.gid(ev))
        system = self.ki.an("/api/chat")[-1]["body"]["messages"][0]["content"]
        self.assertIn("Wetter in New York City jetzt", system)


class Weiche(unittest.TestCase):
    def test_eigenstaendig(self):
        e = befehle.Ergebnis()
        for satz in ("Wie wird das Wetter morgen in Ulm?", "Erinnere mich in 10 Minuten an den Tee", GESPRAECH[0]):
            self.assertTrue(befehle.eigenstaendig(satz, e), satz)
        for satz in GESPRAECH[1:] + ("Und morgen?", "Warum regnet es?", "Ok, und in Rom?"):
            self.assertFalse(befehle.eigenstaendig(satz, e), satz)
        e.aus_gespraech = True
        self.assertFalse(befehle.eigenstaendig("Wie wird das Wetter morgen?", e), "the place came from the history")


class Cloud(Basis):
    """The AI (Gemini in Ralph's case) gets Open-Meteo, not web pages, for these questions."""

    def test_temperatursuche_wird_zur_vorhersage(self):
        for begriff in ("Temperatur Sorso Sardinien aktuell", "Wetter Sorso Sardinien", "wie viel Grad Sorso"):
            text = self.w.statt_suche(begriff)
            self.assertIsNotNone(text, begriff)
            self.assertIn("Wettervorhersage für Sorso", text)
        self.assertIsNone(self.w.statt_suche("Backofen Temperatur Pizza"))
        self.assertIn("Frag kurz nach", self.w.statt_suche("Wetter Soso"), "unclear place: ask, do not search")

    def test_werkzeug_mit_region(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-test-wetter-")
        self.addCleanup(shutil.rmtree, ordner, ignore_errors=True)
        ktx = schleife.Kontext(self.app, self.app.einstellungen.alle(), lambda e: None, True, ordner)
        lauf = schleife.Lauf(self.app, ktx.s, "gemini", "x", ktx.senden, ktx, {}, threading.Event(), [])
        self.assertIn("Wetter in Sorso jetzt", lauf.werkzeug(1, "wetter", {"ort": "Sorso, Sardinien"}, ""))
        self.assertIn("Region oder Land", next(w for w in lauf.werkzeuge if w.name == "wetter").parameter["ort"])


if __name__ == "__main__":
    unittest.main()
