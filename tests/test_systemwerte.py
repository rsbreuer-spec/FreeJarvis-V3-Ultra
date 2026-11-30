# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""System widget values (drives, uptimes, CPU average) and the settings of the orb colours."""
import collections
import shutil
import unittest
from unittest import mock

from helfer import ServerTest
from jarvis.app import STANDARD_MODULE
from jarvis.kern import systemwerte

GB = 2 ** 30
Platz = collections.namedtuple("Platz", "total used free")


def platz(gesamt, frei):
    return Platz(int(gesamt * GB), int((gesamt - frei) * GB), int(frei * GB))


class Uhr(object):
    """Stands in for the module `time`: time only moves when the test says so."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, sekunden):
        self.t += sekunden


class Basis(unittest.TestCase):
    def setUp(self):
        self.uhr = Uhr()
        for name, wert in (("time", self.uhr), ("_CPU", {"verlauf": collections.deque(), "wert": None}),
                           ("_LAUFWERKE", {"zeit": None, "liste": []})):
            p = mock.patch.object(systemwerte, name, wert)
            p.start()
            self.addCleanup(p.stop)


class Laufwerke(Basis):
    def messen(self, platten):
        def usage(pfad):
            if isinstance(platten[pfad], Exception):
                raise platten[pfad]
            return platten[pfad]
        with mock.patch.object(systemwerte, "_laufwerk_pfade", lambda: list(platten)), \
                mock.patch.object(systemwerte.shutil, "disk_usage", usage):
            return systemwerte.laufwerke()

    def test_liste_mit_frei_und_gesamt(self):
        l = self.messen({"C:\\": platz(439, 35), "E:\\": platz(931, 338)})
        self.assertEqual([x["name"] for x in l], ["C:", "E:"])
        self.assertEqual((l[0]["frei"], l[0]["gesamt"], l[0]["belegt"]), (35, 439, 92))

    def test_knapp_unter_zehn_prozent_oder_30_gb(self):
        l = self.messen({"C:\\": platz(439, 35),        # 8 % free
                         "D:\\": platz(100, 29),        # 29 % free, but under 30 GB
                         "E:\\": platz(2000, 150),      # 7.5 % free, although 150 GB
                         "F:\\": platz(300, 31)})       # 10.3 % and 31 GB: fine
        self.assertEqual({x["name"]: x["knapp"] for x in l}, {"C:": True, "D:": True, "E:": True, "F:": False})

    def test_laufwerk_ohne_antwort_faellt_weg(self):
        l = self.messen({"C:\\": platz(439, 35), "G:\\": OSError("Gerät nicht bereit"), "H:\\": Platz(0, 0, 0)})
        self.assertEqual([x["name"] for x in l], ["C:"])

    def test_werte_werden_kurz_gemerkt_und_dann_neu_gelesen(self):
        self.assertEqual(self.messen({"C:\\": platz(439, 35)})[0]["frei"], 35)
        self.uhr.t += systemwerte.LAUFWERK_ALTER - 1
        self.assertEqual(self.messen({"C:\\": platz(439, 80)})[0]["frei"], 35)
        self.uhr.t += 2                                  # cleaned up: the new value shows without a restart
        neu = self.messen({"C:\\": platz(439, 80)})[0]
        self.assertEqual((neu["frei"], neu["knapp"]), (80, False))
        self.assertLessEqual(systemwerte.LAUFWERK_ALTER, 15)

    def test_echte_laufwerke_dieses_rechners(self):
        l = systemwerte.laufwerke()
        self.assertTrue(l)
        for x in l:
            self.assertLessEqual(x["frei"], x["gesamt"])
        self.assertTrue(shutil.disk_usage(systemwerte._laufwerk_pfade()[0]).total)


class Cpu(Basis):
    def mit_proben(self, proben):
        p = mock.patch.object(systemwerte, "_cpu_probe", lambda: proben.pop(0))
        p.start()
        self.addCleanup(p.stop)

    def test_erster_aufruf_misst_kurz(self):
        self.mit_proben([(0, 0), (50, 100)])
        self.assertEqual(systemwerte.cpu_prozent(), 50.0)

    def test_mittelt_ueber_die_letzten_sekunden(self):
        # counters are (idle, total): 0 % busy, then 0 %, then a 100 % spike in the last interval
        self.mit_proben([(0, 0), (100, 100), (400, 400), (400, 500)])
        systemwerte.cpu_prozent()                        # first call: 0 to 0.3 s
        self.uhr.t += 3
        self.assertEqual(systemwerte.cpu_prozent(), 0.0)
        self.uhr.t += 3
        self.assertAlmostEqual(systemwerte.cpu_prozent(), 20.0)       # 100 busy of 500, not the 100 % of the spike

    def test_alte_werte_fallen_aus_dem_fenster(self):
        self.mit_proben([(0, 0), (0, 100),                # busy
                         (100, 200),                      # 12 s later: only the sample taken then counts
                         (200, 300)])
        self.assertEqual(systemwerte.cpu_prozent(), 100.0)
        self.uhr.t += systemwerte.CPU_FENSTER + 2
        self.assertEqual(systemwerte.cpu_prozent(), 0.0)  # new short sample: (100,200) to (200,300)

    def test_viele_aufrufe_fuellen_den_verlauf_nicht(self):
        self.mit_proben([(i, 2 * i) for i in range(1, 60)])
        for _ in range(50):
            self.uhr.t += 0.01
            systemwerte.cpu_prozent()
        self.assertLessEqual(len(systemwerte._CPU["verlauf"]), 2)

    def test_nicht_messbar(self):
        self.mit_proben([None])
        self.assertIsNone(systemwerte.cpu_prozent())


class Laufzeit(Basis):
    def test_windows_und_jarvis_getrennt(self):
        with mock.patch.object(systemwerte, "laufzeit_s", lambda: 86400 + 9 * 3600), \
                mock.patch.object(systemwerte, "_GESTARTET", self.uhr.t - 125), \
                mock.patch.object(systemwerte, "cpu_prozent", lambda: 5.0):
            w = systemwerte.messen(".")
        self.assertEqual(w["laufzeit"], "1 Tag 9 Std")
        self.assertEqual(w["jarvis_laufzeit"], "2 Min")
        self.assertIsInstance(w["windows"], bool)
        self.assertIn("Rechner läuft seit 1 Tag 9 Std", systemwerte.satz(w))


class Dienst(ServerTest):
    module = STANDARD_MODULE

    def test_api_system_liefert_laufwerke_und_beide_laufzeiten(self):
        s, _, j = self.get("/api/system")
        self.assertEqual(s, 200)
        for feld in ("cpu", "ram", "laufwerke", "laufzeit", "jarvis_laufzeit", "platte", "platte_frei"):
            self.assertIn(feld, j)

    def test_farben_der_zustaende(self):
        w = self.app.einstellungen.alle()
        self.assertEqual(w["zustand_sprechen"], "grundfarbe")
        farben = ["zustand_farbe_" + n for n in ("ruhe", "hoeren", "denken", "sprechen", "fehler")]
        self.assertEqual(len({w[f] for f in farben}), 5, "every state needs its own default colour")
        s, _, _ = self.post("/api/einstellungen", {"werte": {"zustand_farbe_denken": "#AA5500",
                                                             "zustand_sprechen": "eigene"}})
        self.assertEqual(s, 200)
        self.assertEqual(self.app.einstellungen.wert("zustand_farbe_denken"), "#aa5500")
        for falsch in ({"zustand_farbe_ruhe": "blau"}, {"zustand_farbe_fehler": ""}, {"zustand_sprechen": "bunt"}):
            s, _, _ = self.post("/api/einstellungen", {"werte": falsch})
            self.assertEqual(s, 400, falsch)

    def test_widgets_auswahl_speichern(self):
        s, _, _ = self.post("/api/einstellungen", {"werte": {"widgets": ["system", "uhr"]}})
        self.assertEqual(s, 200)
        self.assertEqual(self.app.einstellungen.wert("widgets"), ["system", "uhr"])
        s, _, _ = self.post("/api/einstellungen", {"werte": {"widgets": []}})
        self.assertEqual(s, 200)


if __name__ == "__main__":
    unittest.main()
