"""Conversation mode of the classic voice path: its settings (module stimme) and the browser side (gespraech.js)."""
import os
import shutil
import subprocess
import unittest

from jarvis.module import stimme

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")


class Einstellungen(unittest.TestCase):
    def test_wartezeit_und_ton(self):
        o = {x.schluessel: x for x in stimme.OPTIONEN}
        zeit, ton = o["gespraech_folge_sekunden"], o["gespraech_ton"]
        self.assertEqual((zeit.typ, zeit.standard, zeit.minimum, zeit.maximum), ("int", 8, 0, 60))
        self.assertEqual((ton.typ, ton.standard), ("bool", True))


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Browser(unittest.TestCase):
    def test_gespraechsmodus_im_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "gespraech.js")], capture_output=True, timeout=90)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 19, ausgabe)


if __name__ == "__main__":
    unittest.main()
