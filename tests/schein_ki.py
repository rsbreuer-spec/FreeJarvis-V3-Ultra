# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Schein-KI-Server für Tests: ahmt Ollama, OpenAI-kompatibel und Claude nach und schreibt jede Anfrage mit.
So lässt sich prüfen, was Jarvis wohin schickt – ohne echte KI und ohne Kosten."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


# kleinstes gueltiges PNG (1x1 Pixel)
PNG = __import__("base64").b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4DwABAQEABRjYTgAAAABJRU5ErkJggg==")


class ScheinKI(object):
    def __init__(self):
        self.anfragen = []
        self.antwort = "Hallo Welt"
        self.antworten = {}              # eigene Antwort je Pfad, z. B. {"/v1/messages": "..."}
        self.folge = {}                  # Antworten der Reihe nach je Pfad, z. B. {"/api/chat": ["Schritt 1", "Schritt 2"]}
        # Natives Tool-Calling: Einträge in folge als {"werkzeug": name, "args": {...}, "text": "..."}
        self.ohne_tools = False          # True: Modell kann kein Tool-Calling (HTTP 400)
        self.bild = PNG                  # was der Bilddienst liefert
        self.dateien = {}                # beliebige GET-Antworten: {"/pfad": (content_type, bytes)}
        self.suchtreffer = [{"title": "Jarvis News", "url": "https://beispiel.de/a", "content": "Neues von Jarvis."}]
        self.ablehnen = {}               # {"/pfad": (HTTP status, body)}: this path refuses every POST
        self.sperre = threading.Lock()
        schein = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _merken(self, body=None):
                with schein.sperre:
                    schein.anfragen.append({"pfad": self.path, "kopf": dict(self.headers), "body": body})

            def _json(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _nativ(self, eintrag):
                if schein.ohne_tools:
                    b = json.dumps({"error": "model does not support tools"}).encode()
                    self.send_response(400)
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if isinstance(eintrag, dict):
                    text, name, args = eintrag.get("text", ""), eintrag["werkzeug"], eintrag.get("args", {})
                else:
                    text, name, args = str(eintrag), None, {}
                if self.path == "/api/chat":
                    m = {"role": "assistant", "content": text}
                    if name:
                        m["tool_calls"] = [{"function": {"name": name, "arguments": args}}]
                    return self._json({"message": m, "done": True, "prompt_eval_count": 11, "eval_count": 7})
                if self.path == "/v1/messages":
                    inhalt = [{"type": "text", "text": text}] if text else []
                    if name:
                        inhalt.append({"type": "tool_use", "id": "tu_%d" % len(schein.anfragen), "name": name, "input": args})
                    return self._json({"content": inhalt, "usage": {"input_tokens": 100, "output_tokens": 20}})
                m = {"role": "assistant", "content": text or None}
                if name:
                    m["tool_calls"] = [{"id": "c_%d" % len(schein.anfragen), "type": "function",
                                        "function": {"name": name, "arguments": json.dumps(args)}}]
                return self._json({"choices": [{"message": m}], "usage": {"prompt_tokens": 9, "completion_tokens": 4}})

            def do_GET(self):
                self._merken()
                if self.path in schein.dateien:
                    art, b = schein.dateien[self.path]
                    self.send_response(200)
                    self.send_header("Content-Type", art)
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if self.path == "/api/ps":
                    return self._json({"models": [{"name": "lokal:1b", "size": 2000000000, "size_vram": 0}]})
                if self.path == "/api/tags":
                    return self._json({"models": [{"name": "lokal:1b"}, {"name": "nomic-embed"}]})
                if self.path.startswith("/geo"):
                    return self._json({"results": [{"latitude": 52.5, "longitude": 13.4, "name": "Berlin"}]})
                if self.path.startswith("/wetter"):
                    return self._json({"current": {"temperature_2m": 7.4, "apparent_temperature": 4.1, "weather_code": 3,
                                                   "wind_speed_10m": 12, "is_day": 1},
                                       "daily": {"temperature_2m_max": [9], "temperature_2m_min": [2],
                                                 "precipitation_probability_max": [40]}})
                if self.path.startswith("/search?"):
                    return self._json({"results": schein.suchtreffer})
                if self.path == "/api/states":
                    return self._json([
                        {"entity_id": "light.wohnzimmer", "state": "off", "attributes": {"friendly_name": "Wohnzimmerlicht"}},
                        {"entity_id": "lock.haustuer", "state": "locked", "attributes": {"friendly_name": "Haustür"}},
                        {"entity_id": "scene.kino", "state": "scening", "attributes": {"friendly_name": "Kinoabend"}}])
                if self.path.startswith("/gem/models"):          # Gemini (OpenAI-kompatibel)
                    return self._json({"data": [{"id": "models/gemini-2.5-flash"}, {"id": "models/text-embedding-004"},
                                                {"id": "models/imagen-4"}]})
                if self.path.startswith("/v1/models"):
                    return self._json({"data": [{"id": "claude-sonnet-5-5"}, {"id": "gpt-test"}]})
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                self._merken(body)
                if self.path in schein.ablehnen:
                    status, b = schein.ablehnen[self.path]
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if self.path == "/v1/images/generations":
                    import base64
                    return self._json({"data": [{"b64_json": base64.b64encode(schein.bild).decode()}]})
                if self.path == "/api/generate":                # Ollama: Modell vorwärmen
                    return self._json({"done": True, "done_reason": "load"})
                if self.path.startswith("/api/services/") or self.path == "/hook":
                    return self._json([])
                if self.path.startswith("/v1/text-to-speech/"):
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.end_headers()
                    self.wfile.write(b"ID3-SCHEIN-MP3")
                    return
                if isinstance(body, dict) and body.get("tools") and schein.ohne_tools:
                    return self._nativ(None)                  # abgelehnt, ohne eine Antwort zu verbrauchen
                with schein.sperre:
                    liste = schein.folge.get(self.path)
                    text = liste.pop(0) if liste else schein.antworten.get(self.path, schein.antwort)
                if isinstance(body, dict) and body.get("tools"):
                    return self._nativ(text)
                if self.path == "/api/chat" and isinstance(body, dict) and body.get("stream") is False:
                    return self._json({"message": {"role": "assistant", "content": text}, "done": True,
                                       "prompt_eval_count": 11, "eval_count": 7})
                if self.path == "/v1/messages" and isinstance(body, dict) and not body.get("stream"):
                    return self._json({"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 100, "output_tokens": 20}})
                self.send_response(200)
                self.end_headers()
                stuecke = [text[:5], text[5:]]
                if self.path == "/api/chat":                  # Ollama
                    for s in stuecke:
                        self.wfile.write((json.dumps({"message": {"content": s}}) + "\n").encode())
                    self.wfile.write((json.dumps({"done": True, "prompt_eval_count": 11, "eval_count": 7,
                                                  "eval_duration": 700000000, "load_duration": 1000000}) + "\n").encode())
                elif self.path == "/v1/messages":             # Claude
                    ev = [{"type": "message_start", "message": {"usage": {"input_tokens": 100, "output_tokens": 1}}},
                          {"type": "content_block_start", "content_block": {"type": "text"}}]
                    ev += [{"type": "content_block_delta", "delta": {"type": "text_delta", "text": s}} for s in stuecke]
                    ev += [{"type": "message_delta", "usage": {"output_tokens": 20}}]
                    for e in ev:
                        self.wfile.write(("event: x\ndata: " + json.dumps(e) + "\n\n").encode())
                elif self.path in ("/v1/chat/completions", "/gem/chat/completions"):     # OpenAI-kompatibel, Gemini
                    for s in stuecke:
                        self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": s}}]}) + "\n\n").encode())
                    self.wfile.write(("data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4}})
                                      + "\n\ndata: [DONE]\n\n").encode())

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stopp(self):
        self.srv.shutdown()
        self.srv.server_close()

    def leeren(self):
        with self.sperre:
            self.anfragen = []

    def an(self, pfad):
        with self.sperre:
            return [a for a in self.anfragen if a["pfad"] == pfad]
