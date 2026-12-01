"""Cost overview: what the provider booked (OpenRouter, GET /key) next to Jarvis' own count. All answers are mocked."""
import datetime
import io
import json
import unittest
import urllib.error
from unittest import mock

from helfer import ServerTest

from jarvis.ki import abrechnung, anbieter
from jarvis.module import kosten

GEHEIM = "sk-or-v1-GANZ-GEHEIM"
ANTWORT = {"data": {"label": "sk-or-v1-GAN...HEIM", "usage": 0.43, "usage_daily": 0.04, "usage_weekly": 0.2,
                    "usage_monthly": 0.43, "limit": 5, "limit_remaining": 4.57, "limit_reset": "monthly",
                    "is_free_tier": False}}


class Abruf(unittest.TestCase):
    def setUp(self):
        self.s = {"openrouter_key": GEHEIM}
        self.v = abrechnung.OpenRouterVerbrauch()
        p = mock.patch.object(abrechnung.netz, "json_anfrage", return_value=ANTWORT)
        self.netz = p.start()
        self.addCleanup(p.stop)
        u = mock.patch.object(abrechnung.time, "monotonic", return_value=1000.0)
        self.uhr = u.start()
        self.addCleanup(u.stop)

    def test_zahlen_ohne_kennzeichen(self):
        r = self.v.stand(self.s)
        self.assertEqual(self.netz.call_args[0][0], anbieter.OPENROUTER_BASIS + "/key")
        self.assertEqual(self.netz.call_args[1]["kopf"], {"Authorization": "Bearer " + GEHEIM})
        w = r["werte"]
        self.assertEqual((w["gesamt"], w["heute"], w["woche"], w["monat"], w["limit"], w["rest"], w["limit_reset"]),
                         (0.43, 0.04, 0.2, 0.43, 5.0, 4.57, "monthly"))
        self.assertNotIn("sk-or", json.dumps(r))

    def test_hoechstens_alle_fuenf_minuten(self):
        self.v.stand(self.s)
        self.uhr.return_value = 1000.0 + abrechnung.ABSTAND - 1
        self.v.stand(self.s)
        self.assertEqual(self.netz.call_count, 1)
        self.uhr.return_value = 1000.0 + abrechnung.ABSTAND
        self.v.stand(self.s)
        self.assertEqual(self.netz.call_count, 2)

    def test_beim_oeffnen_frueher(self):
        self.v.stand(self.s)
        self.uhr.return_value = 1000.0 + abrechnung.ABSTAND_NEU - 1
        self.v.stand(self.s, neu=True)
        self.assertEqual(self.netz.call_count, 1)
        self.uhr.return_value = 1000.0 + abrechnung.ABSTAND_NEU
        self.v.stand(self.s, neu=True)
        self.assertEqual(self.netz.call_count, 2)

    def test_neuer_schluessel_neuer_abruf(self):
        self.v.stand(self.s)
        self.v.stand({"openrouter_key": "sk-or-anderer"})
        self.assertEqual(self.netz.call_count, 2)

    def test_ohne_schluessel_und_strikt(self):
        self.assertIsNone(self.v.stand({}))
        r = self.v.stand(dict(self.s, strikt_lokal=True))
        self.assertEqual(r, {"werte": None, "fehler": anbieter.STRIKT_SPERRE})
        self.netz.assert_not_called()

    def test_fehler_ohne_schluessel_im_text_und_alter_stand(self):
        self.v.stand(self.s)
        faelle = [(urllib.error.HTTPError("u", 401, GEHEIM, {}, io.BytesIO(GEHEIM.encode())), "401"),
                  (ValueError("Invalid header value b'Bearer %s'" % GEHEIM), "nicht erreichbar")]
        for i, (fehler, text) in enumerate(faelle, 1):
            self.netz.side_effect = fehler
            self.uhr.return_value = 1000.0 + i * abrechnung.ABSTAND
            r = self.v.stand(self.s)
            self.assertIn(text, r["fehler"])
            self.assertNotIn(GEHEIM, json.dumps(r))
            self.assertEqual(r["werte"]["gesamt"], 0.43)          # last good numbers stay
        self.v.stand(self.s)
        self.assertEqual(self.netz.call_count, 3)                 # a failure waits like a success

    def test_unerwartete_antwort(self):
        for antwort in ([], {}, {"data": {"usage": "0.4"}}, {"data": dict(ANTWORT["data"], usage_daily=True)}):
            self.netz.return_value = antwort
            r = abrechnung.OpenRouterVerbrauch().stand(self.s)
            self.assertIsNone(r["werte"])
            self.assertIn("unerwartete Antwort", r["fehler"])

    def test_neuer_tag_verwirft_alte_zahlen(self):
        with mock.patch.object(abrechnung, "utc_tag", return_value="2026-11-30"):
            self.v.stand(self.s)
        self.netz.side_effect = OSError()
        with mock.patch.object(abrechnung, "utc_tag", return_value="2026-12-01"):
            r = self.v.stand(self.s)                              # fetches at once, "today" has changed
            self.v.stand(self.s)
        self.assertIsNone(r["werte"])
        self.assertEqual(self.netz.call_count, 2)


class DeutscheZeit(unittest.TestCase):
    def test_winter_und_sommerzeit(self):
        for utc, deutsch in (((2026, 11, 30, 23, 15), (2026, 12, 1, 0, 15)),
                             ((2027, 3, 28, 0, 59), (2027, 3, 28, 1, 59)), ((2027, 3, 28, 1, 0), (2027, 3, 28, 3, 0)),
                             ((2027, 7, 1, 22, 30), (2027, 7, 2, 0, 30)),
                             ((2027, 10, 31, 0, 59), (2027, 10, 31, 2, 59)), ((2027, 10, 31, 1, 0), (2027, 10, 31, 2, 0))):
            self.assertEqual(kosten.berlin(datetime.datetime(*utc)), datetime.datetime(*deutsch), utc)


class GeminiPreise(unittest.TestCase):
    def test_modelle_und_stichtage(self):
        p = kosten.gemini_preis
        self.assertEqual(p("gemini-4-hydrogen", "2026-12-01"), (1.5, 7.5))
        self.assertEqual(p("models/gemini-4-neon", "2027-03-01"), (3.0, 15.0))
        self.assertEqual(p("gemini-4-carbon", "2026-11-30"), (2.0, 10.0))
        self.assertIsNone(p("gemini-4-carbon", "2026-12-01"))
        self.assertIsNone(p("gemini-4-argon", "2026-12-01"))
        self.assertEqual(p("gemini-3.8-flash", "2026-12-31"), (0.75, 3.75))
        self.assertEqual(p("gemini-3.8-flash", "2027-01-01"), (1.5, 7.5))
        self.assertEqual(p("gemini-3.8-flash-tts", "2026-12-01"), (0.5, 9.0))
        self.assertEqual(p("gemini-3.8-flash-lite-tts", "2026-12-01"), (0.5, 6.0))
        for unbekannt in ("gemini-3.8-flash-lite", "gemini-4-hydrogen-mini", "gemini-2.5-flash", ""):
            self.assertIsNone(p(unbekannt, "2026-12-01"), unbekannt)


class Uebersicht(ServerTest):
    module = ("system", "ki", "kosten")

    def setUp(self):
        self.app.einstellungen.aendern({"openrouter_key": GEHEIM, "gemini_key": "AIza-geheim", "claude_key": "",
                                        "strikt_lokal": False, "euro_kurs": 0.5, "kosten_limit": 0.0})
        self.k = self.app.dienste["kosten"]
        self.k.tage.clear()
        self.k.stunden.clear()
        self.k.openrouter = abrechnung.OpenRouterVerbrauch()
        p = mock.patch.object(abrechnung.netz, "json_anfrage", return_value=ANTWORT)
        self.netz = p.start()
        self.addCleanup(p.stop)

    def holen(self):
        status, _, j = self.get("/api/kosten?neu=1")
        self.assertEqual(status, 200)
        self.assertNotIn("sk-or", json.dumps(j))
        self.assertNotIn("AIza", json.dumps(j))
        return j, {a["id"]: a for a in j["anbieter"]}

    def test_abrechnung_neben_schaetzung(self):
        self.k.buchen_fest("openrouter", "x (Websuche)", 0.06, True)
        self.k.buchen_fest("gemini", "gemini-x", 0.0, True)
        self.k.buchen_fest("claude", "claude-x", 1.0, True)
        self.k.buchen_fest("ollama", "lokal", 9.0, False)
        j, a = self.holen()
        self.assertEqual(sorted(a), ["claude", "gemini", "openrouter"])
        o = a["openrouter"]
        self.assertEqual(o["titel"], "OpenRouter (laut Abrechnung): 0,21 € (0,43 $) gesamt · "
                                     "heute laut Anbieter (UTC) 0,02 € (0,04 $)")
        self.assertIsInstance(o["echt"]["usd"], dict)             # objects in the JSON, never a rendered string
        self.assertIsInstance(o["echt"]["eur"], dict)
        self.assertEqual(o["echt"]["usd"], {"gesamt": 0.43, "heute_utc": 0.04, "limit": 5.0, "rest": 4.57})
        self.assertAlmostEqual(o["echt"]["eur"]["rest"], 4.57 * 0.5)
        self.assertAlmostEqual(o["geschaetzt"]["gesamt"], 0.03)
        self.assertIn("Rest am Schlüssel: 2,29 € (4,57 $) von 2,50 € (5,00 $) (je Monat)", o["zeilen"])
        self.assertNotIn("Woche", " ".join(o["zeilen"]))          # UTC week and month are not shown
        self.assertIsNone(a["claude"]["echt"])
        self.assertIn("Admin", " ".join(a["claude"]["info"]))
        self.assertIn("Cloud-Billing", " ".join(a["gemini"]["info"]))
        s = j["summen"]
        self.assertTrue(s["abrechnung"])
        # total: billed OpenRouter (0.43 USD) instead of the 0.06 counted, plus 1 USD counted for Claude
        self.assertAlmostEqual(s["gesamt"], (0.43 + 1.0) * 0.5)
        self.assertAlmostEqual(s["rest_geschaetzt"], 1.0 * 0.5)
        self.assertEqual(s["usd"], 0.43)
        for zeitraum in ("heute", "woche", "monat"):              # periods: Jarvis' own count only
            self.assertAlmostEqual(s[zeitraum], 1.06 * 0.5, msg=zeitraum)
        self.assertAlmostEqual(j["monat"]["eur"], 1.06 * 0.5)     # own count, used by the limit, unchanged

    def test_gemini_aus_token(self):
        self.app.einstellungen.aendern({"kosten_preise": ""})
        alle = self.app.einstellungen.alle
        with mock.patch.object(self.app.einstellungen, "alle", lambda: dict(alle(), geminilive_kostenlos=False)):
            usd = self.k.buchen("gemini", "gemini-4-hydrogen", {"ein": 2_000_000, "aus": 1_000_000}, True)
            j = self.k.uebersicht()
        self.assertAlmostEqual(usd, 2 * 1.5 + 7.5)
        g = {a["id"]: a for a in j["anbieter"]}["gemini"]
        self.assertTrue(g["titel"].startswith("Gemini (geschätzt aus Token-Zählung): 5,25 €"), g["titel"])
        self.assertIn("2.000.000 Token Eingabe, 1.000.000 Token Ausgabe", " ".join(g["info"]))
        self.assertIn("Google-Cloud-Konsole", " ".join(g["zeilen"] + g["info"]))
        with mock.patch.object(self.app.einstellungen, "alle", lambda: dict(alle(), geminilive_kostenlos=True)):
            self.assertEqual(self.k.preis("gemini", "gemini-4-hydrogen"), (0.0, 0.0))
            self.assertEqual(self.k.sperre_grund("gemini", "gemini-4-carbon"), "")

    def test_ohne_abruf_gilt_die_schaetzung(self):
        self.netz.side_effect = OSError()
        self.k.buchen_fest("openrouter", "x", 0.06, True)
        j, a = self.holen()
        self.assertIsNone(a["openrouter"]["echt"])
        self.assertIn("nicht abrufbar", a["openrouter"]["titel"])
        self.assertFalse(j["summen"]["abrechnung"])
        self.assertIsNone(j["summen"]["usd"])
        self.assertAlmostEqual(j["summen"]["gesamt"], 0.03)

    def test_nach_mitternacht_kein_widerspruch(self):
        """00:15 in Germany on 1 December is still 30 November for OpenRouter."""
        vorher = kosten.berlin(datetime.datetime(2026, 11, 30, 22, 0))            # 23:00 German time
        danach = kosten.berlin(datetime.datetime(2026, 11, 30, 23, 15))
        with mock.patch.object(kosten, "jetzt", return_value=vorher):
            self.k.buchen_fest("openrouter", "x", 0.04, True)
        with mock.patch.object(kosten, "jetzt", return_value=danach):
            j, a = self.holen()
        self.assertEqual([j["summen"][p] for p in ("heute", "monat")], [0.0, 0.0])
        self.assertEqual((j["heute"]["eur"], j["monat"]["eur"], j["stunde"]["eur"]), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(j["summen"]["woche"], 0.02)                        # Monday and Tuesday: same week
        self.assertEqual(j["verlauf"][-1]["tag"], "2026-12-01")
        self.assertAlmostEqual(j["verlauf"][-2]["eur"], 0.02)
        self.assertAlmostEqual(j["summen"]["gesamt"], 0.43 * 0.5)
        self.assertIn("heute laut Anbieter (UTC) 0,02 € (0,04 $)", a["openrouter"]["titel"])

    def test_kein_limit(self):
        self.netz.return_value = {"data": dict(ANTWORT["data"], limit=None, limit_remaining=None)}
        _, a = self.holen()
        self.assertIn("Kein Limit am Schlüssel", " ".join(a["openrouter"]["zeilen"]))

    def test_gemini_gratis_tarif(self):
        self.k.buchen_fest("gemini", "gemini-x", 0.2, True)
        alle = self.app.einstellungen.alle
        for gratis, summe in ((True, 0.0), (False, 0.1), (None, 0.1)):
            with mock.patch.object(self.app.einstellungen, "alle",
                                   lambda: dict(alle(), geminilive_kostenlos=gratis, openrouter_key="")):
                j = self.k.uebersicht()
            g = {a["id"]: a for a in j["anbieter"]}["gemini"]
            self.assertEqual("0 € im Gratis-Tarif · Anfragen heute: 1" in g["titel"], gratis is True)
            self.assertAlmostEqual(j["summen"]["gesamt"], summe)
        self.netz.assert_not_called()


if __name__ == "__main__":
    unittest.main()
