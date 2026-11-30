"""OpenRouter as a provider: model list with prices, favourites, routing to the right address and key, costs."""
import unittest
from unittest import mock

from helfer import ServerTest

from jarvis.ki import anbieter, werkzeugruf

LISTE = {"data": [
    {"id": "google/gemini-2.5-flash", "pricing": {"prompt": "0.0000003", "completion": "0.0000025"},
     "architecture": {"output_modalities": ["text"]}},
    {"id": "deepseek/deepseek-chat", "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}},
    {"id": "black-forest-labs/flux", "pricing": {"prompt": "0", "completion": "0"},
     "architecture": {"output_modalities": ["image"]}},
]}


class OpenRouterAnbieter(unittest.TestCase):
    def setUp(self):
        anbieter.cache_leeren()

    def test_modelle_und_preise(self):
        s = {"openrouter_key": "sk-or-geheim"}
        with mock.patch.object(anbieter.netz, "json_anfrage", return_value=LISTE) as a:
            r = anbieter.modelle_openrouter(s)
        self.assertEqual(r["modelle"], ["deepseek/deepseek-chat", "google/gemini-2.5-flash"])     # no image model
        self.assertEqual(a.call_args[1]["kopf"], {"Authorization": "Bearer sk-or-geheim"})
        ein, aus = anbieter.openrouter_preis("google/gemini-2.5-flash")
        self.assertAlmostEqual(ein, 0.3)
        self.assertAlmostEqual(aus, 2.5)
        favoriten = [{"namen": "Flash", "anbieter": "openrouter", "modell": "google/gemini-2.5-flash"}]
        with mock.patch.object(anbieter.netz, "json_anfrage", return_value=LISTE):
            r = anbieter.modelle_openrouter(dict(s, modell_favoriten=favoriten))
        self.assertEqual(len(r["modelle"]), 2)                  # favourites no longer shorten the list

    def test_ohne_schluessel_und_strikt(self):
        self.assertIn("Schlüssel", anbieter.modelle_openrouter({})["fehler"])
        self.assertEqual(anbieter.modelle_openrouter({"openrouter_key": "x", "strikt_lokal": True})["fehler"],
                         anbieter.STRIKT_SPERRE)
        self.assertTrue(anbieter.ist_cloud({}, "openrouter"))

    def test_strom_nutzt_openrouter_adresse(self):
        gesehen = {}

        def fake(s, *rest):
            gesehen.update(url=s["openai_url"], key=s["openai_key"])
            yield "Hallo"
        s = {"openrouter_key": "sk-or-geheim", "openai_url": "http://127.0.0.1:8080/v1", "openai_key": "lokal"}
        with mock.patch.object(anbieter, "_openai", fake):
            self.assertEqual("".join(anbieter.STROEME["openrouter"](s, "m", "sys", [], {}, None)), "Hallo")
        self.assertEqual(gesehen, {"url": anbieter.OPENROUTER_BASIS, "key": "sk-or-geheim"})

    def test_werkzeugruf_nutzt_openrouter(self):
        s = {"openrouter_key": "sk-or-geheim"}
        antwort = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}}
        with mock.patch.object(werkzeugruf.netz, "json_anfrage", return_value=antwort) as a:
            werkzeugruf.anfrage(s, "openrouter", "m", {"msgs": []}, [])
        self.assertTrue(a.call_args[0][0].startswith(anbieter.OPENROUTER_BASIS))
        self.assertEqual(a.call_args[1]["kopf"], {"Authorization": "Bearer sk-or-geheim"})


class OpenRouterKosten(ServerTest):
    module = ("system", "ki", "kosten")

    def test_preis_aus_liste(self):
        anbieter._OR_PREISE["google/gemini-2.5-flash"] = (0.3, 2.5)
        k = self.app.dienste["kosten"]
        self.assertEqual(k.preis("openrouter", "google/gemini-2.5-flash"), (0.3, 2.5))
        self.assertIsNone(k.preis("openrouter", "unbekannt/x"))
        usd = k.buchen("openrouter", "google/gemini-2.5-flash", {"ein": 1_000_000, "aus": 1_000_000}, True)
        self.assertAlmostEqual(usd, 2.8)


if __name__ == "__main__":
    unittest.main()
