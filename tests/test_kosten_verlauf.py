"""Cost overview: hour, week and 14-day history in /api/kosten."""
import datetime
import unittest

from helfer import ServerTest

from jarvis.module.kosten import jetzt


class KostenVerlauf(ServerTest):
    module = ("system", "kosten")

    def test_stunde_woche_verlauf(self):
        k = self.app.dienste["kosten"]
        k.buchen_fest("gemini", "gemini-3.8-live", 0.5, True)
        k.buchen_fest("ollama", "lokal", 9.0, False)               # local never counts
        alt = (jetzt().date() - datetime.timedelta(days=3)).isoformat()
        k.tage.setdefault(alt, {})["claude|x"] = {"usd": 1.0, "ein": 0, "aus": 0, "anfragen": 1, "suchen": 0}
        _, _, j = self.get("/api/kosten")
        kurs = j["kurs"]
        self.assertAlmostEqual(j["stunde"]["eur"], 0.5 * kurs, places=4)
        self.assertAlmostEqual(j["heute"]["eur"], 0.5 * kurs, places=4)
        self.assertEqual(len(j["verlauf"]), 14)
        self.assertEqual(j["verlauf"][-1]["tag"], jetzt().date().isoformat())
        self.assertAlmostEqual(j["verlauf"][-4]["eur"], 1.0 * kurs, places=4)
        erwartet = 0.5 + (1.0 if jetzt().date().weekday() >= 3 else 0)
        self.assertAlmostEqual(j["woche"]["eur"], erwartet * kurs, places=4)
        self.assertEqual(len(j["stunden_heute"]), 24)
        self.assertAlmostEqual(sum(j["stunden_heute"]), 0.5 * kurs, places=4)


if __name__ == "__main__":
    unittest.main()
