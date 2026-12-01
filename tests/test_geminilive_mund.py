"""Gemini Live as the voice only: the model chosen in the header thinks. Browser side run with node (Google and the
model are faked there); the chat path's spoken hint against the fake AI server."""
import json
import os
import shutil
import subprocess
import unittest

from helfer import WURZEL
from test_chat import ChatBasis

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class ImBrowser(unittest.TestCase):
    def test_mund(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "live_mund.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 22, ausgabe)


class GesprocheneFrage(ChatBasis):
    def system(self):
        return json.dumps(self.ki.an("/api/chat")[-1]["body"]["messages"][0], ensure_ascii=False)

    def test_gesprochen_immer_kurz(self):
        """Spoken: the length of a conversation (short for commands, up to five sentences for ideas), whatever the
        setting says; plus how to treat speech recognition errors."""
        self.einstellen(antwortlaenge="ausfuehrlich", sparmodus=False)
        ev = self.chat("Erklär mir Quantenphysik", gesprochen=True)
        self.assertEqual(self.typ(ev, "fertig")[0]["text"], "Hallo Welt")
        self.assertIn("Antworte wie im Gespräch", self.system())
        self.assertIn("Spracherkennung", self.system())
        self.assertNotIn("gründlich", self.system())
        self.chat("Erklär mir Quantenphysik")
        self.assertIn("gründlich", self.system(), "typed questions keep the setting")
        self.assertNotIn("Antworte wie im Gespräch", self.system())
        self.assertNotIn("Spracherkennung", self.system())

    def test_wer_spricht_und_welches_modell(self):
        """A spoken question tells the model which voice reads it out and which model it is itself."""
        self.chat("Mit welcher Stimme sprichst du?", gesprochen=True, mund="Gemini Live, Stimme Charon")
        self.assertIn("Vorgelesen wird gerade mit: Gemini Live, Stimme Charon", self.system())
        self.assertIn("lokal:1b", self.system())
        self.chat("Mit welcher Stimme sprichst du?")
        self.assertNotIn("Vorgelesen wird", self.system(), "typed: nothing about voices")

    def test_nur_echtes_ja(self):
        self.einstellen(antwortlaenge="ausfuehrlich", sparmodus=False)
        self.chat("Hallo", gesprochen="ja")
        self.assertIn("gründlich", self.system())


if __name__ == "__main__":
    unittest.main()
