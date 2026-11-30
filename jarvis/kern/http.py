# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""HTTP-Server: nimmt Anfragen an, prüft sie (sicherheit.py) und verteilt sie an Routen der Module.

- /api/...   JSON-Routen, von Modulen angemeldet (app.route)
- alles andere: Dateien aus web/ – nur dort, nur bekannte Dateitypen, keine versteckten Dateien

Fehler im Code eines Moduls landen geschwärzt in daten/fehler.log. Der Browser bekommt nur eine kurze Meldung,
nie einen Stacktrace.
"""
import json
import os
import re
import socket
import ssl
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import geraete as geraete_mod
from . import protokoll, sicherheit
from .pfade import WEB, innerhalb

MAX_KOERPER = 1_000_000
MAX_TIEFE = 32
MAX_PFAD = 2048

DATEITYPEN = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".woff2": "font/woff2", ".wasm": "application/wasm",
    ".txt": "text/plain; charset=utf-8", ".webmanifest": "application/manifest+json",
    ".tflite": "application/octet-stream", ".binarypb": "application/octet-stream", ".data": "application/octet-stream",
    ".bin": "application/octet-stream", ".onnx": "application/octet-stream",
}


class JarvisFehler(Exception):
    """Fehler mit Meldung für den Nutzer, z. B. raise JarvisFehler(400, 'Text fehlt')."""

    def __init__(self, code, text):
        Exception.__init__(self, text)
        self.code, self.text = code, text


class Abgebrochen(Exception):
    """Der Browser hat die Verbindung getrennt (Seite neu geladen, Fenster zu, Stopp gedrückt)."""


class Anfrage(object):
    __slots__ = ("methode", "pfad", "query", "daten", "kopf", "app", "_handler", "geraet", "heimnetz", "antwort_kopf",
                 "client_ip")

    def __init__(self, methode, pfad, query, daten, kopf, app, handler=None, geraet=None, heimnetz=False, client_ip=""):
        self.methode, self.pfad, self.query, self.daten, self.kopf, self.app = methode, pfad, query, daten, kopf, app
        self._handler = handler
        self.geraet = geraet            # gekoppeltes Gerät (dict) oder None (dieser PC)
        self.heimnetz = heimnetz        # True: kam über den HTTPS-Zugang im Heimnetz
        self.antwort_kopf = []          # zusätzliche Kopfzeilen der Antwort (z. B. Set-Cookie bei der Kopplung)
        self.client_ip = client_ip

    def binaer(self, daten, art, extra=()):
        """Antwortet mit Binärdaten (z. B. Audio). Die Route gibt danach None zurück."""
        h = self._handler
        h.send_response(200)
        for k, v in extra:
            h.send_header(k, v)
        h.send_header("Content-Type", art)
        h.send_header("Content-Length", str(len(daten)))
        h.send_header("Cache-Control", "no-store")
        h._schutz()
        h.end_headers()
        h.wfile.write(daten)

    def strom(self):
        """Beginnt eine Antwort als Strom (eine JSON-Zeile je Ereignis, application/x-ndjson).
        Gibt eine Funktion senden(obj) zurück. Ist der Browser weg, wirft sie Abgebrochen.
        Die Route gibt danach None zurück."""
        h = self._handler
        h.send_response(200)
        h.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Accel-Buffering", "no")
        h._schutz()
        h.end_headers()
        h.connection.settimeout(None)       # lange KI-Antworten: Zeitlimit liegt bei der KI-Anfrage, nicht hier
        weg = [False]

        def senden(obj):
            if weg[0]:
                raise Abgebrochen()
            try:
                h.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                h.wfile.flush()
            except OSError:
                weg[0] = True
                raise Abgebrochen()
        return senden


def tiefe_ok(obj, grenze=MAX_TIEFE):
    stapel = [(obj, 1)]
    while stapel:
        o, t = stapel.pop()
        if t > grenze:
            return False
        if isinstance(o, dict):
            stapel.extend((v, t + 1) for v in o.values())
        elif isinstance(o, list):
            stapel.extend((v, t + 1) for v in o)
    return True


class Server(ThreadingHTTPServer):
    # Unter Windows erlaubt SO_REUSEADDR, einen belegten Port ein zweites Mal zu öffnen. Dann liefen zwei Jarvis
    # auf demselben Port. Deshalb dort aus.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def __init__(self, adresse, app, heimnetz=None, tls=None):
        """heimnetz: geraete.Zugang (Host-Namen des HTTPS-Zugangs), tls: ssl.SSLContext. Beides oder keins."""
        if (heimnetz is None) != (tls is None):
            raise ValueError("Heimnetz-Zugang nur zusammen mit HTTPS")
        self.app = app
        self.heimnetz, self.tls = heimnetz, tls
        if ":" in adresse[0]:
            self.address_family = socket.AF_INET6
        ThreadingHTTPServer.__init__(self, adresse, Handler)

    def get_request(self):
        sock, adresse = ThreadingHTTPServer.get_request(self)
        if self.tls is not None:
            # Den Handschlag erst im eigenen Thread (Handler.setup): Ein Gerät, das sich verbindet und dann schweigt,
            # hält so nicht den ganzen Server auf.
            sock = self.tls.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, adresse

    def handle_error(self, request, client_address):
        pass                         # abgebrochene Handschläge und Verbindungen sind kein Fehler für das Protokoll

    @property
    def port(self):
        return self.server_address[1]


def tls_kontext(zertifikat, schluessel):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(zertifikat, schluessel)
    return ctx


class Handler(BaseHTTPRequestHandler):
    server_version = "Jarvis"
    sys_version = ""                 # verrät keine Python-Version
    timeout = 30                     # träge Verbindungen (Slowloris) werden getrennt
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        pass

    def setup(self):
        if isinstance(self.request, ssl.SSLSocket):
            self.request.settimeout(10)
            self.request.do_handshake()          # Fehler hier landen still in Server.handle_error
        BaseHTTPRequestHandler.setup(self)

    def handle(self):
        try:
            BaseHTTPRequestHandler.handle(self)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, socket.timeout):
            pass                     # Browser hat die Verbindung getrennt: kein Fehler

    # ------------------------------------------------------------------ Antworten
    def _schutz(self):
        for k, v in sicherheit.schutz_kopf(self.path.split("?", 1)[0]):
            self.send_header(k, v)

    def json_senden(self, code, obj, extra=()):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self._schutz()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def fehler_senden(self, code, text, **mehr):
        self.json_senden(code, dict({"ok": False, "fehler": text}, **mehr))

    def umleiten(self, ziel):
        self.send_response(303)
        self.send_header("Location", ziel)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self._schutz()
        self.end_headers()

    # ------------------------------------------------------------------ Methoden
    def do_GET(self):
        self._bearbeiten("GET")

    def do_POST(self):
        self._bearbeiten("POST")

    def do_OPTIONS(self):
        # Keine CORS-Freigabe: Jede Vorabfrage einer fremden Seite scheitert.
        self.fehler_senden(403, "Keine Freigabe für fremde Seiten.")

    def do_HEAD(self):
        self.fehler_senden(405, "Methode nicht erlaubt.")

    do_PUT = do_DELETE = do_PATCH = do_TRACE = do_CONNECT = do_HEAD

    def _bearbeiten(self, methode):
        app = self.server.app
        roh = self.path
        if len(roh) > MAX_PFAD or "\x00" in roh or not roh.startswith("/"):
            return self.fehler_senden(400, "Ungültige Adresse.")
        teile = urllib.parse.urlsplit(roh)
        pfad = teile.path
        api = pfad.startswith("/api/")
        route = app.routen.get((methode, pfad)) if api else None
        schreibend = methode == "POST"
        heimnetz = self.server.heimnetz
        try:
            sicherheit.pruefen(self.client_address[0], self.headers, self.server.port, api, schreibend, heimnetz)
        except sicherheit.Abgewiesen as e:
            self._rest_lesen()
            return self.fehler_senden(e.code, e.grund)
        geraet = None
        if heimnetz is not None:
            # HTTPS-Zugang im Heimnetz: ohne gekoppeltes Gerät nur die Kopplungsseite.
            liste = getattr(app, "geraete", None)
            cookie = geraete_mod.cookie_lesen(self.headers)
            geraet = liste.pruefen(cookie, self.client_address[0]) if (liste and cookie) else None
            if geraet == "gesperrt":
                self._rest_lesen()
                return self.fehler_senden(429, "Zu viele ungültige Anmeldungen von diesem Gerät. Bitte später erneut.")
            oeffentlich = pfad in geraete_mod.OEFFENTLICH
            if geraet is None and not oeffentlich:
                self._rest_lesen()
                if not api and methode == "GET" and (pfad == "/" or pfad.endswith(".html")):
                    return self.umleiten("/koppeln.html")
                return self.fehler_senden(401, "Dieses Gerät ist nicht gekoppelt.", koppeln=True)
            if geraet is not None:
                pg = getattr(app, "plugins", None)
                frei = pg.geraete_routen() if pg and pfad.startswith("/api/plugin/") else ((), ())
                ok, grund = geraete_mod.darf(methode, pfad, geraet["rechte"], *frei)
                if not ok:
                    self._rest_lesen()
                    return self.fehler_senden(403, grund)
        if not api:
            if methode != "GET":
                self._rest_lesen()
                return self.fehler_senden(405, "Methode nicht erlaubt.")
            return self._datei(pfad)
        if route is None:
            andere = any(p == pfad for (_, p) in app.routen)
            self._rest_lesen()                     # erst den Inhalt lesen, sonst trennt Windows manchmal vorzeitig
            return self.fehler_senden(405 if andere else 404, "Unbekannte Schnittstelle: " + pfad[:100])
        daten = {}
        if schreibend:
            grenze = app.grenzen.get((methode, pfad), MAX_KOERPER)
            try:
                daten = self._koerper(grenze)
            except JarvisFehler as e:
                self.fehler_senden(e.code, e.text)          # first the answer: rejected by the length alone
                if e.code == 413:
                    self._verwerfen(2 * grenze)
                return
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(teile.query, max_num_fields=50).items()} \
            if teile.query else {}
        anfrage = Anfrage(methode, pfad, query, daten, self.headers, app, self, geraet=geraet,
                          heimnetz=heimnetz is not None, client_ip=self.client_address[0])
        try:
            if geraet is not None:
                # Not for the settings page: it sends whole groups back and would save the switched-off values.
                pg = getattr(app, "plugins", None)
                aus = pg.geraete_ohne_pc() if pg and pfad != "/api/einstellungen" else None
                with app.einstellungen.einschraenken(geraete_mod.einschraenkung(geraet["rechte"], aus)):
                    ergebnis = route(anfrage)
            else:
                ergebnis = route(anfrage)
        except JarvisFehler as e:
            return self.fehler_senden(e.code, e.text)
        except (Abgebrochen, ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            return
        except Exception:
            protokoll.fehler("Fehler in %s %s\n%s" % (methode, pfad, traceback.format_exc()))
            return self.fehler_senden(500, "Interner Fehler. Details stehen in daten/fehler.log.")
        if ergebnis is None:
            return              # Route hat selbst geantwortet (z. B. Stream)
        code, obj = ergebnis if isinstance(ergebnis, tuple) else (200, ergebnis)
        self.json_senden(code, obj, anfrage.antwort_kopf)

    def _rest_lesen(self):
        """Kleinen Anfrage-Inhalt auch bei Ablehnung lesen. Sonst trennt Windows die Verbindung manchmal, bevor die
        Antwort beim Absender ankommt. Große Inhalte werden nicht gelesen (kein Aufwand für Angreifer)."""
        laenge = (self.headers.get("Content-Length") or "").strip()
        if self.headers.get("Transfer-Encoding"):
            # Länge unbekannt: höchstens 64 KB und 0,3 s lang wegwerfen, was schon unterwegs ist.
            try:
                self.connection.settimeout(0.3)
                gelesen = len(self.rfile.peek(65536)) if hasattr(self.rfile, "peek") else 0
                if gelesen:
                    self.rfile.read(gelesen)
            except (OSError, ValueError):
                pass
        elif laenge.isdigit() and 0 < int(laenge) <= 65536:
            try:
                self.rfile.read(int(laenge))
            except OSError:
                pass

    def _verwerfen(self, hoechstens):
        """After "too large": read and drop what the sender is still pushing, at most `hoechstens` bytes and a few
        seconds. Closing with unread data makes Windows reset the connection, and the answer is lost."""
        laenge = (self.headers.get("Content-Length") or "").strip()
        rest = min(int(laenge), hoechstens) if laenge.isdigit() else 0
        ende = time.monotonic() + 5
        try:
            self.connection.settimeout(1)
            while rest > 0 and time.monotonic() < ende:
                stueck = self.rfile.read1(min(rest, 65536))
                if not stueck:
                    break
                rest -= len(stueck)
        except (OSError, ValueError):
            pass

    def _koerper(self, grenze=MAX_KOERPER):
        if self.headers.get("Transfer-Encoding"):
            self._rest_lesen()
            raise JarvisFehler(411, "Bitte mit Content-Length senden.")
        laenge = self.headers.get("Content-Length")
        if laenge is None or not laenge.strip().isdigit():
            raise JarvisFehler(411, "Content-Length fehlt.")
        n = int(laenge)
        if n > grenze:
            raise JarvisFehler(413, "Anfrage zu groß.")
        roh = self.rfile.read(n) if n else b""
        if len(roh) != n:
            raise JarvisFehler(400, "Anfrage unvollständig.")
        if not roh.strip():
            return {}
        try:
            daten = json.loads(roh.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise JarvisFehler(400, "Ungültiges JSON.")
        if not isinstance(daten, dict):
            raise JarvisFehler(400, "Erwartet wird ein JSON-Objekt.")
        if not tiefe_ok(daten):
            raise JarvisFehler(400, "JSON zu tief verschachtelt.")
        return daten

    # ------------------------------------------------------------------ Dateien
    def _datei(self, pfad):
        if pfad == "/":
            pfad = "/index.html"
        rel = urllib.parse.unquote(pfad).lstrip("/").replace("\\", "/")
        teile = rel.split("/")
        # Keine versteckten Dateien, keine Laufwerksangaben, keine NTFS-Datenströme (datei.html::$DATA)
        if any(not t or t.startswith(".") for t in teile) or ":" in rel or "\x00" in rel:
            return self.fehler_senden(404, "Nicht gefunden.")
        if teile[0] == "plugins":
            # Dateien aktiver Plugins (nur Oberfläche, Vorschau und web/). Prüfung in kern/plugins.py.
            pg = getattr(self.server.app, "plugins", None)
            voll = pg.datei("/".join(teile[1:])) if pg else None
            if not voll:
                return self.fehler_senden(404, "Nicht gefunden.")
        else:
            voll = os.path.join(WEB, *teile)
        endung = os.path.splitext(voll)[1].lower()
        if endung not in DATEITYPEN or not os.path.isfile(voll) or (teile[0] != "plugins" and not innerhalb(WEB, voll)):
            return self.fehler_senden(404, "Nicht gefunden.")
        with open(voll, "rb") as f:
            daten = f.read()
        n = len(daten)
        bereich = re.match(r"^bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if bereich and (bereich.group(1) or bereich.group(2)) and endung in (".mp3", ".wav", ".ogg") and n:
            a_txt, b_txt = bereich.group(1), bereich.group(2)
            if a_txt:
                a, b = int(a_txt), min(int(b_txt) if b_txt else n - 1, n - 1)
            else:
                a, b = max(0, n - int(b_txt)), n - 1
            if a > b or a >= n:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % n)
                self.send_header("Content-Length", "0")
                self._schutz()
                self.end_headers()
                return
            daten = daten[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, n))
        else:
            self.send_response(200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", DATEITYPEN[endung])
        self.send_header("Content-Length", str(len(daten)))
        self.send_header("Cache-Control", "no-cache")
        self._schutz()
        self.end_headers()
        self.wfile.write(daten)
