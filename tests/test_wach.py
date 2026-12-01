"""Waking the chosen brain after the wake word: the local model (plugin lokalki) sleeps after 5 minutes, Jarvis says
so, questions wait and are answered afterwards. Browser side with node (web/app/wach.js), server side: the wake-up
conversations that are found before their first save (module chat). The wake-up request itself: test_lokalki.py."""
import os
import shutil
import subprocess
import threading
import unittest
from unittest import mock

from helfer import WURZEL
from test_chat import ChatBasis

from jarvis.ki import prompt
from jarvis.ki.filter import Filter
from jarvis.module import chat as chat_mod

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class ImBrowser(unittest.TestCase):
    def test_wach(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "wach.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 7, ausgabe)


class GespraechVorDemSpeichern(ChatBasis):
    """Ralph's test: while Bonsai was waking up, Gemini Live asked again and the second question named the conversation
    of the first one, which was not saved yet: "Gespräch nicht gefunden." """

    def test_zweite_frage_findet_das_laufende_gespraech(self):
        orig = chat_mod.gespraech_fuehren
        gestartet, los, erste = threading.Event(), threading.Event(), {}

        def langsam(app, gs, g, text, *a, **kw):
            if text == "Siehst du mich?":
                erste["id"] = g["id"]
                gestartet.set()
                los.wait(10)                            # the model is still loading
            return orig(app, gs, g, text, *a, **kw)
        ergebnis = {}
        with mock.patch.object(chat_mod, "gespraech_fuehren", side_effect=langsam):
            t = threading.Thread(target=lambda: ergebnis.setdefault("ev", self.chat("Siehst du mich?")))
            t.start()
            self.assertTrue(gestartet.wait(10))
            try:
                ev = self.chat("Siehst du mich wirklich?", gespraech=erste["id"])       # 200, not 404
            finally:
                los.set()
                t.join(10)
        self.assertEqual(self.gid(ev), erste["id"])
        self.assertEqual(self.gid(ergebnis["ev"]), erste["id"])
        gs = self.app.dienste["gespraeche"]
        self.assertNotIn(erste["id"], gs.offen, "saved: no longer kept in memory")
        texte = [m["text"] for m in gs.laden(erste["id"])["nachrichten"] if m["rolle"] == "user"]
        self.assertEqual(sorted(texte), ["Siehst du mich wirklich?", "Siehst du mich?"])

    def test_unbekanntes_gespraech_bleibt_404(self):
        s, _, _ = self.roh("POST", "/api/chat", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=b'{"text": "Hallo", "gespraech": "' + b"0" * 32 + b'"}')
        self.assertEqual(s, 404)

    def test_nie_gespeichert_bleibt_nicht_im_speicher(self):
        gs = self.app.dienste["gespraeche"]
        with mock.patch.object(chat_mod, "gespraech_fuehren", side_effect=RuntimeError("kaputt")):
            s, _, _ = self.roh("POST", "/api/chat", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                               koerper=b'{"text": "Hallo"}')
        self.assertEqual(gs.offen, {})


class BonsaiImSprachweg(ChatBasis):
    """Ralph's test on 01.12. with Bonsai: a search line without "]" was shown as the answer, and after an answer cut
    off by hanging up ("Ja,") every answer was "Ja"."""

    def test_offene_suchzeile_wird_nicht_vorgelesen(self):
        f = Filter()
        text = f("Moment. [suche: Wetter Vaihingen an der Enz Regen") + f("", ende=True)
        self.assertEqual((text.strip(), f.gesammelt["suche"]), ("Moment.", ["Wetter Vaihingen an der Enz Regen"]))
        f = Filter()
        self.assertEqual(f("Das [war] so. Und [halb", ende=True) + f("", ende=True), "Das [war] so. Und [halb")

    def test_suche_ohne_suchdienst_gibt_eine_antwort(self):
        self.einstellen(websuche=False)
        # not a weather question: those go to the weather tool since the wetter patch
        self.ki.antwort = "[suche: Lumora Konkurrenz"
        ev = self.chat("Was macht die Konkurrenz von Lumora?", gesprochen=True)
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Dazu müsste ich im Web suchen, und das klappt gerade nicht.")

    def test_abgebrochene_kurzantwort_nicht_im_verlauf(self):
        verlauf = [{"rolle": "user", "text": "Siehst du mich?"},
                   {"rolle": "assistant", "text": "Ja,", "unvollstaendig": True},
                   {"rolle": "user", "text": "Stell den Wächter aus."},
                   {"rolle": "assistant", "text": "Ein langer Anfang einer Antwort, die abgebrochen wurde, bleibt.",
                    "unvollstaendig": True},
                   {"rolle": "user", "text": "Wer bin ich?"}]
        _, msgs = prompt.teilen(verlauf)
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertEqual(msgs[0]["content"], "Siehst du mich?\nStell den Wächter aus.")


if __name__ == "__main__":
    unittest.main()
