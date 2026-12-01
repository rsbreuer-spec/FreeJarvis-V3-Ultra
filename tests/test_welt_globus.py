# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""World map as a globe: satellites, rain radar, "Flieg zu <Ort>", the page's own connection rights. No network:
json_holen and the place search are replaced."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest

import helfer
from test_chat import ChatBasis
from test_welt_flug import ac, st
from jarvis.kern import sicherheit
from jarvis.module import welt

NODE = shutil.which("node")


def bahn(nr, name="OBJEKT"):
    d = {k: 0.1 for k in welt.SAT_ZAHLEN}
    d.update({k: "x" for k in welt.SAT_TEXTE})
    d.update(NORAD_CAT_ID=nr, OBJECT_NAME=name, FREMD="<script>")
    return d


class Satelliten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="jarvis-sat-")
        self.addCleanup(shutil.rmtree, self.ordner, True)
        self.alt, self.urls, self.antwort = welt.json_holen, [], None
        self.addCleanup(setattr, welt, "json_holen", self.alt)

        def holen(url, zeit=12):
            self.urls.append(url)
            if isinstance(self.antwort, Exception):
                raise self.antwort
            if "GROUP=stations" in url:
                return [bahn(25544, "ISS (ZARYA)"), {"OBJECT_NAME": "kaputt"}]
            return [bahn(25544, "ISS (ZARYA)"), bahn(20580, "HST")]
        welt.json_holen = holen

    def test_nur_gepruefte_felder_und_stationen(self):
        r = welt.satelliten(self.ordner, jetzt=1_000_000)
        self.assertEqual([(s["NORAD_CAT_ID"], s["station"]) for s in r["satelliten"]], [(25544, True), (20580, False)])
        self.assertNotIn("FREMD", r["satelliten"][0])
        self.assertEqual(r["stand"], 1_000_000)
        self.assertTrue(all(u.startswith("https://celestrak.org/NORAD/elements/gp.php?GROUP=") for u in self.urls))

    def test_hoechstens_alle_zwei_stunden_auch_nach_neustart_und_fehlern(self):
        welt.satelliten(self.ordner, jetzt=1_000_000)
        welt.satelliten(self.ordner, jetzt=1_000_000 + 3600)
        self.assertEqual(len(self.urls), 2, "kept on disk")
        self.antwort = OSError("403")
        r = welt.satelliten(self.ordner, jetzt=1_000_000 + 7300)
        self.assertEqual(len(self.urls), 4)
        self.assertEqual((len(r["satelliten"]), r["stand"]), (2, 1_000_000), "old orbits stay")
        welt.satelliten(self.ordner, jetzt=1_000_000 + 7400)
        self.assertEqual(len(self.urls), 4, "a failure also waits")

    def test_nichts_geladen(self):
        self.antwort = OSError("weg")
        self.assertEqual(welt.satelliten(self.ordner, jetzt=1_000_000), {"satelliten": [], "stand": 0, "quelle": "CelesTrak"})


class Radar(unittest.TestCase):
    def setUp(self):
        alt = welt.json_holen
        self.addCleanup(setattr, welt, "json_holen", alt)

    def antwort(self, host=welt.RADAR_HOST, weg="/v2/radar/abc123"):
        welt.json_holen = lambda url, zeit=12: {"host": host, "radar": {"past": [{"time": 1, "path": "/alt"}, {"time": 2, "path": weg}]}}

    def test_neuestes_bild(self):
        self.antwort()
        self.assertEqual(welt.radar(), {"kacheln": welt.RADAR_HOST + "/v2/radar/abc123/256/{z}/{x}/{y}/2/1_1.png", "zeit": 2,
                                        "quelle": "RainViewer"})

    def test_fremder_rechner_oder_weg(self):
        for kw in ({"host": "https://boese.example"}, {"weg": "/v2/radar/../../x"}, {"weg": "//boese.example"}):
            self.antwort(**kw)
            with self.assertRaises(welt.WeltFehler, msg=kw):
                welt.radar()


class Fliegen(ChatBasis):
    @classmethod
    def vorbereiten(cls, app):
        ChatBasis.vorbereiten.__func__(cls, app)

    def setUp(self):
        ChatBasis.setUp(self)
        self.einstellen(welt_an=True, strikt_lokal=False, websuche=False, agent_modus="steuerzeilen", ort="Vaihingen")
        self.welt = self.app.dienste["welt"]
        self.welt.ziel, self.welt.gesehen = None, 0.0
        wetter = self.app.dienste["wetter"]
        alt = wetter.ort_suchen
        self.addCleanup(setattr, wetter, "ort_suchen", alt)
        self.gesucht = []

        def suchen(ort):
            self.gesucht.append(ort)
            if ort == "Nirgendwo":
                from jarvis.module.wetter import OrtUnbekannt
                raise OrtUnbekannt(ort)
            return 53.55, 9.99, ort.title()
        wetter.ort_suchen = suchen

    def aktion(self, text):
        return [e for e in self.chat(text) if e.get("t") == "aktion" and e.get("typ") == "karte_flug"]

    def test_befehle(self):
        for text, ort in (("Flieg zu Hamburg", "Hamburg"), ("Hey Jarvis, flieg mal nach New York.", "New York"),
                          ("Zoom auf der Karte nach Rom bitte", "Rom"), ("Zeig mir Köln auf der Karte", "Köln"),
                          ("Flieg nach Hause", "Vaihingen")):
            self.gesucht.clear()
            a = self.aktion(text)
            self.assertEqual((len(a), self.gesucht), (1, [ort]), text)
            self.assertFalse(a[0]["offen"])

    def test_kein_befehl(self):
        for text in ("Ich fliege nach Mallorca", "Wann sollte ich nach Rom fliegen?", "Zeig mir Flugzeuge auf der Karte",
                     "Zeig mir die ISS auf der Karte", "Zeig mir die Nachrichten auf der Karte"):
            self.welt.ziel = None
            self.assertEqual(self.aktion(text), [], text)
            self.assertIsNone(self.welt.ziel, text)

    def test_unbekannter_ort(self):
        ev = self.chat("Flieg zu Nirgendwo")
        self.assertFalse([e for e in ev if e.get("typ") == "karte_flug"])
        self.assertIsNone(self.welt.ziel)

    def test_ziel_fuer_die_karte(self):
        _, _, j = self.get("/api/welt/ziel")
        self.assertIsNone(j["ziel"])
        a = self.aktion("Flieg zu Hamburg")
        self.assertTrue(a[0]["offen"], "the map page asked just now")
        _, _, j = self.get("/api/welt/ziel")
        self.assertEqual((j["ziel"]["name"], j["ziel"]["lat"]), ("Hamburg", 53.55))
        erste = j["ziel"]["nr"]
        self.welt.fliegen("Bremen", self.app.einstellungen.alle())
        _, _, j = self.get("/api/welt/ziel")
        self.assertGreater(j["ziel"]["nr"], erste)
        self.welt.ziel["zeit"] = time.time() - welt.ZIEL_GILT - 1
        self.assertIsNone(self.get("/api/welt/ziel")[2]["ziel"])

    def test_gebiet_fuer_die_karte(self):
        _, _, j = self.get("/api/welt/gebiet")
        self.assertEqual((j["gebiet"], j["name"]), ([27.0, -32.0, 72.0, 45.0], "Europa & Mittelmeer"))
        self.einstellen(welt_gebiet="35, -10, 60, 30")
        self.assertEqual(self.get("/api/welt/gebiet")[2]["name"], "eingestelltes Gebiet")
        self.einstellen(welt_gebiet=welt.GEBIET_STANDARD)

    def test_werkzeug(self):
        self.einstellen(pc_an=False)
        self.ki.folge = {"/api/chat": ['[werkzeug: karte_fliegen | {"ort": "Hamburg"}]', "[fertig: ok]"]}
        ev = self.chat("Mission: Zeig den Hafen")
        self.assertTrue([e for e in ev if e.get("typ") == "karte_flug"], ev)
        self.assertEqual(self.welt.ziel["name"], "Hamburg")

    def test_aus_und_strikt_lokal(self):
        for werte in ({"welt_an": False}, {"strikt_lokal": True}):
            self.einstellen(**werte)
            self.assertEqual(self.aktion("Flieg zu Hamburg"), [], werte)
            self.assertFalse(self.get("/api/welt/satelliten")[2]["ok"])
            self.assertFalse(self.get("/api/welt/radar")[2]["ok"])
            self.einstellen(welt_an=True, strikt_lokal=False)

    def test_verbindungen_nur_fuer_die_kartenseite(self):
        def csp(pfad):
            return self.roh("GET", pfad)[1].getheader("Content-Security-Policy")
        for seite in welt.KARTEN_SEITEN:
            kopf = dict(sicherheit.schutz_kopf(seite))["Content-Security-Policy"]
            self.assertIn("connect-src 'self' https://tiles.openfreemap.org https://gibs.earthdata.nasa.gov https://tilecache.rainviewer.com;", kopf)
        self.assertIn("openfreemap", csp("/welt.html"))
        for pfad in ("/index.html", "/gehirn.html", "/welt.html%2e", "/app/welt.js"):
            self.assertNotIn("openfreemap", csp(pfad), pfad)
        self.assertNotIn("openstreetmap", csp("/welt.html"))
        self.einstellen(strikt_lokal=True)
        self.assertNotIn("openfreemap", csp("/welt.html"))


class Gebiet(unittest.TestCase):
    """Live data only for Europe and the Mediterranean; outside nothing is asked."""

    def setUp(self):
        alt, self.urls, self.adsb, self.opensky = welt.json_holen, [], {"ac": []}, {"states": []}
        self.addCleanup(setattr, welt, "json_holen", alt)
        welt._CACHE.clear()
        self.addCleanup(welt._CACHE.clear)

        def holen(url, zeit=12):
            self.urls.append(url)
            return self.adsb if "adsb.fi" in url else self.opensky
        welt.json_holen = holen

    def karte(self, s, w, n, o):
        r = welt.flugzeuge_ausschnitt(*welt.karten_ausschnitt(s, w, n, o), gebiet=welt.GEBIET)
        return r, welt.auswerten("flugzeuge", r)

    def test_alle_inseln_liegen_drin(self):
        orte = {"Korsika": (42.1, 9.1), "Sardinien": (40.0, 9.0), "Mallorca": (39.6, 2.9), "El Hierro": (27.75, -18.0),
                "Fuerteventura": (28.4, -14.0), "Madeira": (32.75, -16.95), "Flores (Azoren)": (39.45, -31.2),
                "Santa Maria (Azoren)": (36.97, -25.1), "Malta": (35.9, 14.4), "Kreta": (35.2, 24.9),
                "Zypern": (35.1, 33.4), "Island West": (65.5, -24.5), "Nordkap": (71.17, 25.8)}
        for name, (lat, lon) in orte.items():
            self.assertTrue(welt.im_gebiet(lat, lon, welt.GEBIET), name)

    def test_ausserhalb_keine_abfrage(self):
        for kasten in ((30.0, -100.0, 50.0, -60.0), (-40.0, 0.0, 10.0, 30.0), (30.0, 100.0, 60.0, 140.0)):
            r, satz = self.karte(*kasten)
            self.assertEqual((r["anzahl"], r["takt"], r["ausserhalb"]), (0, 0, True), kasten)
            self.assertEqual(satz, "Live-Daten gibt es nur für Europa & Mittelmeer, dieser Ausschnitt liegt außerhalb.")
        r = welt.flugzeuge(35.7, 139.7, 150, welt.GEBIET)
        self.assertIn("Tokio liegt außerhalb", welt.auswerten("flugzeuge", r, 35.7, 139.7, "Tokio"))
        self.assertEqual(self.urls, [])

    def test_ganze_welt_fragt_nur_das_gebiet(self):
        self.opensky = {"states": [st(50, 8, "DRIN"), st(40, -74, "NEWYORK")]}
        r, satz = self.karte(-90.0, -183.4, 90.0, 203.4)
        self.assertEqual(self.urls, ["https://opensky-network.org/api/states/all?lamin=27.0&lomin=-32.0&lamax=72.0&lomax=45.0"])
        self.assertEqual([p["name"] for p in r["punkte"]], ["DRIN"])
        self.assertIn("im sichtbaren Teil (nur Europa & Mittelmeer): ein Flugzeug", satz)
        self.karte(30.0, -20.0, 70.0, 40.0)
        self.assertEqual(len(self.urls), 1, "panning inside the area reuses the data")

    def test_randausschnitt_wird_beschnitten(self):
        self.opensky = {"states": [st(50, -30, "DRIN"), st(50, -35, "DRAUSSEN")]}
        r, _ = self.karte(45.0, -50.0, 55.0, -20.0)
        self.assertEqual(self.urls, ["https://opensky-network.org/api/states/all?lamin=45.0&lomin=-32.0&lamax=55.0&lomax=-20.0"])
        self.assertEqual([p["name"] for p in r["punkte"]], ["DRIN"])

    def test_klein_im_gebiet(self):
        self.adsb = {"ac": [ac(50.0, 8.5)]}
        r, satz = self.karte(49.0, 7.0, 51.0, 10.0)
        self.assertEqual((r["anzahl"], r["teil"], r["takt"]), (1, False, 15))
        self.assertIn("im sichtbaren Kartenausschnitt", satz)

    def test_einstellung(self):
        self.assertEqual(welt.gebiet_lesen(welt.GEBIET_STANDARD), welt.GEBIET)
        self.assertEqual(welt.gebiet_lesen("35, -10, 60, 30"), (35.0, -10.0, 60.0, 30.0))
        for murks in ("", "abc", "1,2,3", "60,0,50,1", "0,0,95,1", "0,nan,1,1", None):
            self.assertEqual(welt.gebiet_lesen(murks), welt.GEBIET, murks)
        self.assertEqual(welt.gebiet_name((35.0, -10.0, 60.0, 30.0)), "das eingestellte Gebiet")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Himmel(unittest.TestCase):
    def test_sonne_nacht_und_spuren(self):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", "welt_himmel.mjs")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
