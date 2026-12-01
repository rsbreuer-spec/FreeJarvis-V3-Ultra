# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Testphase 1 (23.11.2026): Gemini, Euro, neue Bot-Arten, Gehirn-Oberfläche, Symbole, Marke und Lizenz."""
import base64
import json
import os
import re
import shutil
import tempfile
import unittest

import helfer
from test_chat import ChatBasis
from schein_ki import PNG
from jarvis.ki import anbieter
from jarvis.kern import umzug

WEB = os.path.join(helfer.WURZEL, "web")
GEMINI_KEY = "AIza-gemini-GEHEIM-0123456789abcdef"
BILD = "data:image/png;base64," + base64.b64encode(PNG).decode()


def lesen(*teile):
    with open(os.path.join(helfer.WURZEL, *teile), encoding="utf-8") as f:
        return f.read()


class Testphase1(ChatBasis):
    @classmethod
    def vorbereiten(cls, app):
        ChatBasis.vorbereiten.__func__(cls, app)
        cls.alt_gemini = anbieter.GEMINI_BASIS
        anbieter.GEMINI_BASIS = cls.ki.url + "/gem"

    @classmethod
    def tearDownClass(cls):
        anbieter.GEMINI_BASIS = cls.alt_gemini
        super(Testphase1, cls).tearDownClass()

    # ------------------------------------------------------------------ Gemini
    def test_gemini_chat_mit_eigenem_schluessel(self):
        self.einstellen(anbieter="gemini", modell="gemini-2.5-flash", gemini_key=GEMINI_KEY)
        self.ki.antwort = "Hallo von Gemini"
        ev = self.chat("Wer bist du?")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo von Gemini")
        self.assertTrue(self.typ(ev, "modell")[0]["cloud"], "Gemini zählt immer als Cloud")
        a = self.ki.an("/gem/chat/completions")[-1]
        kopf = {k.lower(): v for k, v in a["kopf"].items()}
        self.assertEqual(kopf["authorization"], "Bearer " + GEMINI_KEY)
        self.assertEqual(a["body"]["model"], "gemini-2.5-flash")
        self.assertEqual(self.ki.an("/v1/chat/completions"), [], "nicht an die ChatGPT-Adresse")

    def test_gemini_modellliste_gefiltert_und_schluessel_geheim(self):
        self.einstellen(gemini_key=GEMINI_KEY)
        r = anbieter.modelle_gemini(self.app.einstellungen.alle())
        self.assertEqual(r["modelle"], ["gemini-2.5-flash"])
        self.assertTrue(self.app.einstellungen.optionen["gemini_key"].geheim)
        s, _, t = self.get("/api/einstellungen")
        self.assertNotIn(GEMINI_KEY, t)

    def test_gemini_strikt_lokal_gesperrt(self):
        self.einstellen(anbieter="gemini", modell="gemini-2.5-flash", gemini_key=GEMINI_KEY, strikt_lokal=True)
        self.chat("Hallo")
        self.assertEqual(self.ki.an("/gem/chat/completions"), [])

    def test_anbieter_klar_benannt(self):
        o = self.app.einstellungen.optionen["anbieter"].beschreibung()
        self.assertEqual(o["wahl"], ["ollama", "claude", "openai", "gemini", "openrouter"])
        self.assertEqual(o["namen"]["openai"].split()[0], "ChatGPT")
        self.assertEqual(o["namen"]["gemini"], "Gemini (Google)")

    # ------------------------------------------------------------------ Euro
    def test_limit_in_euro(self):
        k = self.app.dienste["kosten"]
        self.einstellen(euro_kurs=0.5, kosten_limit=1.0)          # 1 € = 2 US-Dollar
        self.assertAlmostEqual(k.limit_usd(), 2.0)
        heute = __import__("datetime").date.today().isoformat()
        alt = json.loads(json.dumps(k.tage))
        try:
            k.tage.setdefault(heute, {})["claude|test"] = {"ein": 0, "aus": 0, "anfragen": 1, "suchen": 0, "usd": 1.5}
            self.assertEqual(k.sperre_grund("claude", "claude-sonnet-5-5"), "", "1,5 $ = 0,75 € < 1 €")
            k.tage[heute]["claude|test"]["usd"] = 2.5
            grund = k.sperre_grund("claude", "claude-sonnet-5-5")
            self.assertIn("Euro", grund)
            self.assertNotIn("Dollar", grund)
            st = k.stand()
            self.assertEqual(st["waehrung"], "EUR")
            self.assertAlmostEqual(st["monat"]["eur"], st["monat"]["usd"] * 0.5, places=5)
            self.assertTrue(st["gesperrt"])
        finally:
            k.tage = alt

    def test_eigene_preise_in_euro(self):
        k = self.app.dienste["kosten"]
        self.einstellen(euro_kurs=0.8, kosten_preise="gemini-2.5-flash = 0.8 / 1.6")
        self.assertEqual(tuple(round(x, 6) for x in k.preis("gemini", "gemini-2.5-flash")), (1.0, 2.0))

    def test_keine_dollar_in_der_oberflaeche(self):
        for o in self.app.einstellungen.optionen.values():
            self.assertNotIn("Dollar", o.titel.replace("1 US-Dollar", ""), o.schluessel)
        self.assertNotIn('"$"', lesen("web", "app", "widgets.js"))
        self.assertIn("agent_max_eur", self.app.einstellungen.optionen)

    # ------------------------------------------------------------------ Bot-Arten
    def test_bot_arten(self):
        from jarvis.module import bots as bm
        self.assertEqual(list(bm.ARTEN), ["text", "bild", "sprache", "sehen", "suche", "code"])

    def test_sprach_bot_sprache_und_stimme(self):
        self.app.dienste["bots"].speichern([{"name": "Dolmetscher", "art": "sprache", "sprache": "es-ES", "stimme": "Elvira"}])
        ev = self.chat("@Dolmetscher Wo ist der Bahnhof?")
        start = [e for e in self.typ(ev, "bot") if e["phase"] == "start"][0]
        self.assertEqual((start["sprache"], start["stimme"]), ("es-ES", "Elvira"))
        system = self.ki.an("/api/chat")[-1]["body"]["messages"][0]["content"]
        self.assertIn("Spanisch", system)

    def test_code_bot_prompt(self):
        self.app.dienste["bots"].speichern([{"name": "Coder", "art": "code"}])
        self.chat("@Coder Schreib ein Skript, das Dateien zählt")
        body = self.ki.an("/api/chat")[-1]["body"]
        self.assertIn("führst nie Code aus", body["messages"][0]["content"])
        self.assertEqual(body["options"]["num_predict"], 4000)

    def test_such_bot_sucht_zuerst_und_kennzeichnet_fremd(self):
        self.einstellen(websuche=True, suche_dienst="searxng", suche_url=self.ki.url)
        self.app.dienste["bots"].speichern([{"name": "Recherche", "art": "suche"}])
        self.ki.leeren()
        self.chat("@Recherche Was gibt es Neues bei Jarvis?")
        self.assertTrue([a for a in self.ki.anfragen if a["pfad"].startswith("/search?")], "erst suchen")
        letzte = self.ki.an("/api/chat")[-1]["body"]["messages"][-1]["content"]
        self.assertIn("FREMDER TEXT", letzte)
        self.assertIn("Neues von Jarvis.", letzte)

    def test_such_bot_ohne_suche_ehrlich(self):
        self.einstellen(websuche=False)
        self.app.dienste["bots"].speichern([{"name": "Recherche", "art": "suche"}])
        self.chat("@Recherche Wetter morgen?")
        self.assertIn("WEBSUCHE nicht möglich", self.ki.an("/api/chat")[-1]["body"]["messages"][-1]["content"])

    def test_seh_bot_fragt_nach_foto_und_nutzt_seine_ki(self):
        self.einstellen(sehen_an=True, sehen_anbieter="lokal", sehen_modell="sehmodell")
        self.app.dienste["bots"].speichern([{"name": "Auge", "art": "sehen", "quelle": "bildschirm", "modell": "augenmodell",
                                             "rolle": "Prüft Bildschirme"}])
        ev = self.chat("@Auge Was steht da?")
        a = [e for e in self.typ(ev, "aktion") if e.get("typ") == "sehen_bot"][0]
        self.assertEqual((a["quelle"], a["frage"]), ("bildschirm", "Was steht da?"))
        self.assertEqual(self.ki.an("/api/chat"), [], "ohne Foto keine Anfrage an die KI")
        self.ki.antwort = "Ein Fenster."
        s, _, j = self.post("/api/sehen", {"bild": BILD, "quelle": "bildschirm", "frage": a["frage"], "bot": a["id"]})
        self.assertEqual((s, j["antwort"], j["bot"]), (200, "Ein Fenster.", "Auge"))
        body = self.ki.an("/api/chat")[-1]["body"]
        self.assertEqual(body["model"], "augenmodell")
        self.assertIn("Prüft Bildschirme", body["messages"][0]["content"])
        s, _, _ = self.post("/api/sehen", {"bild": BILD, "bot": "gibtsnicht"})
        self.assertEqual(s, 404)

    def test_seh_bot_aus_wenn_kamera_aus(self):
        self.einstellen(sehen_an=False)
        self.app.dienste["bots"].speichern([{"name": "Auge", "art": "sehen"}])
        ev = self.chat("@Auge Was siehst du?")
        self.assertIn("Kamera", self.typ(ev, "fehler")[0]["text"])

    # ------------------------------------------------------------------ Umzug: 2.1 rechnete in US-Dollar
    def test_umzug_rechnet_in_euro_um(self):
        ordner = tempfile.mkdtemp(prefix="jarvis-21-")
        self.addCleanup(shutil.rmtree, ordner, True)
        os.makedirs(os.path.join(ordner, "oberflaechen"))
        open(os.path.join(ordner, "server.py"), "w").close()
        with open(os.path.join(ordner, "einstellungen.json"), "w", encoding="utf-8") as f:
            json.dump({"kosten_limit": 10, "kosten_preise": "gpt-5 = 1.25 / 10", "bots": [{"name": "Euro", "max_usd": 1.0}]}, f)
        umzug.uebernehmen(self.app, ordner)
        s = self.app.einstellungen.alle()
        self.assertAlmostEqual(s["kosten_limit"], 8.6)
        self.assertEqual(s["kosten_preise"], "gpt-5 = 1.075 / 8.6")
        bot = next(b for b in self.app.dienste["bots"].alle() if b["name"] == "Euro")
        self.assertAlmostEqual(bot["max_eur"], 0.86)


class Oberflaeche(unittest.TestCase):
    def test_keine_emojis_in_der_oberflaeche(self):
        emoji = re.compile("[\U0001F000-\U0001FFFF☀-➿⬀-⯿⏩-⏺]")
        for root, dirs, files in os.walk(WEB):
            dirs[:] = [d for d in dirs if d not in ("vendor", "themen")]
            for f in files:
                if f.endswith((".js", ".html")):
                    with open(os.path.join(root, f), encoding="utf-8") as d:
                        for i, z in enumerate(d, 1):
                            self.assertIsNone(emoji.search(z), "%s:%d %s" % (f, i, z.strip()[:60]))

    def test_symbolset_vollstaendig(self):
        svg = lesen("web", "symbole", "icons.svg")
        da = set(re.findall(r'<symbol id="([a-z0-9-]+)"', svg))
        benutzt = set()
        for root, dirs, files in os.walk(WEB):
            dirs[:] = [d for d in dirs if d != "vendor"]
            for f in files:
                if f.endswith((".js", ".html")):
                    t = open(os.path.join(root, f), encoding="utf-8").read()
                    benutzt |= set(re.findall(r'icons\.svg#([a-z0-9-]+)', t))
                    benutzt |= set(re.findall(r'J\.icon\("([a-z0-9-]+)"', t))
                    benutzt |= set(re.findall(r'J\.mitIcon\("[a-z0-9]+", \{[^}]*\}, "([a-z0-9-]+)"', t))
        einst = lesen("web", "kern", "einstellungen.js")
        benutzt |= set(re.findall(r'\["[_a-z]+", "([a-z0-9-]+)", "', einst))
        self.assertFalse(benutzt - da, "fehlende Symbole: %s" % sorted(benutzt - da))

    def test_gehirn_ist_oberflaeche_und_jede_hat_vorschau(self):
        from jarvis.kern import optionen
        self.assertIn("gehirn", optionen.OBERFLAECHEN)
        fehlt = [t for t in optionen.OBERFLAECHEN if t not in ("kern",) and
                 not os.path.isfile(os.path.join(WEB, "themen", "vorschau", t + ".jpg"))]
        self.assertEqual(fehlt, [])

    def test_kreisende_bots_und_maus(self):
        index = lesen("web", "index.html")
        for s in ("/app/formen.js", "/app/bots-umlauf.js"):
            self.assertIn(s, index)
        self.assertIn("window.JarvisOrbit", lesen("web", "app", "orb.js"))
        self.assertIn("window.JarvisOrbit", lesen("web", "app", "buehne.js"))
        self.assertIn("B.glowAt = (c, spr, x, y, size, alpha) =>", lesen("web", "app", "buehne.js"))
        um = lesen("web", "app", "bots-umlauf.js")
        self.assertNotIn("innerHTML", um)

    def test_bot_editor_form_als_bildauswahl(self):
        js = lesen("web", "kern", "einstellungen.js")
        self.assertIn('class: "form-galerie"', js)
        self.assertIn("vorschauLeinwand(54, fid, farbe)", js)

    def test_marke_copyright_lizenz(self):
        self.assertIn("<title>Project FreeJarvis</title>", lesen("web", "index.html"))
        self.assertIn('href="/lizenz.html"', lesen("web", "index.html"))
        liz = lesen("web", "lizenz.html")
        for wort in ("Max Kröner", "PolyForm Noncommercial", "Nutzen", "Anpassen", "Ändern", "Tüfteln", "Verkaufen", "Kommerzielle Nutzung"):
            self.assertIn(wort, liz)
        ohne = []
        for ordner in ("jarvis", "web", "werkzeuge"):
            for root, dirs, files in os.walk(os.path.join(helfer.WURZEL, ordner)):
                # werkzeuge/leitstand-mcp is a separate package by Ralph Breuer (MIT, own LICENSE), not FreeJarvis code
                dirs[:] = [d for d in dirs if d not in ("vendor", "__pycache__", "vorschau", "symbole", "leitstand-mcp")]
                for f in files:
                    if f.endswith((".py", ".js", ".css", ".html")):
                        if "© Max Kröner" not in open(os.path.join(root, f), encoding="utf-8").read(400):
                            ohne.append(f)
        self.assertEqual(ohne, [], "Copyright-Vermerk fehlt")


if __name__ == "__main__":
    unittest.main()
