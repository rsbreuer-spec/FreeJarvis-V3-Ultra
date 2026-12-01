# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugin „Leitstand“: token use per session from Claude Code's transcripts (mocked files in a temporary folder,
never the real ~/.claude). Only numbers and model names come out, each answer counts once, files are read only where
they grew, sub-agents count to their session, and the overview sums up today, the last days and the projects."""
import json
import os
import time

import test_leitstand
import test_leitstand_sitzungen as sitzungen
from test_leitstand_sitzungen import GEHEIM, ORT, _iso


def antwort(mid, modell="claude-opus-5-5", ein=1000, aus=2000, lesen=100000, schreiben=3000, std=1000, zeit=None,
            inhalt=None, web=0):
    """An assistant line shaped like Claude Code's: envelope, message with content, then usage, then the time."""
    zeit = time.time() - 60 if zeit is None else zeit
    return {"parentUuid": "p", "isSidechain": False,
            "message": {"model": modell, "id": mid, "type": "message", "role": "assistant",
                        "content": inhalt if inhalt is not None else [{"type": "text", "text": GEHEIM}],
                        "stop_reason": "end_turn",
                        "usage": {"input_tokens": ein, "cache_creation_input_tokens": schreiben,
                                  "cache_read_input_tokens": lesen, "output_tokens": aus,
                                  "server_tool_use": {"web_search_requests": web},
                                  "cache_creation": {"ephemeral_1h_input_tokens": std,
                                                     "ephemeral_5m_input_tokens": schreiben - std}}},
            "type": "assistant", "uuid": "u-" + mid, "timestamp": _iso(zeit), "cwd": ORT, "sessionId": "s"}


def frage(text=GEHEIM, meta=False):
    z = {"parentUuid": "p", "isSidechain": False, "type": "user", "message": {"role": "user", "content": text},
         "uuid": "q", "timestamp": _iso(time.time() - 120)}
    if meta:
        z["isMeta"] = True
    return z


def ergebnis():
    return {"parentUuid": "p", "type": "user", "message": {"role": "user", "content": [
        {"tool_use_id": "t1", "type": "tool_result", "content": GEHEIM}]}, "timestamp": _iso(time.time() - 100)}


KOSTEN = (1000 * 4 + 2000 * 20 + 100000 * 0.2 + 2000 * 4 * 1.25 + 1000 * 4 * 2) / 1e6      # one answer above


class Verbrauch(test_leitstand.Fall):
    datei = sitzungen.Sitzungen.datei          # the same mocked session files

    def zeile(self, sid):
        return next(s for p in self.ls.status()["projekte"] for s in p["sitzungen"] + p["aeltere"]
                    if s["id"] == "claude-code/" + sid)

    def test_zahlen_je_session_ohne_inhalte(self):
        werkzeug = [{"type": "tool_use", "id": "toolu_1", "name": "Bash",
                     "input": {"usage": {"input_tokens": 777777}, "command": GEHEIM}}]
        falle = GEHEIM + ' "usage":{"input_tokens":999999} "model":"claude-fable-5-2"'
        self.datei("v-1", titel="Mit Verbrauch", mehr=[
            frage(), ergebnis(), frage(meta=True), frage([{"type": "text", "text": GEHEIM}]),
            antwort("msg_a", aus=10, inhalt=werkzeug),                  # first line of an answer ...
            antwort("msg_a", inhalt=[{"type": "text", "text": falle}]),  # ... the same answer, final numbers
            antwort("msg_b", modell="claude-haiku-5-5", ein=500, aus=100, lesen=0, schreiben=0, std=0, web=2),
            antwort("msg_c", modell="<synthetic>", ein=0, aus=0, lesen=0, schreiben=0, std=0)])
        v = self.zeile("v-1")["verbrauch"]
        self.assertEqual((v["eingabe"], v["ausgabe"], v["cache_lesen"], v["cache_schreiben"]),
                         (1500, 2100, 100000, 3000), "each answer once, the last line wins, no number from texts")
        self.assertEqual(v["tokens"], 1500 + 2100 + 100000 + 3000)
        self.assertEqual((v["anfragen"], v["zuege"], v["werkzeuge"], v["websuchen"]), (2, 3, 1, 2),
                         "the prompt of the file itself and two of these; no tool result, no meta line")
        self.assertEqual([m["name"] for m in v["modelle"]], ["claude-opus-5-5", "claude-haiku-5-5"])
        haiku = (500 * .1 + 100 * .5) / 1e6 + 2 * .01
        self.assertAlmostEqual(v["kosten"], round(KOSTEN + haiku, 4), places=6)
        self.assertFalse(v["kosten_unvollstaendig"])
        self.assertEqual(v["tage"][-1], v["tokens"], "today's tokens in the last of seven days")
        self.assertEqual(len(v["tage"]), 7)
        st = json.dumps(self.ls.status(), ensure_ascii=False)
        for verboten in (GEHEIM, "777777", "999999", "Bash"):
            self.assertNotIn(verboten, st)

    def test_liest_nur_was_dazukam(self):
        pfad = self.datei("v-2", mehr=[antwort("msg_1")])
        self.ls.status()
        vorher = self.ls.verbrauch.cache[pfad]
        self.ls.status()
        self.assertIs(self.ls.verbrauch.cache[pfad], vorher, "unchanged file: not read again")
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(json.dumps(antwort("msg_2"), separators=(",", ":")) + "\n")
            f.write(json.dumps(antwort("msg_3"), separators=(",", ":"))[:200])        # still being written
        self.assertEqual(self.zeile("v-2")["verbrauch"]["anfragen"], 2, "an unfinished line waits")
        neu = self.ls.verbrauch.cache[pfad]
        self.assertGreater(neu["pos"], vorher["pos"])
        self.assertEqual(len(vorher["eintraege"]), 1, "the earlier state is not changed in place")
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(json.dumps(antwort("msg_3"), separators=(",", ":"))[200:] + "\n")
        self.assertEqual(self.zeile("v-2")["verbrauch"]["anfragen"], 3)
        with open(pfad, "w", encoding="utf-8") as f:                                 # written anew: from the start
            f.write(json.dumps(antwort("msg_9", aus=5), separators=(",", ":")) + "\n")
        self.assertEqual(self.zeile("v-2")["verbrauch"]["ausgabe"], 5)

    def test_unteragenten_zaehlen_zur_session(self):
        pfad = self.datei("v-3", mehr=[antwort("msg_h")])
        unter = os.path.join(pfad[:-6], "subagents")
        os.makedirs(unter)
        with open(os.path.join(unter, "agent-x.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(antwort("msg_u", modell="claude-sonnet-5-5", ein=10, aus=20, lesen=0, schreiben=0,
                                       std=0), separators=(",", ":")) + "\n")
            f.write(json.dumps(frage(), separators=(",", ":")) + "\n")
        v = self.zeile("v-3")["verbrauch"]
        self.assertEqual(v["anfragen"], 2)
        self.assertEqual(v["unteragenten"], 30)
        self.assertEqual(v["zuege"], 1, "only the prompt of the main file; a sub-agent's task is no turn")

    def test_ueberblick_heute_tage_projekte(self):
        jetzt = time.time()
        self.datei("v-4", mehr=[antwort("msg_x"), antwort("msg_alt", zeit=jetzt - 3 * 86400)])
        self.datei("v-5", ort=r"C:\Projekte\Shop", ordner="C--Projekte-Shop",
                   mehr=[antwort("msg_x"), antwort("msg_y", modell="claude-neu-9", ein=7, aus=0, lesen=0,
                                                   schreiben=0, std=0)])    # copied answer + unknown model
        st = self.ls.status()
        u = st["verbrauch"]
        eins = 1000 + 2000 + 100000 + 3000
        self.assertEqual(u["heute"]["tokens"], eins + 7, "a copied answer counts once")
        self.assertAlmostEqual(u["heute"]["kosten"], round(KOSTEN, 2))
        self.assertEqual([t["tokens"] for t in u["tage"]], [0, 0, 0, eins, 0, 0, eins + 7])
        self.assertEqual(u["summe"]["tokens"], 2 * eins + 7)
        je = {p["name"]: p["tokens"] for p in u["projekte"]}
        self.assertEqual(sum(je.values()), u["summe"]["tokens"], "the copied answer in one project only")
        self.assertEqual(set(je), {"FreeJarvisV3Ultra", "Shop"})
        self.assertTrue(u["vollstaendig"])
        shop = next(s for p in st["projekte"] if p["name"] == "Shop" for s in p["sitzungen"])
        self.assertTrue(shop["verbrauch"]["kosten_unvollstaendig"], "a model without a price is said")
        self.assertIsNone(shop["verbrauch"]["modelle"][1]["kosten"])
        self.assertEqual(shop["ort"], r"C:\Projekte\Shop")
        self.assertIsInstance(shop["start_ts"], int)

    def test_ohne_transkript_kein_verbrauch(self):
        self.assertIsNone(self.ls.verbrauch.summe([], ["2026-12-01"]))
        self.assertIsNone(self.ls.verbrauch.summe([os.path.join(self.claude, "fehlt.jsonl")], ["2026-12-01"]))

    def test_preise(self):
        m = self.modul
        self.assertEqual(m.preis("claude-opus-5-5"), (4, 20, .2))
        self.assertEqual(m.preis("claude-opus-5"), (5, 25, .5))
        self.assertEqual(m.preis("claude-fable-5-2"), (8, 40, .2))
        self.assertEqual(m.preis("claude-fable-5-1"), (10, 50, 1))
        self.assertEqual(m.preis("claude-opus-4-1-20250805"), (15, 75, 1.5))
        self.assertIsNone(m.preis("gemini-3"))
        # Claude Code's own cost entry for one real session: 8.7541904 USD for these numbers
        self.assertAlmostEqual(m.kosten("claude-opus-5-5", [1166, 124888, 18351792, 0, 322676, 0]), 8.7541904, places=6)

    def test_im_hintergrund(self):
        pfad = self.datei("v-6", mehr=[antwort("msg_1")])
        v = self.modul.Verbrauch()
        v.anstossen([pfad])
        for _ in range(200):
            if v.fertig and not v.laeuft:
                break
            time.sleep(0.01)
        self.assertEqual(v.summe([pfad], [])["anfragen"], 1)

