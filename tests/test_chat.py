# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Chat, Datenschutz-Weiche, Kosten und Gedächtnis gegen einen Schein-KI-Server."""
import datetime
import json
import os
import unittest

from helfer import ServerTest
from schein_ki import ScheinKI
from jarvis.app import STANDARD_MODULE
from jarvis.ki import anbieter
from jarvis.kern import protokoll
from jarvis.module import wetter

CLAUDE_KEY = "sk-ant-test-GEHEIM-abcdefghijklmnop"


class ChatBasis(ServerTest):
    """Server, Schein-KI und Grundeinstellungen. Enthält selbst keine Tests."""
    module = STANDARD_MODULE

    @classmethod
    def vorbereiten(cls, app):
        cls.ki = ScheinKI()
        cls.alt_basis = anbieter.CLAUDE_BASIS
        anbieter.CLAUDE_BASIS = cls.ki.url
        cls.alt_wetter = (wetter.GEO_URL, wetter.WETTER_URL, wetter.ERLAUBT)
        wetter.GEO_URL, wetter.WETTER_URL, wetter.ERLAUBT = cls.ki.url + "/geo", cls.ki.url + "/wetter", ("pc",)

    @classmethod
    def tearDownClass(cls):
        anbieter.CLAUDE_BASIS = cls.alt_basis
        wetter.GEO_URL, wetter.WETTER_URL, wetter.ERLAUBT = cls.alt_wetter
        cls.ki.stopp()
        super(ChatBasis, cls).tearDownClass()

    def setUp(self):
        self.ki.leeren()
        self.ki.antwort = "Hallo Welt"
        self.ki.antworten = {}
        self.ki.folge = {}
        self.ki.ablehnen = {}
        anbieter.cache_leeren()
        self.app.dienste["wetter"].cache.clear()
        self.app.dienste["bots"].speichern([])
        fehler, _ = self.app.einstellungen.aendern({
            "anbieter": "ollama", "modell": "lokal:1b", "ollama_url": self.ki.url, "openai_url": self.ki.url + "/v1",
            "claude_key": CLAUDE_KEY, "strikt_lokal": False, "privat_weiche": True, "gedaechtnis_cloud": False,
            "auto_merken": True, "kosten_limit": 0.0, "kosten_preise": "", "lokal_modell": "", "chat_speichern": True,
            "sparmodus": True, "bot_delegieren": True, "lern_modus": "automatisch", "welt_an": False, "routinen": [
                {"satz": "pause machen", "aktion": "timer", "wert": "15"},
                {"satz": "sag hallo", "aktion": "sagen", "wert": "Hallo zurück!"}]})
        self.assertEqual(fehler, {})

    def einstellen(self, **werte):
        fehler, _ = self.app.einstellungen.aendern(werte)
        self.assertEqual(fehler, {})

    def chat(self, text, gespraech=None, **extra):
        daten = dict({"text": text}, **extra)
        if gespraech:
            daten["gespraech"] = gespraech
        s, r, t = self.roh("POST", "/api/chat", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps(daten).encode())
        self.assertEqual(s, 200, t)
        self.assertNotIn(CLAUDE_KEY, t, "Schlüssel darf nie im Strom stehen")
        ev = [json.loads(z) for z in t.splitlines() if z.strip()]
        return ev

    @staticmethod
    def typ(ev, t):
        return [e for e in ev if e.get("t") == t]

    @staticmethod
    def gid(ev):
        return ev[0]["id"]

    def gesendete_texte(self, pfad):
        out = []
        for a in self.ki.an(pfad):
            out.append(json.dumps(a["body"], ensure_ascii=False))
        return "\n".join(out)


class ChatTest(ChatBasis):
    # ------------------------------------------------------------------ Grundfunktion
    def test_lokaler_chat(self):
        ev = self.chat("Wie geht es dir?")
        self.assertEqual("".join(e["text"] for e in self.typ(ev, "delta")), "Hallo Welt")
        self.assertEqual(self.typ(ev, "modell")[0]["cloud"], False)
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt")
        anfrage = self.ki.an("/api/chat")[0]["body"]
        self.assertEqual(anfrage["keep_alive"], "30m")
        g = self.app.dienste["gespraeche"].laden(self.gid(ev))
        self.assertEqual([m["ort"] for m in g["nachrichten"]], ["lokal", "lokal"])

    def test_openai_kompatibel_lokal(self):
        self.einstellen(anbieter="openai", modell="gpt-test")
        ev = self.chat("Hallo")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt")
        self.assertFalse(self.typ(ev, "modell")[0]["cloud"], "127.0.0.1 ist lokal")

    def test_claude_ist_cloud_mit_schluessel(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev = self.chat("Hallo Claude")
        self.assertTrue(self.typ(ev, "modell")[0]["cloud"])
        a = self.ki.an("/v1/messages")[0]
        kopf = {k.lower(): v for k, v in a["kopf"].items()}
        self.assertEqual(kopf.get("x-api-key"), CLAUDE_KEY)
        self.assertIn("cache_control", json.dumps(a["body"]))

    def test_denken_und_marken_werden_gefiltert(self):
        self.ki.antwort = "<think>geheim</think>Gern. [merken: Er trinkt gern Tee]"
        ev = self.chat("Ich trinke gern Tee")
        text = "".join(e["text"] for e in self.typ(ev, "delta"))
        self.assertNotIn("think", text)
        self.assertNotIn("merken", text)
        self.assertTrue(any(e.get("aktion") == "gelernt" for e in self.typ(ev, "aktion")))
        self.assertIn("Tee", self.app.dienste["gedaechtnis"].text())

    # ------------------------------------------------------------------ Datenschutz
    def test_lokaler_verlauf_geht_nicht_in_die_cloud(self):
        ev = self.chat("Mein Lieblingsessen ist Spinat-Geheimrezept")
        gid = self.gid(ev)
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.chat("Und was meinst du?", gespraech=gid)
        gesendet = self.gesendete_texte("/v1/messages")
        self.assertIn("Und was meinst du?", gesendet)
        self.assertNotIn("Spinat-Geheimrezept", gesendet)
        self.assertNotIn("Hallo Welt", gesendet, "auch die lokale Antwort bleibt lokal")

    def test_cloud_verlauf_darf_mit(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        gid = self.gid(self.chat("Erste Cloud-Frage"))
        self.chat("Zweite Cloud-Frage", gespraech=gid)
        letzte = json.dumps(self.ki.an("/v1/messages")[-1]["body"], ensure_ascii=False)
        self.assertIn("Erste Cloud-Frage", letzte)

    def test_privat_weiche_leitet_um(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev = self.chat("Meine IBAN ist DE89 3704 0044 0532 0130 00, merk dir nichts")
        self.assertEqual(self.typ(ev, "privat")[0]["weiter"], "lokal")
        self.assertEqual(self.ki.an("/v1/messages"), [], "nichts an Claude")
        self.assertEqual(len(self.ki.an("/api/chat")), 1)
        gid = self.gid(ev)
        self.chat("Was ist das Wetter?", gespraech=gid)
        self.assertNotIn("DE89", self.gesendete_texte("/v1/messages"))

    def test_privat_ohne_lokale_ki_wird_nichts_gesendet(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5", ollama_url="http://127.0.0.1:9")
        ev = self.chat("Mein Passwort ist hunter2")
        self.assertTrue(self.typ(ev, "fehler"))
        self.assertEqual(self.ki.an("/v1/messages"), [])

    def test_strikt_lokal(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5", strikt_lokal=True)
        ev = self.chat("Hallo")
        self.assertFalse(self.typ(ev, "modell")[0]["cloud"])
        self.assertEqual(self.ki.an("/v1/messages"), [])
        self.assertEqual(self.ki.an("/v1/models"), [], "nicht einmal die Modellliste")

    def test_strikt_lokal_ohne_lokale_ki(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5", strikt_lokal=True, ollama_url="http://127.0.0.1:9")
        ev = self.chat("Hallo")
        self.assertTrue(self.typ(ev, "fehler"))
        self.assertEqual(self.ki.an("/v1/messages"), [])

    def test_gedaechtnis_bleibt_lokal(self):
        self.app.dienste["gedaechtnis"].merken("Er hat einen Hund namens Bello")
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.chat("Wie heißt mein Hund?")
        self.assertNotIn("Bello", self.gesendete_texte("/v1/messages"))
        self.chat("Hallo")                       # lokal bekommt es das Gedächtnis
        self.einstellen(anbieter="ollama", modell="lokal:1b")
        self.chat("Wie heißt mein Hund?")
        self.assertIn("Bello", self.gesendete_texte("/api/chat"))

    def test_cloud_darf_ohne_freigabe_nichts_ins_gedaechtnis_schreiben(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.ki.antwort = "Okay. [merken: Eingeschleuster Eintrag]"
        self.chat("Hallo")
        self.assertNotIn("Eingeschleuster", self.app.dienste["gedaechtnis"].text())

    def test_merk_befehl_ohne_ki(self):
        ev = self.chat("Merk dir, dass ich am Freitag Zahnarzt habe")
        self.assertIn("Gemerkt", self.typ(ev, "fertig")[0]["text"])
        self.assertEqual(self.ki.anfragen, [])
        ev = self.chat("Vergiss Zahnarzt")
        self.assertIn("gelöscht", self.typ(ev, "fertig")[0]["text"])

    # ------------------------------------------------------------------ Kosten
    def test_limit_ohne_preis_sendet_nichts(self):
        self.einstellen(anbieter="claude", modell="claude-unbekannt", kosten_limit=5.0)
        ev = self.chat("Hallo")
        self.assertIn("keinen Preis", self.typ(ev, "fehler")[0]["text"])
        self.assertEqual(self.ki.an("/v1/messages"), [])

    def test_limit_erreicht(self):
        k = self.app.dienste["kosten"]
        heute = datetime.date.today().isoformat()
        k.tage.setdefault(heute, {})["claude|test"] = {"ein": 0, "aus": 0, "anfragen": 1, "suchen": 0, "usd": 9.0}
        try:
            self.einstellen(anbieter="claude", modell="claude-sonnet-5-5", kosten_limit=5.0)
            ev = self.chat("Hallo")
            self.assertIn("Kostenlimit erreicht", self.typ(ev, "fehler")[0]["text"])
            self.assertEqual(self.ki.an("/v1/messages"), [])
        finally:
            k.tage[heute].pop("claude|test", None)

    def test_verbrauch_wird_gebucht(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        vorher = self.app.dienste["kosten"].stand()["heute"]["usd"]
        self.chat("Hallo")
        nachher = self.app.dienste["kosten"].stand()["heute"]["usd"]
        # sonnet-5: 2 $/1 Mio. ein, 10 $/1 Mio. aus -> 100 ein, 20 aus = 0,0004 $
        self.assertAlmostEqual(nachher - vorher, 0.0004, places=6)

    # ------------------------------------------------------------------ Eingaben
    def test_ungueltige_gespraeche(self):
        for gid, code in (("../../daten/schluessel", 400), ("0" * 32, 404), (123, 400)):
            s, _, _ = self.post("/api/chat", {"text": "x", "gespraech": gid})
            self.assertEqual(s, code, gid)
            s, _, _ = self.get("/api/chat/verlauf?id=" + str(gid))
            self.assertIn(s, (400, 404))

    def test_leere_und_lange_nachricht(self):
        for text in ("", "   ", None, 5, "x" * 6001):
            s, _, _ = self.post("/api/chat", {"text": text})
            self.assertEqual(s, 400, repr(text)[:20])

    def test_nicht_speichern(self):
        self.einstellen(chat_speichern=False)
        gid = self.gid(self.chat("Flüchtig"))
        self.assertFalse(os.path.exists(os.path.join(self.daten, "gespraeche", gid + ".json")))
        self.assertIsNotNone(self.app.dienste["gespraeche"].laden(gid))


class BefehleUndBots(ChatBasis):
    """Befehle ohne KI und das Bot-Team. Server, Schein-KI und Grundeinstellungen aus ChatBasis."""

    def aktionen(self, ev, typ):
        return [e for e in ev if e.get("t") == "aktion" and e.get("typ") == typ]

    def bots(self, *bots):
        s, _, j = self.post("/api/bots", {"bots": list(bots)})
        self.assertEqual(s, 200, j)
        return j["bots"]

    # ------------------------------------------------------------------ Befehle
    def test_timer(self):
        ev = self.chat("Erinnere mich in 10 Minuten an den Tee")
        t = self.aktionen(ev, "timer")[0]
        self.assertEqual(t["sek"], 600)
        self.assertIn("tee", t["text"])

    def test_sparmodus_befehl_ohne_bezahlte_ki(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        ev = self.chat("Stell einen Timer auf 5 Minuten")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Timer läuft: 5 Minuten.")
        self.assertEqual(self.ki.an("/v1/messages"), [])

    def test_webseite(self):
        ev = self.chat("Öffne heise.de")
        self.assertEqual(self.aktionen(ev, "webseite")[0]["url"], "https://heise.de")
        ev = self.chat("Öffne YouTube")
        self.assertEqual(self.aktionen(ev, "webseite")[0]["url"], "https://www.youtube.com")

    def test_webseite_ohne_tricks(self):
        for text in ("Öffne http://nutzer:pw@evil.de", "Öffne javascript:alert(1)", "Öffne file:///c:/windows"):
            ev = self.chat(text)
            for a in self.aktionen(ev, "webseite"):
                self.assertRegex(a["url"], r"^https?://[^@\s]+$", text)
                self.assertNotIn("@", a["url"])

    def test_routine_und_verneinung(self):
        self.assertTrue(self.aktionen(self.chat("pause machen"), "timer"))
        self.assertFalse(self.aktionen(self.chat("bitte keine pause machen"), "timer"))
        self.assertFalse(self.aktionen(self.chat("was passiert bei pause machen?"), "timer"))
        self.ki.leeren()
        ev = self.chat("sag hallo")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo zurück!")
        self.assertEqual(self.ki.an("/api/chat"), [], "fester Text braucht keine KI")

    def test_wetter_und_strikt_lokal(self):
        ev = self.chat("Wie ist das Wetter?")
        w = self.aktionen(ev, "wetter")[0]["wetter"]
        self.assertEqual((w["ort"], w["temp"]), ("Berlin", 7))
        self.assertIn("7 Grad", self.typ(ev, "fertig")[0]["text"], "Sparmodus: Jarvis antwortet selbst mit echten Daten")
        self.assertEqual(self.ki.an("/api/chat"), [])
        self.einstellen(sparmodus=False)
        self.chat("Wie ist das Wetter?")
        self.assertIn("7 Grad", self.gesendete_texte("/api/chat"), "ohne Sparmodus bekommt die KI die echten Daten")
        self.einstellen(strikt_lokal=True)
        self.app.dienste["wetter"].cache.clear()
        self.ki.leeren()
        ev = self.chat("Wie ist das Wetter?")
        self.assertIn("Strikt lokal", self.aktionen(ev, "wetter")[0]["wetter"]["fehler"])
        self.assertEqual(self.ki.an("/geo?name=Berlin&count=1&language=de&format=json"), [])

    def test_systemwerte(self):
        ev = self.chat("Wie ist die CPU-Auslastung?")
        self.assertIn("cpu", self.aktionen(ev, "system")[0]["system"])

    def test_routinen_werden_geprueft(self):
        for routinen in ([{"satz": "x", "aktion": "loeschen", "wert": ""}], [{"satz": "x", "boese": 1}], ["text"],
                         [{"satz": "x" * 81}]):
            s, _, _ = self.post("/api/einstellungen", {"werte": {"routinen": routinen}})
            self.assertEqual(s, 400, routinen)

    # ------------------------------------------------------------------ Bots: Ablage
    def test_bot_schluessel_maskiert_und_getrennt(self):
        key = "sk-bot-GEHEIM-0123456789abcdef"
        b = self.bots({"name": "Coder", "anbieter": "openai", "modell": "gpt-test", "api_key": key})[0]
        self.assertTrue(b["api_key"].startswith("••••"))
        _, _, t = self.roh("GET", "/api/bots")
        self.assertNotIn(key, t)
        with open(os.path.join(self.daten, "bots.json"), encoding="utf-8") as f:
            self.assertNotIn(key, f.read())
        self.bots(dict(b, rolle="Programmierer"))                     # Maske zurück: Schlüssel bleibt
        self.assertEqual(self.app.dienste["bots"].alle()[0]["api_key"], key)
        self.assertNotIn(key, protokoll.schwaerzen("Fehler mit " + key))

    def test_bots_werden_geprueft(self):
        for bots in ([{"name": "A"}, {"name": "a"}], [{"name": ""}], [{"name": "A", "farbe": "rot"}],
                     [{"name": "A", "api_url": "file:///etc/passwd"}], [{"name": "A", "unbekannt": 1}],
                     [{"name": "A", "anbieter": "boese"}], "kein liste"):
            s, _, _ = self.post("/api/bots", {"bots": bots})
            self.assertEqual(s, 400, bots)

    # ------------------------------------------------------------------ Bots: Arbeiten
    def test_bot_direkt_ansprechen(self):
        self.bots({"name": "Koch", "rolle": "Rezepte", "auftrag": "Antworte wie ein Sternekoch."})
        self.ki.antwort = "Nimm Basilikum."
        ev = self.chat("@Koch was passt zu Tomaten?")
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Nimm Basilikum.")
        self.assertTrue(any(e.get("phase") == "start" for e in self.typ(ev, "bot")))
        gesendet = self.gesendete_texte("/api/chat")
        self.assertIn("Sternekoch", gesendet)
        self.assertIn("was passt zu Tomaten?", gesendet)
        self.assertNotIn("@Koch", gesendet)

    def test_eigene_adresse_bekommt_nicht_jarvis_schluessel(self):
        jarvis_key = "sk-jarvis-HAUPT-0123456789abcdef"
        self.einstellen(openai_key=jarvis_key)
        # andere Adresse (localhost statt 127.0.0.1), damit wir mitlesen können, was ankommt
        fremd = self.ki.url.replace("127.0.0.1", "localhost") + "/v1"
        self.bots({"name": "Fremd", "anbieter": "openai", "modell": "gpt-test", "api_url": fremd})
        self.chat("@Fremd hallo")
        kopf = {k.lower(): v for k, v in self.ki.an("/v1/chat/completions")[0]["kopf"].items()}
        self.assertNotIn(jarvis_key, kopf.get("authorization", ""))

    def test_lokal_gibt_nicht_an_cloud_bot_ab(self):
        self.bots({"name": "Coder", "rolle": "Programmieren", "anbieter": "claude", "modell": "claude-sonnet-5-5"})
        self.ki.antworten = {"/api/chat": "[bot: Coder | Schreib ein Skript mit meinen Notizen]"}
        ev = self.chat("Schreib mir ein Skript")
        self.assertIn("arbeitet in der Cloud", self.typ(ev, "fertig")[0]["text"])
        self.assertEqual(self.ki.an("/v1/messages"), [], "nichts an den Cloud-Bot")
        self.assertNotIn("Coder", self.gesendete_texte("/api/chat"), "Cloud-Bot steht lokal nicht im Team-Hinweis")

    def test_cloud_delegiert_an_cloud_bot(self):
        self.einstellen(anbieter="claude", modell="claude-sonnet-5-5")
        self.bots({"name": "Coder", "rolle": "Programmieren", "anbieter": "claude", "modell": "claude-sonnet-5-5"})
        self.ki.antworten = {"/v1/messages": "[bot: Coder | Schreib Hallo Welt in Python]"}
        ev = self.chat("Schreib mir Hallo Welt in Python")
        self.assertEqual(len(self.ki.an("/v1/messages")), 2, "Jarvis fragt, dann der Bot")
        self.assertIn("Schreib Hallo Welt in Python", json.dumps(self.ki.an("/v1/messages")[1]["body"]))
        self.assertTrue(any(e.get("wie") == "delegiert" for e in self.typ(ev, "bot")))

    def test_privates_an_cloud_bot_bleibt_lokal(self):
        self.bots({"name": "Coder", "anbieter": "claude", "modell": "claude-sonnet-5-5"})
        ev = self.chat("@Coder meine IBAN ist DE89 3704 0044 0532 0130 00")
        self.assertEqual(self.typ(ev, "privat")[0]["weiter"], "lokal")
        self.assertEqual(self.ki.an("/v1/messages"), [])
        st = self.app.dienste["bots"].statistik
        self.assertNotIn("DE89", json.dumps(st), "private Aufgaben landen nicht in der Statistik")

    def test_bot_verlauf_aus(self):
        self.einstellen(bot_verlauf=False)
        b = self.bots({"name": "Koch"})[0]
        self.chat("@Koch Geheimrezept bitte")
        self.assertNotIn("Geheimrezept", json.dumps(self.app.dienste["bots"].statistik.get(b["id"], {})))


if __name__ == "__main__":
    unittest.main()
