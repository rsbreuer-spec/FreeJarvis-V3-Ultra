"""Gemini Live falls back to the classic voice path on quota or key errors (browser side, run with node)."""
import os
import shutil
import subprocess
import unittest

from helfer import WURZEL

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class RueckfallTest(unittest.TestCase):
    def test_rueckfall_im_browser(self):
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "live_rueckfall.js")], capture_output=True, timeout=60)
        ausgabe = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, ausgabe)
        self.assertEqual(ausgabe.count("ok: "), 11, ausgabe)


if __name__ == "__main__":
    unittest.main()
