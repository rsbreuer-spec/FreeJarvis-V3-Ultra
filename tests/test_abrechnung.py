"""Cost overview: what the provider booked (OpenRouter, GET /key) next to Jarvis' own count. All answers are mocked."""
import io
import json
import unittest
import urllib.error
from unittest import mock

from helfer import ServerTest

from jarvis.ki import abrechnung, anbieter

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
        self.assertEqual(o["titel"], "OpenRouter (laut Abrechnung): 0,43 $ gesamt · heute 0,04 $")
        self.assertEqual(o["echt"]["usd"]["gesamt"], 0.43)
        self.assertEqual(o["echt"]["rest"], 4.57)
        self.assertAlmostEqual(o["geschaetzt"]["gesamt"], 0.03)
        self.assertIn("Rest am Schlüssel: 4,57 $ von 5,00 $ (je Monat)", o["zeilen"])
        self.assertIsNone(a["claude"]["echt"])
        self.assertIn("Admin", " ".join(a["claude"]["info"]))
        self.assertIn("Cloud-Billing", " ".join(a["gemini"]["info"]))
        s = j["summen"]
        self.assertTrue(s["abrechnung"])
        # billed OpenRouter (0.04 / 0.43 USD) instead of the 0.06 counted, plus 1 USD counted for Claude
        self.assertAlmostEqual(s["heute"], (0.04 + 1.0) * 0.5)
        self.assertAlmostEqual(s["gesamt"], (0.43 + 1.0) * 0.5)
        self.assertAlmostEqual(j["monat"]["eur"], 1.06 * 0.5)     # own count, used by the limit, unchanged

    def test_ohne_abruf_gilt_die_schaetzung(self):
        self.netz.side_effect = OSError()
        self.k.buchen_fest("openrouter", "x", 0.06, True)
        j, a = self.holen()
        self.assertIsNone(a["openrouter"]["echt"])
        self.assertIn("nicht abrufbar", a["openrouter"]["titel"])
        self.assertFalse(j["summen"]["abrechnung"])
        self.assertAlmostEqual(j["summen"]["gesamt"], 0.03)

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
