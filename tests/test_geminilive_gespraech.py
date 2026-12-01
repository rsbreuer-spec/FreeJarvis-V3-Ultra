"""Gemini Live as the conversation path (plugins/geminilive): Gemini thinks itself by default, short commands run
through Jarvis' commands without AI (tool "befehl"), what was said goes into the chat conversation and comes back
in the next call, and every call is kept in the cost book with a week overview for /api/kosten."""
import datetime
import importlib.util
import json
import os
import unittest
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.agenten import werkzeuge
from jarvis.kern import dateien
from jarvis.kern import plugins as plugins_mod
from jarvis.kern import sicherheit


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_geminilive_test_gespraech",
                                                  os.path.join(WURZEL, "plugins", "geminilive", "modul.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class GespraechTest(ServerTest):
    module = ("system", "ki", "kosten", "gedaechtnis", "websuche", "befehle", "chat")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        cls.vorher = set(werkzeuge.REGISTER)
        with mock.patch.object(plugins_mod.Plugins, "module_laden",
                               return_value=[({"id": "geminilive", "name": "Gemini Live"}, cls.m)]):
            from jarvis import app as app_mod
            orig = app_mod.App.__init__

            def init(self, daten_ordner=None, module=None, plugins=None):
                orig(self, daten_ordner, module=module, plugins=True)
            with mock.patch.object(app_mod.App, "__init__", init):
                super(GespraechTest, cls).setUpClass()

    @classmethod
    def tearDownClass(cls):
        super(GespraechTest, cls).tearDownClass()
        sicherheit.CONNECT_ERLAUBT.pop("/plugins/geminilive/", None)
        for seite in ("/", "/index.html"):
            sicherheit.CONNECT_SEITEN.pop(seite, None)
        for name in set(werkzeuge.REGISTER) - cls.vorher:
            del werkzeuge.REGISTER[name]

    def setzen(self, **w):
        fehler, _ = self.app.einstellungen.aendern(w)
        self.assertFalse(fehler)

    def setUp(self):
        self.setzen(gemini_key="AIza-geheim", strikt_lokal=False, kosten_limit=0.0, geminilive_kostenlos=True,
                    persona_aktiv="", persona_profile=[], persona="", geminilive_anweisung="", sprachmodus="gemini_live",
                    geminilive_gedaechtnis=False, gedaechtnis_cloud=False, chat_wissen_cloud=False,
                    geminilive_werkzeuge=True, websuche=False, privat_weiche=True, privat_woerter="",
                    geminilive_selbst_denken=True)
        self.ged = self.app.dienste["gedaechtnis"]
        if os.path.exists(self.ged.pfad):
            os.remove(self.ged.pfad)

    def starten(self, **daten):
        with mock.patch.object(self.m.netz, "json_anfrage", return_value={"name": "auth_tokens/kurz"}):
            s, _, j = self.post("/api/plugin/geminilive/start", daten)
        self.assertEqual(s, 200, j)
        return j

    def werkzeug(self, sitzung, name, args):
        s, _, t = self.roh("POST", "/api/plugin/geminilive/werkzeug",
                           kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps({"sitzung": sitzung, "name": name, "args": args}).encode("utf-8"))
        self.assertEqual(s, 200, t)
        zeilen = [json.loads(z) for z in t.splitlines() if z.strip()]
        self.assertEqual(zeilen[-1]["t"], "ergebnis")
        return zeilen[-1]["text"], zeilen[:-1]

    # ------------------------------------------------------------------ the switch
    def test_gespraech_ist_standard(self):
        """By default a call is a real conversation: Gemini thinks, with the command tool after the canvas."""
        self.assertIs(self.app.einstellungen.optionen["geminilive_selbst_denken"].standard, True)
        self.assertEqual(self.get("/api/plugin/geminilive/status")[2]["gehirn"], "gemini")
        j = self.starten()
        self.assertNotIn("mund", j)
        namen = [w["name"] for w in j["werkzeuge"]]
        self.assertEqual(namen[namen.index("befehl") - 1], "leinwand_schliessen", "the canvas, then befehl, then the rest")
        self.assertIn("systemwerte", namen, "the mission tools follow")
        for teil in (self.m.GESPRAECH, self.m.BEFEHLE, "Lass den Nutzer ausreden", "frag kurz nach", "Uhr begonnen"):
            self.assertIn(teil, j["anweisung"])
        self.assertLess(j["anweisung"].index(self.m.BEFEHLE), j["anweisung"].index(self.m.SWAG))

    def test_ohne_werkzeuge_keine_befehlsregel(self):
        self.setzen(geminilive_werkzeuge=False)
        j = self.starten()
        self.assertNotIn("befehl", [w["name"] for w in j["werkzeuge"]])
        self.assertNotIn(self.m.BEFEHLE, j["anweisung"])

    def test_nur_stimme_bleibt_moeglich(self):
        self.setzen(geminilive_selbst_denken=False)
        j = self.starten()
        self.assertEqual([w["name"] for w in j["werkzeuge"]], ["antwort_holen"])

    # ------------------------------------------------------------------ commands without AI
    def test_befehl_timer_und_merken(self):
        sid = self.starten()["sitzung"]
        text, ereignisse = self.werkzeug(sid, "befehl", {"text": "Stell einen Timer auf 10 Minuten"})
        self.assertTrue(text.startswith(("ERLEDIGT", "DATEN")), text)
        timer = [e for e in ereignisse if e.get("typ") == "timer"]
        self.assertEqual(len(timer), 1, ereignisse)
        self.assertEqual(timer[0]["sek"], 600)
        text, ereignisse = self.werkzeug(sid, "befehl", {"text": "Merk dir, dass ich gern Espresso trinke"})
        self.assertTrue(text.startswith("ERLEDIGT: Gemerkt"), text)
        self.assertIn("Espresso", json.dumps(self.ged.alle(), ensure_ascii=False))
        self.assertEqual(ereignisse[0]["typ"], "gedaechtnis")

    def test_kein_befehl(self):
        sid = self.starten()["sitzung"]
        for frage in ("Was hältst du von der Idee, einen Foodtruck aufzumachen?", "", "   "):
            self.assertEqual(self.werkzeug(sid, "befehl", {"text": frage})[0], self.m.KEIN_BEFEHL, frage)

    def test_befehl_fehler_beendet_nichts(self):
        sid = self.starten()["sitzung"]
        with mock.patch.object(self.app.dienste["befehle"], "erkennen", side_effect=RuntimeError("kaputt")):
            text, _ = self.werkzeug(sid, "befehl", {"text": "Timer 5 Minuten"})
        self.assertEqual(text, "FEHLER: RuntimeError")

    def test_befehl_braucht_sitzung(self):
        s, _, _ = self.post("/api/plugin/geminilive/werkzeug", {"sitzung": "x" * 32, "name": "befehl", "args": {"text": "Timer"}})
        self.assertEqual(s, 400)

    # ------------------------------------------------------------------ the conversation so far
    def verlauf(self, sid, zeilen):
        return self.post("/api/plugin/geminilive/verlauf", {"sitzung": sid, "zeilen": zeilen})

    def test_mitschrift_geht_ins_gespraech_und_zurueck(self):
        sid = self.starten()["sitzung"]
        s, _, j = self.verlauf(sid, [{"wer": "nutzer", "text": " Ich plane   einen Foodtruck "},
                                     {"wer": "jarvis", "text": "Klingt gut. Was willst du verkaufen?"}])
        self.assertEqual(s, 200, j)
        gid = j["gespraech"]
        _, _, j2 = self.verlauf(sid, [{"wer": "nutzer", "text": "Bowls"}, {"wer": "x", "text": "falsch"}, {"wer": "jarvis"}])
        self.assertEqual(j2["gespraech"], gid, "the same call stays in one conversation")
        g = self.app.dienste["gespraeche"].laden(gid)
        self.assertEqual([(m["rolle"], m["text"], m["ort"], m.get("live")) for m in g["nachrichten"]],
                         [("user", "Ich plane einen Foodtruck", "cloud", True),
                          ("assistant", "Klingt gut. Was willst du verkaufen?", "cloud", True),
                          ("user", "Bowls", "cloud", True)])
        self.assertEqual(g["titel"], "Ich plane einen Foodtruck")
        # the next call that continues it knows what was said
        text = self.starten(gespraech=gid)["anweisung"]
        block = text.split("Bisheriger Gesprächsverlauf", 1)[1]
        self.assertIn("Nutzer: Ich plane einen Foodtruck\nDu: Klingt gut. Was willst du verkaufen?\nNutzer: Bowls", block)
        self.assertIn("<<<", block)
        self.assertNotIn("Bisheriger Gesprächsverlauf", self.starten()["anweisung"], "a new call without a conversation")

    def test_verlauf_nur_was_in_der_cloud_war(self):
        gs = self.app.dienste["gespraeche"]
        g = gs.neu()
        n = self.m.nachricht
        g["nachrichten"] += [n("user", "Lokale Frage zum Konto", "lokal"), n("assistant", "Lokale Antwort", "lokal"),
                             n("user", "Wetter in Rom?", "lokal", teilbar=True),
                             n("user", "Mein Passwort ist hunter2", "cloud"), n("user", "Privat markiert", "cloud", privat=True),
                             n("assistant", "Cloud-Antwort", "cloud")]
        gs.speichern(g)
        text = self.starten(gespraech=g["id"])["anweisung"]
        self.assertIn("Wetter in Rom?", text)
        self.assertIn("Du: Cloud-Antwort", text)
        for nicht in ("Lokale", "hunter2", "Privat markiert"):
            self.assertNotIn(nicht, text)
        g["geaendert"] = (datetime.datetime.now() - datetime.timedelta(hours=13)).isoformat(timespec="seconds")
        dateien.json_schreiben(gs._pfad(g["id"]), g)
        self.assertNotIn("Cloud-Antwort", self.starten(gespraech=g["id"])["anweisung"], "too old to continue")
        self.assertNotIn("Bisheriger", self.starten(gespraech="../nicht")["anweisung"])

    def test_verlauf_falscher_aufruf(self):
        sid = self.starten()["sitzung"]
        for daten in ({"sitzung": "y" * 32, "zeilen": [{"wer": "nutzer", "text": "x"}]}, {"sitzung": sid, "zeilen": []},
                      {"sitzung": sid, "zeilen": "x"}, {"sitzung": sid, "zeilen": [{"wer": "nutzer", "text": "x"}] * 21}):
            self.assertEqual(self.post("/api/plugin/geminilive/verlauf", daten)[0], 400, daten)
        self.setzen(geminilive_selbst_denken=False)                  # voice only: the chat path saves it itself
        mund = self.starten()["sitzung"]
        self.assertEqual(self.verlauf(mund, [{"wer": "nutzer", "text": "x"}])[0], 400)

    # ------------------------------------------------------------------ memory
    def test_gedaechtnis_auch_mit_chat_freigabe(self):
        """Ralph's setup: memory for cloud models in the chat (chat_wissen_cloud) also covers Gemini Live."""
        dateien.json_schreiben(self.ged.pfad, [{"id": "00000001", "text": "Er mag Espresso", "thema": "", "datum": "2026-11-01"}])
        self.setzen(geminilive_gedaechtnis=True)
        j = self.starten()
        self.assertNotIn("Espresso", j["anweisung"])
        self.assertNotIn("gedaechtnis_lesen", [w["name"] for w in j["werkzeuge"]])
        self.setzen(chat_wissen_cloud=True)
        j = self.starten()
        self.assertIn("Espresso", j["anweisung"])
        self.assertIn("gedaechtnis_lesen", [w["name"] for w in j["werkzeuge"]])
        self.setzen(geminilive_gedaechtnis=False)
        self.assertNotIn("Espresso", self.starten()["anweisung"], "the plugin's own opt-in still counts")

    # ------------------------------------------------------------------ costs per call and per week
    def test_kostenbuch_und_woche(self):
        k = self.app.dienste["kosten"]
        k.tage.clear()
        anruf = "a" * 32
        token = {"audio_ein": 100_000, "audio_aus": 20_000, "text_ein": 1000}
        _, _, j = self.post("/api/plugin/geminilive/kosten", {"token": token, "anruf": anruf, "dauer": 90})
        liste = round(100_000 * 3 / 1e6 + 20_000 * 12 / 1e6 + 1000 * 0.75 / 1e6, 6)
        self.assertEqual((j["usd"], j["liste_usd"]), (0, liste), "free tier: nothing booked, the list price counted")
        self.assertEqual(k.tage, {})
        self.post("/api/plugin/geminilive/kosten", {"token": {}, "anruf": anruf, "dauer": 150, "ende": True})
        self.setzen(geminilive_kostenlos=False)
        _, _, j = self.post("/api/plugin/geminilive/kosten", {"token": token, "anruf": "b" * 32, "dauer": 30, "ende": True})
        self.assertEqual(j["usd"], liste)
        live = self.get("/api/kosten")[2]["live"]
        self.assertEqual((live["anzahl"], live["minuten"]), (2, 3.0))
        eur = k.eur
        self.assertAlmostEqual(live["eur"], round(eur(2 * liste), 4), places=4)
        self.assertAlmostEqual(live["eur_pro_minute"], round(eur(2 * liste) / 3.0, 4), places=4)
        self.assertAlmostEqual(live["eur_pro_gespraech"], round(eur(liste), 4), places=4)
        self.assertEqual(live["token"]["audio_ein"], 200_000)
        self.assertIs(live["gratis"], False)
        gespeichert = dateien.json_lesen(os.path.join(self.app.daten, "live_gespraeche.json"), {})["anrufe"]
        eins = [x for x in gespeichert if x["id"] == anruf][0]
        self.assertEqual((eins["dauer"], eins["ende"], eins["gebucht"], eins["gehirn"]), (150, True, False, "gemini"))
        # no id, a wrong id or a silly duration: booked as before, not in the book
        for daten in ({"token": token}, {"token": token, "anruf": "../x"}, {"token": token, "anruf": "c" * 32, "dauer": True}):
            self.post("/api/plugin/geminilive/kosten", daten)
        live = self.get("/api/kosten")[2]["live"]
        self.assertEqual(live["anzahl"], 3, "only the one with a valid id is new")
        self.assertEqual(live["minuten"], 3.0)

    def test_woche_rechnet_sieben_tage(self):
        buch = self.m.LiveBuch(self.app)
        heute = datetime.date(2026, 12, 1)
        buch.anrufe = [{"id": "1", "start": "2026-11-24T10:00:00", "dauer": 600, "usd": 1.0, "token": {}},   # 8 days ago
                       {"id": "2", "start": "2026-11-25T10:00:00", "dauer": 120, "usd": 0.05, "token": {"audio_ein": 5}},
                       {"id": "3", "start": "2026-12-01T09:00:00", "dauer": 60, "usd": 0.01, "token": {"audio_ein": 7}}]
        w = buch.woche(lambda usd: usd, False, heute=heute)
        self.assertEqual([t["tag"] for t in w["tage"]][0::6], ["2026-11-25", "2026-12-01"])
        self.assertEqual((w["anzahl"], w["minuten"], w["eur"]), (2, 3.0, 0.06))
        self.assertEqual((w["eur_pro_minute"], w["eur_pro_gespraech"], w["eur_monat"]), (0.02, 0.03, 0.26))
        self.assertEqual(w["token"], {"audio_ein": 12})
        self.assertEqual(w["letztes"], {"start": "2026-12-01T09:00:00", "minuten": 1.0, "eur": 0.01})
        leer = self.m.LiveBuch(self.app)
        leer.anrufe = []
        w = leer.woche(lambda usd: usd, True, heute=heute)
        self.assertEqual((w["anzahl"], w["eur_pro_minute"], w["letztes"], w["gratis"]), (0, None, None, True))


if __name__ == "__main__":
    unittest.main()
