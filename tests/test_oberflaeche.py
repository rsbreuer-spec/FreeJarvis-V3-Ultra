# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Phase 4a: Oberfläche. Prüft, was ohne echten Browser prüfbar ist: Dateien, Verweise, CSP-Tauglichkeit,
dass die Skripte nur Text einsetzen und dass neue Einstellungen gültig sind."""
import os
import re
import unittest

import helfer
from helfer import ServerTest
from jarvis.app import STANDARD_MODULE

WEB = os.path.join(helfer.WURZEL, "web")


def lesen(*teile):
    with open(os.path.join(WEB, *teile), encoding="utf-8") as f:
        return f.read()


class Dateien(unittest.TestCase):
    SEITEN = ("index.html", "einstellungen.html", "gehirn.html", "studio.html", "welt.html", "koppeln.html", "lizenz.html",
              "einrichtung.html")

    def test_keine_inline_skripte_und_handler(self):
        for seite in self.SEITEN:
            html = lesen(seite)
            self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), seite + ": Inline-Skript")
            self.assertIsNone(re.search(r"\son[a-z]+\s*=", html, re.I), seite + ": Inline-Handler (onclick …)")
            self.assertNotIn("javascript:", html)

    def test_alle_verweise_existieren(self):
        for seite in self.SEITEN:
            for pfad in re.findall(r'(?:src|href)="(/[^"#?]+)"', lesen(seite)):
                if pfad == "/" or pfad.startswith("/api/"):      # Schnittstellen, keine Dateien
                    continue
                self.assertTrue(os.path.isfile(os.path.join(WEB, *pfad.strip("/").split("/"))), seite + " -> " + pfad)

    def test_chat_findet_seine_elemente(self):
        html = lesen("index.html")
        ids = set(re.findall(r'id="([^"]+)"', html))
        for datei in ("kern/chat.js", "kern/sinne.js", "app/shell.js", "app/stimme.js"):
            for gesucht in re.findall(r'\$\("([a-z0-9-]+)"\)', lesen(*datei.split("/"))):
                self.assertIn(gesucht, ids, "%s sucht #%s" % (datei, gesucht))

    def test_kein_innerhtml_mit_daten(self):
        for datei in ("kern/chat.js", "kern/sinne.js", "kern/einstellungen.js", "kern/gesten.js", "app/shell.js",
                      "app/orb.js", "app/stimme.js", "app/widgets.js", "app/gehirn.js", "app/studio.js", "app/welt.js",
                      "app/welt-karte.js", "app/welt-himmel.js",
                      "app/buehne.js", "app/koppeln.js", "app/formen.js", "app/bots-umlauf.js", "app/einrichtung.js",
                      "app/einrichtung-start.js", "app/einrichtung-stimme.js"):
            js = lesen(*datei.split("/"))
            self.assertNotIn("innerHTML", js, datei)
            self.assertNotIn("insertAdjacentHTML", js, datei)
            self.assertNotIn("eval(", js, datei)
            self.assertNotIn("new Function", js, datei)

    def test_plugin_skripte_der_zentrale(self):
        """Gemini Live and the room watcher: text only, no key in the browser, the ids they expect exist."""
        plugins = os.path.join(helfer.WURZEL, "plugins")
        ids = set(re.findall(r'id="([^"]+)"', lesen("index.html")))
        for pid, name in (("geminilive", "live-kern.js"), ("geminilive", "live.js"), ("geminilive", "zentrale.js"),
                          ("geminilive", "leinwand.js"), ("geminilive", "auflegen.js"), ("geminilive", "weckwort.js"),
                          ("geminilive", "weckwort-worker.js"), ("geminilive", "weckwort-pipeline.js"),
                          ("geminilive", "weckwort-mikro.js"), ("geminilive", "weckwort-log.js"),
                          ("geminilive", "weckwort-verifier.js"), ("geminilive", "weckwort-lernen.js"),
                          ("anwesenheit", "waechter.js")):
            with open(os.path.join(plugins, pid, "web", name), encoding="utf-8") as f:
                js = f.read()
            for verboten in ("innerHTML", "insertAdjacentHTML", "eval(", "new Function", "gemini_key", "x-goog-api-key"):
                self.assertNotIn(verboten, js, name)
            if name == "zentrale.js":
                eigene = {"live-stumm", "leinwand"}
                for gesucht in re.findall(r'\$\("([a-z0-9-]+)"\)', js):
                    self.assertIn(gesucht, ids | eigene, "%s sucht #%s" % (name, gesucht))
        with open(os.path.join(plugins, "geminilive", "web", "live.js"), encoding="utf-8") as f:
            self.assertNotIn("new WebSocket", f.read(), "die Verbindung gibt es nur in live-kern.js")

    def test_seiten_finden_ihre_elemente(self):
        for seite, skript in (("gehirn.html", "app/gehirn.js"), ("studio.html", "app/studio.js"), ("welt.html", "app/welt.js"),
                              ("einrichtung.html", "app/einrichtung.js")):
            ids = set(re.findall(r'id="([^"]+)"', lesen(seite)))
            for gesucht in re.findall(r'\$\("([a-z0-9-]+)"\)', lesen(*skript.split("/"))):
                if gesucht.startswith("e-"):
                    continue                     # e-erdbeben usw. werden zusammengesetzt
                self.assertIn(gesucht, ids, "%s sucht #%s" % (skript, gesucht))

    def test_karte_popups_ohne_html(self):
        js = lesen("app", "welt.js")
        self.assertNotIn("setHTML", js, "Popups nur mit DOM-Elementen, nie mit HTML-Text")
        self.assertIn("setDOMContent", js)

    def test_robust_auf_allen_seiten(self):
        # Live-Befunde 4b: Netzfehler dürfen keine unbehandelten Fehler werfen, shell.js läuft auch ohne Zentrale,
        # und die Leinwand (SVG/Canvas) braucht eine echte Größe – sonst ist sie nur 300×150 groß.
        self.assertRegex(lesen("kern", "jarvis.js"), r"try \{ r = await fetch")
        shell = lesen("app", "shell.js")
        self.assertIn('if (!$("liste") || !$("schublade")) return;', shell)
        self.assertIn('if (!sel) return;', shell)
        self.assertRegex(lesen("app", "seite.css"), r"\.leinwand \{[^}]*width: 100vw; height: 100vh")

    def test_strikt_lokal_sperrt_spracheingabe(self):
        js = lesen("app", "stimme.js")
        self.assertIn("strikt_lokal", js)
        # browser recognition (an online service) stays blocked; only the offline fallback voice may listen then
        self.assertRegex(js, r"if \(!M\.lokal && \(!SR \|\| M\.werte\.strikt_lokal\)\) return false")
        self.assertLess(js.index("if (M.lokal) return lokaleErkennung();"), js.index("new SR()"))


class Einstellungen(ServerTest):
    module = STANDARD_MODULE

    def test_neue_optionen(self):
        werte = self.app.einstellungen.alle()
        self.assertEqual(werte["mikro"], "aus", "Mikrofon standardmäßig aus (Datenschutz)")
        self.assertEqual(werte["farbschema"], "dunkel")
        self.assertFalse(werte["weckwort_an"])
        for falsch in ({"farbschema": "neon"}, {"mikro": "heimlich"}, {"widgets": "uhr"}):
            s, _, _ = self.post("/api/einstellungen", {"werte": falsch})
            self.assertEqual(s, 400, falsch)

    def test_seiten_und_skripte_werden_ausgeliefert(self):
        for pfad, art in (("/", "text/html"), ("/einstellungen.html", "text/html"), ("/app/orb.js", "text/javascript"),
                          ("/app/zentrale.css", "text/css")):
            s, r, _ = self.roh("GET", pfad)
            self.assertEqual(s, 200, pfad)
            self.assertTrue(r.getheader("Content-Type").startswith(art), pfad)

    def test_schema_enthaelt_alle_gruppen_mit_titel(self):
        _, _, j = self.get("/api/einstellungen/schema")
        for o in j["optionen"]:
            self.assertTrue(o["titel"] and o["gruppe"], o["schluessel"])


if __name__ == "__main__":
    unittest.main()
