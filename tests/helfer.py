# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Hilfen für Tests: Jarvis mit eigenem, leerem Datenordner auf einem freien Port starten."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WURZEL not in sys.path:
    sys.path.insert(0, WURZEL)

# Tests never pick up speech programs installed on this PC
os.environ["JARVIS_STIMME_ORDNER"] = ""

from jarvis.app import App  # noqa: E402


class ServerTest(unittest.TestCase):
    """Startet pro Testklasse einen Jarvis. self.port, self.app, self.daten stehen bereit."""
    module = ("system",)

    @classmethod
    def setUpClass(cls):
        cls.daten = tempfile.mkdtemp(prefix="jarvis-test-")
        cls.app = App(cls.daten, module=cls.module)
        cls.vorbereiten(cls.app)
        cls.srv = cls.app.server(0)
        cls.port = cls.srv.port
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def vorbereiten(cls, app):
        pass

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.daten, ignore_errors=True)

    def roh(self, methode, pfad, kopf=None, koerper=None, host=None):
        """Anfrage mit voller Kontrolle über die Kopfzeilen. Gibt (status, kopf, text) zurück."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host if host is not None else "localhost:%d" % self.port}
        h.update(kopf or {})
        h = {k: v for k, v in h.items() if v is not None}
        c.request(methode, pfad, body=koerper, headers=h)
        r = c.getresponse()
        text = r.read().decode("utf-8", "replace")
        c.close()
        return r.status, r, text

    def get(self, pfad, **kw):
        s, r, t = self.roh("GET", pfad, **kw)
        return s, r, _json(t)

    def post(self, pfad, daten, kopf=None, **kw):
        h = {"Content-Type": "application/json", "X-Jarvis": "1"}
        h.update(kopf or {})
        s, r, t = self.roh("POST", pfad, kopf=h, koerper=json.dumps(daten).encode("utf-8"), **kw)
        return s, r, _json(t)


def _json(t):
    try:
        return json.loads(t)
    except ValueError:
        return {"_text": t}
