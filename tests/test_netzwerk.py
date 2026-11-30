# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Widget „Netzwerk“: rates from the byte counters, WLAN details from netsh, programs from the TCP table, the route
and the browser part."""
import ctypes
import ipaddress
import os
import shutil
import struct
import subprocess
import unittest
from unittest import mock

import helfer
from helfer import ServerTest
from jarvis.app import STANDARD_MODULE
from jarvis.kern import netstats

NODE = shutil.which("node")

DEUTSCH = """
Es ist 1 Schnittstelle auf dem System vorhanden:

    Name                   : WLAN
    Beschreibung            : Realtek 8821CU Wireless LAN 802.11ac USB NIC
    Physische Adresse       : 00:11:22:33:44:55
    Status                  : Verbunden
    SSID                   : Heim: 5 GHz
    AP BSSID               : 66:77:88:99:aa:bb
    Bereich                   : 5 GHz
    Kanal                : 40
    Netzwerktyp            : Infrastruktur
    Empfangsrate (MBit/s)  : 433.3
    \u0081bertragungsrate (MBit/s) : 390,5
    Signal              : 98%
    RSSI                   : -50
    Profil                 : Heim
"""

ENGLISH = """
There is 1 interface on the system:

    Name                   : Wi-Fi
    State                  : connected
    SSID                   : Home
    BSSID                  : 66:77:88:99:aa:bb
    Band                   : 2.4 GHz
    Channel                : 6
    Receive rate (Mbps)    : 144.4
    Transmit rate (Mbps)   : 72.2
    Signal                 : 41%
"""

GETRENNT = """
    Name                   : WLAN
    Status                  : Getrennt
    Funkstatus           : Hardware Ein
"""


def adapter(nummer, art="wlan", up=True, rx=0, tx=0, name=None, link=433):
    return {"id": nummer, "name": name or art, "kind": art, "up": up, "rx": rx, "tx": tx, "link": link if up else None}


class Uhr(object):
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Durchsatz(unittest.TestCase):
    def setUp(self):
        self.uhr, self.zeilen = Uhr(), []
        self.monitor = netstats.Monitor(lambda: self.zeilen, self.uhr)

    def messen(self, *zeilen, nach=2.0):
        self.uhr.t += nach
        self.zeilen = list(zeilen)
        self.monitor.sample()
        return self.monitor.state()

    def test_rate_aus_der_differenz_in_mbit(self):
        erst = self.messen(adapter(1, rx=1000, tx=500))
        self.assertEqual((erst["adapters"][0]["rx"], erst["history"], erst["peak"]), (None, [], None))
        s = self.messen(adapter(1, rx=1000 + 1500000, tx=500 + 250000))
        self.assertEqual((s["adapters"][0]["rx"], s["adapters"][0]["tx"]), (6.0, 1.0))
        self.assertEqual(s["history"], [[0.0, 6.0, 1.0]])

    def test_verlauf_ist_die_summe_aller_verbundenen_adapter_mit_spitze(self):
        self.messen(adapter(1), adapter(2, "ethernet"))
        self.messen(adapter(1, rx=250000), adapter(2, "ethernet", rx=250000, tx=750000))
        s = self.messen(adapter(1, rx=250000), adapter(2, "ethernet", rx=500000, tx=750000))
        self.assertEqual(s["history"], [[2.0, 2.0, 3.0], [0.0, 1.0, 0.0]])
        self.assertEqual(s["peak"], {"rx": 2.0, "tx": 3.0})

    def test_zaehler_rueckwaerts_ergibt_null(self):
        self.messen(adapter(1, rx=10 ** 9, tx=10 ** 9))
        s = self.messen(adapter(1, rx=100, tx=100))
        self.assertEqual((s["adapters"][0]["rx"], s["adapters"][0]["tx"]), (0, 0))

    def test_nach_standby_und_nach_trennung_keine_rate(self):
        self.messen(adapter(1))
        self.assertIsNone(self.messen(adapter(1, rx=10 ** 9), nach=netstats.GAP_S + 1)["adapters"][0]["rx"])
        self.messen(adapter(1, up=False))
        s = self.messen(adapter(1, rx=2 * 10 ** 9))
        self.assertIsNone(s["adapters"][0]["rx"])
        self.assertEqual(s["history"], [])

    def test_verlauf_behaelt_fuenf_minuten(self):
        for i in range(200):
            s = self.messen(adapter(1, rx=i * 250000))
        self.assertEqual(netstats.HISTORY_S, 300)
        self.assertEqual(len(s["history"]), 151)
        self.assertEqual(s["history"][0][0], 300.0)
        self.uhr.t += netstats.HISTORY_S + 1                     # nothing measured since: the old values fall out
        self.assertEqual(self.monitor.state()["history"], [])

    def test_nicht_messbar(self):
        s = netstats.Monitor(lambda: None, self.uhr)
        s.sample()
        self.assertEqual((s.state()["available"], s.state()["adapters"]), (False, []))

    def test_fehler_beendet_die_hintergrundschleife_nicht(self):
        class Ende(BaseException):
            pass
        aufrufe = []

        def leser():
            aufrufe.append(1)
            if len(aufrufe) == 1:
                raise OSError("kurz weg")
            return [adapter(1)]

        def schlafen(_):
            if len(aufrufe) == 2:
                raise Ende()
        monitor = netstats.Monitor(leser, self.uhr)
        with mock.patch.object(netstats.time, "sleep", schlafen), self.assertRaises(Ende):
            monitor.run()
        self.assertEqual(len(monitor.state()["adapters"]), 1)

    def test_nur_echte_adapter(self):
        art = netstats.adapter_kind
        self.assertEqual((art(71, 1, 9), art(6, 1, 14), art(243, 1, 8)), ("wlan", "ethernet", "mobil"))
        self.assertIsNone(art(6, 0, 0), "vEthernet and other virtual adapters")
        self.assertIsNone(art(53, 0, 0), "Tailscale")
        self.assertIsNone(art(6, 3, 14), "filter layer on a real adapter")
        self.assertIsNone(art(6, 1, 10), "Bluetooth")
        self.assertIsNone(art(24, 1, 0), "loopback")


class Wlan(unittest.TestCase):
    def test_deutsche_ausgabe(self):
        self.assertEqual(netstats.parse_netsh(DEUTSCH), [{
            "name": "WLAN", "ssid": "Heim: 5 GHz", "signal": 98, "band": "5 GHz", "channel": 40,
            "rx_rate": 433.3, "tx_rate": 390.5}])

    def test_englische_ausgabe(self):
        self.assertEqual(netstats.parse_netsh(ENGLISH), [{
            "name": "Wi-Fi", "ssid": "Home", "signal": 41, "band": "2,4 GHz", "channel": 6,
            "rx_rate": 144.4, "tx_rate": 72.2}])

    def test_band_aus_dem_kanal_wenn_windows_keines_nennt(self):
        text = ENGLISH.replace("    Band                   : 2.4 GHz\n", "")
        self.assertEqual(netstats.parse_netsh(text)[0]["band"], "2,4 GHz")
        self.assertEqual(netstats.parse_netsh(text.replace(": 6\n", ": 44\n"))[0]["band"], "5 GHz")

    def test_getrennt_oder_unverstaendlich(self):
        for text in (GETRENNT, "", "Der Dienst wird nicht ausgeführt.", "SSID : ohne Name davor"):
            self.assertEqual(netstats.parse_netsh(text), [], text)

    def netsh(self, ausgabe, code=0):
        ergebnis = subprocess.CompletedProcess([], code, stdout=ausgabe, stderr=b"")
        with mock.patch.object(netstats.os, "name", "nt"), \
                mock.patch.object(netstats.subprocess, "run", return_value=ergebnis) as lauf:
            r = netstats.read_wlan()
        self.assertEqual(lauf.call_args[0][0][1:], ["wlan", "show", "interfaces"], "reading only")
        return r

    def test_aufruf_liest_nur_und_meldet_fehler(self):
        r = self.netsh(ENGLISH.encode("utf-8"))
        self.assertEqual((r["error"], r["networks"][0]["ssid"]), (None, "Home"))
        r = self.netsh(b"location permission", 1)
        self.assertEqual(r["networks"], [])
        self.assertIn("Standort", r["error"])

    def test_hoechstens_alle_30_sekunden(self):
        uhr, aufrufe = Uhr(), []
        gemerkt = netstats.Cached(lambda: aufrufe.append(1) or len(aufrufe), netstats.WLAN_AGE_S, uhr)
        self.assertGreaterEqual(netstats.WLAN_AGE_S, 30)
        self.assertEqual((gemerkt.get(), gemerkt.get()), (1, 1))
        uhr.t += netstats.WLAN_AGE_S - 1
        self.assertEqual(gemerkt.get(), 1)
        uhr.t += 2
        self.assertEqual(gemerkt.get(), 2)

    def test_wer_waehrend_des_lesens_fragt_wartet_nicht(self):
        zwischen = []

        def lesen():
            zwischen.append(gemerkt.get())          # a second caller while the first one is still reading
            return "neu"
        gemerkt = netstats.Cached(lesen, 30, Uhr())
        self.assertEqual(gemerkt.get(), "neu")
        self.assertEqual(zwischen, [None])

    def test_fehlgeschlagenes_lesen_wird_nicht_sofort_wiederholt(self):
        aufrufe = []

        def lesen():
            aufrufe.append(1)
            raise OSError()
        gemerkt = netstats.Cached(lesen, 30, Uhr())
        self.assertEqual((gemerkt.get(), gemerkt.get(), len(aufrufe)), (None, None, 1))


def tabelle4(*zeilen):
    return struct.pack("<I", len(zeilen)) + b"".join(
        struct.pack("<I4s4s4s4sI", zustand, bytes(4), bytes(4), ipaddress.IPv4Address(ziel).packed, bytes(4), pid)
        for zustand, ziel, pid in zeilen) + bytes(64)            # the real buffer is larger than its content


def tabelle6(*zeilen):
    return struct.pack("<I", len(zeilen)) + b"".join(
        struct.pack("<16sII16sIIII", bytes(16), 0, 0, ipaddress.IPv6Address(ziel).packed, 0, 0, zustand, pid)
        for zustand, ziel, pid in zeilen)


class Programme(unittest.TestCase):
    def test_nur_aufgebaute_verbindungen_aus_beiden_tabellen(self):
        v4 = list(netstats.parse_tcp4(tabelle4((5, "93.184.216.34", 10), (2, "0.0.0.0", 11), (8, "1.1.1.1", 12))))
        self.assertEqual(v4, [(ipaddress.ip_address("93.184.216.34"), 10)])
        v6 = list(netstats.parse_tcp6(tabelle6((5, "2606:4700::1111", 20), (11, "2606:4700::1001", 21))))
        self.assertEqual(v6, [(ipaddress.ip_address("2606:4700::1111"), 20)])

    def test_ohne_diesen_pc_heimnetz_und_tailscale(self):
        ziele = ("127.0.0.1", "::1", "100.101.102.103", "fd7a:115c:a1e0::1", "192.168.178.1", "10.0.0.5", "fe80::1",
                 "::ffff:192.168.178.2")
        verbindungen = [(ipaddress.ip_address(z), 1) for z in ziele]
        self.assertEqual(netstats.top_programs(verbindungen, {1: "a.exe"}), [])
        verbindungen.append((ipaddress.ip_address("::ffff:93.184.216.34"), 1))
        self.assertEqual(netstats.top_programs(verbindungen, {1: "a.exe"}), [{"name": "a", "connections": 1}])

    def test_die_fuenf_mit_den_meisten_verbindungen(self):
        ziel = ipaddress.ip_address("93.184.216.34")
        namen = {1: "chrome.exe", 2: "chrome.exe", 3: "Code.exe", 4: "System", 5: "e.exe", 6: "f.exe", 7: "g.exe"}
        anzahl = {1: 3, 2: 4, 3: 5, 4: 2, 5: 2, 6: 1, 7: 1, 99: 6, 0: 50}
        r = netstats.top_programs([(ziel, p) for p, n in anzahl.items() for _ in range(n)], namen)
        self.assertEqual([(x["name"], x["connections"]) for x in r],
                         [("chrome", 7), ("unbekannt", 6), ("Code", 5), ("e", 2), ("System", 2)])


class Hinweise(unittest.TestCase):
    def test_kabel_frei_und_wlan_genutzt(self):
        frei = [adapter(1, "wlan"), adapter(2, "ethernet", up=False)]
        self.assertIn("Netzwerkkabel", netstats.hints(frei, [])[0])
        self.assertEqual(netstats.hints([adapter(1, "wlan"), adapter(2, "ethernet")], []), [])
        self.assertEqual(netstats.hints([adapter(1, "wlan")], []), [], "no cable socket, nothing to suggest")
        self.assertEqual(netstats.hints([adapter(1, "wlan", up=False), adapter(2, "ethernet", up=False)], []), [])

    def test_schwaches_signal_unter_50(self):
        self.assertEqual(netstats.hints([], [{"signal": 50}]), [])
        self.assertIn("49 %", netstats.hints([], [{"signal": 49}])[0])


class Route(ServerTest):
    module = ("system", "netzwerk")

    @classmethod
    def vorbereiten(cls, app):
        cls.monitor_uhr = Uhr()

    def abfragen(self, zeilen, netze=(), programme=()):
        from jarvis.module import netzwerk
        app = type("App", (), {"dienste": {}, "hintergrund": [], "routen": {}})()
        app.route = lambda methode, pfad, funktion: app.routen.update({(methode, pfad): funktion})
        uhr = Uhr()
        monitor = netstats.Monitor(lambda: zeilen, uhr)
        wlan = mock.Mock(return_value={"networks": list(netze), "error": None})
        with mock.patch.object(netstats, "Monitor", lambda: monitor), mock.patch.object(netstats, "read_wlan", wlan), \
                mock.patch.object(netstats, "read_programs", lambda: list(programme)):
            netzwerk.einrichten(app)
        monitor.sample()
        uhr.t += 2
        monitor.sample()
        return app.routen[("GET", "/api/netzwerk")](None), wlan, app

    def test_inhalt_der_antwort(self):
        r, wlan, app = self.abfragen([adapter(1, "wlan"), adapter(2, "ethernet", up=False)],
                                     netze=[{"ssid": "Heim", "signal": 30}], programme=[{"name": "chrome", "connections": 3}])
        self.assertTrue(r["ok"])
        self.assertEqual([a["kind"] for a in r["adapters"]], ["wlan"], "only connected adapters are listed")
        self.assertEqual(r["wlan"][0]["ssid"], "Heim")
        self.assertEqual(r["programs"][0]["name"], "chrome")
        self.assertEqual(len(r["hints"]), 2)
        self.assertEqual((r["window"], r["peak"]), (300, {"rx": 0, "tx": 0}))
        self.assertEqual(len(app.hintergrund), 1, "measured in a background thread")
        wlan.assert_called_once_with()

    def test_ohne_wlan_kein_netsh(self):
        r, wlan, _ = self.abfragen([adapter(2, "ethernet")])
        self.assertEqual((r["wlan"], r["wlan_error"], r["hints"]), ([], None, []))
        wlan.assert_not_called()

    def test_route_ist_angemeldet_und_nur_lesend(self):
        self.assertIn("netzwerk", STANDARD_MODULE)
        with mock.patch.object(netstats, "read_programs", lambda: []):
            s, _, j = self.get("/api/netzwerk")
        self.assertEqual((s, j["ok"]), (200, True))
        self.assertEqual([m for m, p in self.app.routen if p.startswith("/api/netzwerk")], ["GET"])

    def test_widget_auswahl_speichern(self):
        s, _, _ = self.post("/api/einstellungen", {"werte": {"widgets": ["netzwerk", "system"]}})
        self.assertEqual((s, self.app.einstellungen.wert("widgets")), (200, ["netzwerk", "system"]))


@unittest.skipUnless(os.name == "nt", "Windows only")
class EchtesWindows(unittest.TestCase):
    def test_aufbau_der_zaehlerzeile(self):
        self.assertEqual(ctypes.sizeof(netstats._IfRow), 1352)           # sizeof(MIB_IF_ROW2)

    def test_adapter_dieses_rechners(self):
        liste = netstats.read_adapters()
        self.assertIsInstance(liste, list)
        for a in liste:
            self.assertTrue(a["name"])
            self.assertIn(a["kind"], ("wlan", "ethernet", "mobil"))
            self.assertLess(a["rx"], 2 ** 60)

    def test_prozesse_und_verbindungen(self):
        self.assertIn(os.getpid(), netstats.process_names())
        programme = netstats.read_programs()
        self.assertLessEqual(len(programme), netstats.TOP)
        for p in programme:
            self.assertGreater(p["connections"], 0)


class Oberflaeche(unittest.TestCase):
    def test_widget_ist_waehlbar_und_hat_stile(self):
        def lesen(name):
            with open(os.path.join(helfer.WURZEL, "web", "app", name), encoding="utf-8") as f:
                return f.read()
        js, css = lesen("widgets.js"), lesen("zentrale.css")
        self.assertIn('netzwerk: "Netzwerk"', js)
        self.assertIn('J.api("/api/netzwerk")', js)
        self.assertIn("keine Bandbreite pro Programm", js)
        self.assertRegex(css, r"@container fenster [^{]*\{[^@]*w-netzwerk")

    @unittest.skipUnless(NODE, "node fehlt")
    def test_verlauf_im_browsercode(self):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", "netzwerk.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
