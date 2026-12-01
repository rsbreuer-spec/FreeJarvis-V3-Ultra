# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""World map flight layer: the visible map counts, no silent caps, honest sentences. No network: json_holen is replaced."""
import unittest
import urllib.error

import helfer  # noqa: F401
from jarvis.module import welt


def st(lat, lon, name="TEST1", boden=False, hoehe=10000.0):
    return ["abc123", name, "X", 0, 0, lon, lat, hoehe, boden, 200.0, 90.0]


def ac(lat, lon, name="ADSB1", alt=30000):
    return {"hex": "abc", "flight": name + "  ", "lat": lat, "lon": lon, "alt_baro": alt}


class Fluege(unittest.TestCase):
    def setUp(self):
        self.alt, self.urls = welt.json_holen, []
        self.adsb, self.opensky = {"ac": []}, {"states": None}
        welt.json_holen = self.holen
        welt._CACHE.clear()
        self.addCleanup(setattr, welt, "json_holen", self.alt)
        self.addCleanup(welt._CACHE.clear)

    def holen(self, url, zeit=12):
        self.urls.append(url)
        antwort = self.adsb if "adsb.fi" in url else self.opensky
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    def karte(self, s, w, n, o):
        r = welt.flugzeuge_ausschnitt(*welt.karten_ausschnitt(s, w, n, o))
        return r, welt.auswerten("flugzeuge", r)

    def test_kleiner_ausschnitt_nimmt_adsb_v3_und_schneidet_zu(self):
        self.adsb = {"ac": [ac(50.0, 8.5), ac(50.1, 8.6, alt="ground"), ac(53.0, 8.5, "WEIT")]}
        r, satz = self.karte(49.0, 7.0, 51.0, 10.0)
        self.assertEqual((r["anzahl"], r["quelle"], r["punkte"][0]["name"]), (1, "adsb.fi", "ADSB1"))
        self.assertEqual(len(self.urls), 1)
        self.assertIn("/api/v3/lat/50.000/lon/8.500/dist/", self.urls[0])
        self.assertEqual(satz, "Live-Flugverkehr im sichtbaren Kartenausschnitt: ein Flugzeug in der Luft empfangen. "
                               "Am höchsten fliegt ADSB1 mit rund 9.100 Metern. Quelle: adsb.fi.")

    def test_grosser_ausschnitt_zaehlt_alles(self):
        self.opensky = {"states": [st(40 + i % 20, i % 30, "F%d" % i) for i in range(3000)]
                        + [st(50, 10, boden=True), st(-30, 10, "SUED")]}
        r, satz = self.karte(30.0, -20.0, 70.0, 40.0)
        self.assertEqual((r["anzahl"], len(r["punkte"])), (3000, welt.FLUG_ZEICHNEN))
        self.assertEqual(self.urls, ["https://opensky-network.org/api/states/all"])
        self.assertIn("im sichtbaren Kartenausschnitt: 3.000 Flugzeuge in der Luft empfangen, 1.500 davon eingezeichnet.", satz)
        self.karte(35.0, -10.0, 75.0, 50.0)
        self.assertEqual(len(self.urls), 1, "panning a large view reuses the world data")

    def test_mittlerer_ausschnitt_fragt_nur_den_kasten(self):
        self.opensky = {"states": [st(50, 8)]}
        r, _ = self.karte(45.0, 0.0, 55.0, 16.0)
        self.assertEqual(r["anzahl"], 1)
        self.assertEqual(self.urls, ["https://opensky-network.org/api/states/all?lamin=45.0&lomin=0.0&lamax=55.0&lomax=16.0"])

    def test_datumsgrenze_und_ganze_welt(self):
        self.opensky = {"states": [st(0, 175, "OST"), st(0, -175, "WEST"), st(0, 0, "NULL")]}
        r, _ = self.karte(-20.0, 160.0, 20.0, 200.0)
        self.assertEqual(sorted(p["name"] for p in r["punkte"]), ["OST", "WEST"])
        self.assertEqual(self.karte(-20.0, -200.0, 20.0, -160.0)[0]["anzahl"], 2)
        self.assertEqual(self.karte(-90.0, -183.4, 90.0, 203.4)[0]["anzahl"], 3)

    def test_ohne_opensky_nur_ein_teil_und_das_wird_gesagt(self):
        self.opensky = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        self.adsb = {"ac": [ac(50, 10)]}
        r, satz = self.karte(30.0, -20.0, 70.0, 40.0)
        self.assertEqual(r["anzahl"], 1)
        self.assertIn("im Umkreis von rund 460 Kilometern um die Kartenmitte", satz)
        self.assertIn("nicht der ganze Ausschnitt. Das Tageskontingent von OpenSky ist aufgebraucht.", satz)

    def test_leer_ist_nicht_dasselbe_wie_unerreichbar(self):
        _, satz = self.karte(27.5, 6.0, 32.5, 14.0)
        self.assertIn("kein Flugzeug in der Luft empfangen", satz)
        welt._CACHE.clear()
        self.adsb, self.opensky = OSError("weg"), OSError("weg")
        _, satz = self.karte(27.5, 6.0, 32.5, 14.0)
        self.assertEqual(satz, "Gerade sind keine Flugdaten abrufbar.")

    def test_geaendertes_format_faellt_auf_opensky_zurueck(self):
        self.adsb, self.opensky = {"aircraft": []}, {"states": [st(50, 8.5)]}
        r, _ = self.karte(49.0, 7.0, 51.0, 10.0)
        self.assertEqual((r["anzahl"], r["quelle"]), (1, "OpenSky Network"))

    def test_gesprochene_frage_nennt_den_umkreis(self):
        self.adsb = {"ac": [ac(50, 8.5), ac(50.2, 8.5, "ZWEI", 40000)]}
        r = welt.flugzeuge(50.0, 8.6, 150)
        self.assertEqual(welt.auswerten("flugzeuge", r, 50.0, 8.6, "Frankfurt"),
                         "Live-Flugverkehr im Umkreis von rund 280 Kilometern um Frankfurt: 2 Flugzeuge in der Luft "
                         "empfangen. Am höchsten fliegt ZWEI mit rund 12.200 Metern. Quelle: adsb.fi.")

    def test_unmoegliche_hoehen_zaehlen_nicht(self):
        self.opensky = {"states": [st(50, 8, "KAPUTT", hoehe=37400.0), st(50, 9, "ECHT", hoehe=12000.0)]}
        r, satz = self.karte(45.0, 0.0, 55.0, 16.0)
        self.assertEqual(r["anzahl"], 2)
        self.assertIn("Am höchsten fliegt ECHT mit rund 12.000 Metern.", satz)

    def test_unsinnige_ausschnitte(self):
        for g in ((60, 0, 50, 1), (0, 5, 1, 5), (0, float("nan"), 1, 1), (0, 0, 1, float("inf"))):
            self.assertIsNone(welt.karten_ausschnitt(*g), g)


if __name__ == "__main__":
    unittest.main()
