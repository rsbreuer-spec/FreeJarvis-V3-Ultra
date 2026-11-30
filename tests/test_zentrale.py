# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The layout of the Zentrale: navigation in the header, the places plugins mount into, widget window positions."""
import os
import re
import shutil
import subprocess
import unittest

import helfer

WEB = os.path.join(helfer.WURZEL, "web")
NODE = shutil.which("node")


def lesen(*teile):
    with open(os.path.join(WEB, *teile), encoding="utf-8") as f:
        return f.read()


class Aufbau(unittest.TestCase):
    def test_navigation_steht_in_der_kopfzeile(self):
        html = lesen("index.html")
        kopf = html[html.index("<header"):html.index("</header>")]
        for ziel in ('data-ziel="chat"', 'data-ziel="gespraeche"', 'href="/gehirn.html"', 'href="/studio.html"',
                     'href="/welt.html"', 'href="/einstellungen.html"', 'href="/einrichtung.html"', 'id="modellwahl"',
                     'id="zustand"', 'id="widget-knopf"'):
            self.assertIn(ziel, kopf)
        self.assertEqual(len(re.findall(r"<nav class=\"schiene\"", html)), 1)

    def test_einhaengepunkte_der_plugins(self):
        """geminilive and anwesenheit insert before .werkzeuge in header.oben and find the chat button by .schiene."""
        html = lesen("index.html")
        self.assertRegex(html, r'<body class="zentrale">')
        self.assertRegex(html, r'<header class="oben glas">')
        self.assertRegex(html, r'(?m)^  <span class="werkzeuge">', "direct child of the header")
        self.assertRegex(html, r'class="schiene"[\s\S]*data-ziel="chat"')
        for kennung in ("chat-panel", "nachrichten", "ort", "mikro", "k-kamera", "k-bildschirm"):
            self.assertIn('id="%s"' % kennung, html)
        # the setup assistant renames this link (app/einrichtung-start.js): the icon must stay outside of it
        self.assertIn('<span id="einrichtung-link">Einrichtung</span></a>', html)

    def test_zustandsfarben_haben_stile(self):
        css = lesen("app", "zentrale.css")
        js = lesen("app", "buehne.js")
        for zustand in ("ruhe", "hoeren", "denken", "sprechen", "fehler"):
            self.assertIn('body[data-orb="%s"]' % zustand, css)
        for schluessel in ("zustand_farbe_", "zustand_sprechen"):
            self.assertIn(schluessel, js)


@unittest.skipUnless(NODE, "node nicht installiert")
class Fenster(unittest.TestCase):
    def test_anordnung_im_browsercode(self):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", "fenster.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
