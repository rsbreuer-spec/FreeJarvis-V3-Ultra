# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The layout of the Zentrale: the bare header, the dock, the places plugins mount into, widget window positions,
the window workspace (sizes, orb, windows of Jarvis)."""
import os
import re
import shutil
import subprocess
import unittest

import helfer

WEB = os.path.join(helfer.WURZEL, "web")
PLUGINS = os.path.join(helfer.WURZEL, "plugins")
NODE = shutil.which("node")


def lesen(*teile):
    with open(os.path.join(WEB, *teile), encoding="utf-8") as f:
        return f.read()


class Aufbau(unittest.TestCase):
    def test_kopfzeile_modell_stimme_status_waechter(self):
        html = lesen("index.html")
        kopf = html[html.index("<header"):html.index("</header>")]
        self.assertEqual(re.findall(r'id="([^"]+)"', kopf), ["titel", "modellwahl", "stimmwahl", "kopf-status", "kopf-wer"])
        self.assertEqual(kopf.count('<label class="modellwahl'), 2, "both lists in the same style")
        self.assertEqual(re.findall(r'<span class="kopf-name">([^<]+)</span>\s*<select', kopf), ["KI-Modell", "Stimme"])
        self.assertLess(kopf.index('id="kopf-status"'), kopf.index('class="waechter-platz"'))
        css = lesen("app", "zentrale.css")
        self.assertIn(".kopf-name { display: none; }", css[css.index("@media (max-width: 899px)"):])
        for art, farbe in (("hoeren", "hoeren"), ("denken", "denken"), ("sprechen", "sprechen"), ("fehler", "fehler")):
            self.assertRegex(css, r'\.kopf-status\[data-art="%s"\] \{ --farbe: var\(--zustand-%s,' % (art, farbe))
        self.assertIn('"--zustand-" + name', lesen("app", "buehne.js"), "the colours of the orb")
        self.assertIn('class="waechter-platz"', kopf)
        for weg in ("<button", "<a ", "<nav", "<input"):
            self.assertNotIn(weg, kopf)

    def test_dock(self):
        """Exactly these entries, in this order, each with its name as the tooltip."""
        html = lesen("index.html")
        dock = re.search(r'<nav class="dock glas"[\s\S]*?</nav>', html).group(0)
        eintraege = re.findall(r'<(?:a|button)\b[^>]*?(?:href|data-ziel)="([^"]+)"[\s\S]*?#([a-z]+)"[\s\S]*?<span>([^<]+)</span>', dock)
        self.assertEqual(eintraege, [
            ("gespraeche", "verlauf", "Gespräche"), ("/gehirn.html", "gehirn", "Gedächtnis"),
            ("/studio.html", "studio", "Workflow Studio"), ("/welt.html", "welt", "Weltkarte"),
            ("chat", "chat", "Nachrichten"), ("/einstellungen.html", "einstellungen", "Einstellungen")])
        css = lesen("app", "zentrale.css")
        self.assertIn("prefers-reduced-motion: no-preference", css, "the hover enlargement can be switched off")
        self.assertIn(".dock > .offen::after", css, "a dot under open windows")
        self.assertIn("--dock-hoch", css, "a bar at the bottom of the phone")

    def test_dock_laesst_sich_verschieben(self):
        """A grip of its own, the place kept in the browser, never by the entries; a fixed bar on the phone."""
        html, css, js = lesen("index.html"), lesen("app", "zentrale.css"), lesen("app", "fenster.js")
        dock = re.search(r'<nav class="dock glas"[\s\S]*?</nav>', html).group(0)
        self.assertRegex(dock, r'^<nav[^>]*>\s*<button type="button" class="dock-griff"[^>]*aria-label="[^"]+"')
        self.assertIn("R.greifen(griff, ziehen)", js)
        self.assertIn("aus: (e) => e.target !== dock", js)
        self.assertIn('"dblclick"', js)
        self.assertIn('"jarvis-dock"', js)
        self.assertIn(".dock > .dock-griff { display: none; }", css[css.index("@media (max-width: 899px)"):])

    def test_ausgeblendetes_bleibt_fuer_die_skripte_da(self):
        html = lesen("index.html")
        verborgen = html[html.index('<div class="verborgen" hidden>'):html.index('<p id="zustand"')]
        for kennung in ("ort", "modell", "k-kamera", "k-bildschirm", "k-objekte", "k-gesicht", "k-gesten"):
            self.assertIn('id="%s"' % kennung, verborgen)
        # the setup assistant renames this link (app/einrichtung-start.js)
        self.assertIn('<span id="einrichtung-link">Einrichtung</span></a>', verborgen)
        self.assertRegex(html, r'<p id="zustand" class="nur-vorlesen" aria-live="polite">')

    def test_einrichtung_und_widgets_in_den_einstellungen(self):
        js = lesen("kern", "einstellungen.js")
        self.assertIn('"Einrichtung starten"', js)
        self.assertIn('o.schluessel === "widgets"', js)
        namen = re.search(r"const TITEL = \{([^}]+)\}", lesen("app", "widgets.js")).group(1)
        for kennung in re.findall(r"(\w+):", namen):
            self.assertRegex(js, r"const WIDGETS = \{[^}]*\b%s:" % kennung)
        self.assertIn('addEventListener("contextmenu"', lesen("app", "widgets.js"), "right click on the background")

    def test_einhaengepunkte_der_plugins(self):
        """anwesenheit mounts into its place in the header; geminilive takes the orb and the space above the dock."""
        html = lesen("index.html")
        self.assertRegex(html, r'<body class="zentrale">')
        self.assertRegex(html, r'<header class="oben glas">')
        for kennung in ("chat-panel", "nachrichten", "mikro"):
            self.assertIn('id="%s"' % kennung, html)
        self.assertIn('class="buehne-texte"', html)
        self.assertIn("J.orbKnopf = function", lesen("app", "fenster.js"))
        for pid, name, stuecke in (("anwesenheit", "waechter.js", ('".zentrale > .oben > .waechter-platz"',)),
                                   ("geminilive", "zentrale.js", ("J.orbKnopf(", '".buehne-texte"'))):
            with open(os.path.join(PLUGINS, pid, "web", name), encoding="utf-8") as f:
                js = f.read()
            for stueck in stuecke:
                self.assertIn(stueck, js, name)
            for alt in ('".oben"', ".schiene", ".werkzeuge"):
                self.assertNotIn(alt, js, name)

    def test_arbeitsbereich(self):
        """Chat panel, orb and the windows of Jarvis are part of the workspace (app/fenster.js)."""
        html = lesen("index.html")
        for stueck in ('id="chat-kopf"', 'id="chat-zu"', 'class="orb-griff"', 'class="orb-groesse"',
                       'id="jarvis-fenster"', 'src="/app/wetterbild.js"'):
            self.assertIn(stueck, html)
        self.assertLess(html.index("/app/shell.js"), html.index("/app/fenster.js"))
        self.assertLess(html.index("/app/wetterbild.js"), html.index("/app/widgets.js"))
        for datei in ("fenster.js", "wetterbild.js"):
            js = lesen("app", datei)
            for verboten in ("innerHTML", "insertAdjacentHTML", "eval(", "new Function", "http://", "https://"):
                self.assertNotIn(verboten, js.replace("http://www.w3.org/2000/svg", ""), datei)

    def test_inhalt_folgt_der_fenstergroesse(self):
        """Resized windows adapt what they show: container queries per widget, the chat and the windows of Jarvis."""
        css, js = lesen("app", "zentrale.css"), lesen("app", "widgets.js")
        self.assertIn("container: fenster / inline-size", css)
        self.assertIn("container-type: size", css, "windows with a height of their own may adapt to it")
        self.assertIn('class: "inhalt w-" + id', js)
        abfragen = re.findall(r"@container (\w+) \(([^{]*)\{((?:[^{}]*\{[^{}]*\})*)", css)
        for widget in ("w-ki", "w-kosten", "w-system", "w-wetter", "w-gedaechtnis"):
            self.assertTrue([a for a in abfragen if widget in a[2] or widget == "w-gedaechtnis" and "notizen" in a[2]], widget)
        for widget in ("w-uhr", "w-ki", "w-kosten"):
            self.assertRegex(css, r"\.%s [^{]*\{[^}]*cqw" % widget, widget + ": values grow with the window")
        self.assertRegex(css, r"\.wetter-jetzt \.wb \{[^}]*cqw")
        self.assertIn("container: chat / inline-size", css)
        self.assertIn("ResizeObserver", lesen("kern", "sinne.js"), "the chart of the chat is drawn again")
        self.assertRegex(lesen("index.html"), r'id="senden"[^>]*><svg[\s\S]*?<span>Senden</span></button>')

    def test_zustandsfarben_haben_stile(self):
        css = lesen("app", "zentrale.css")
        js = lesen("app", "buehne.js")
        for zustand in ("ruhe", "hoeren", "denken", "sprechen", "fehler"):
            self.assertIn('body[data-orb="%s"]' % zustand, css)
        for schluessel in ("zustand_farbe_", "zustand_sprechen"):
            self.assertIn(schluessel, js)


@unittest.skipUnless(NODE, "node nicht installiert")
class Fenster(unittest.TestCase):
    def node(self, datei):
        r = subprocess.run([NODE, os.path.join(helfer.WURZEL, "tests", datei)], capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_anordnung_im_browsercode(self):
        self.node("fenster.js")

    def test_arbeitsbereich_im_browsercode(self):
        self.node("raum.js")

    def test_stimmwahl_im_browsercode(self):
        self.node("stimmwahl.js")

    def test_kopfstatus_im_browsercode(self):
        self.node("kopfstatus.js")

    def test_stimme_per_zuruf_im_browsercode(self):
        self.node("zuruf.js")


if __name__ == "__main__":
    unittest.main()
