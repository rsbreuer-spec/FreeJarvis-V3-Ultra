#!/usr/bin/env python3
# Leitstand-MCP · Copyright (c) 2026 Ralph Breuer · MIT License (see LICENSE next to this file)
"""MCP server (stdio, JSON-RPC 2.0, one JSON object per line) with seven tools a coding agent uses to tell the
Leitstand what it is doing. Reports only: the Leitstand never sends anything back to the agent.

Start: python leitstand_mcp.py      Environment: LEITSTAND_WERKZEUG (e.g. claude-code), optional LEITSTAND_PROJEKT,
LEITSTAND_URL, LEITSTAND_TOKEN (better: the key file, see README). CLAUDE_CODE_SESSION_ID (set by Claude Code) becomes
the session of the reports. Only the Python standard library.
"""
import importlib.util
import json
import os
import sys
import threading
import uuid

_HIER = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("leitstand_melden", os.path.join(_HIER, "leitstand_melden.py"))
melden = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(melden)

PROTOKOLLE = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
HINWEIS = ("Leitstand: Melde Ralph kurz, was du tust. Zu Beginn einer Aufgabe melde_start, bei wichtigen Zwischenständen "
           "melde_fortschritt, nach Tests/Review/Build melde_pruefung, wenn Ralph etwas entscheiden muss "
           "melde_entscheidung, wenn du auf ihn wartest melde_wartet, geplante nächste Schritte melde_naechster_schritt, "
           "am Ende melde_ende. Ein bis zwei Sätze, Deutsch. Niemals Code, Dateiinhalte, Schlüssel, Passwörter oder "
           "persönliche Daten in eine Meldung schreiben. Die Meldungen ändern nichts und kommen nicht zurück.")

_T = {"type": "string"}
WERKZEUGE = [
    ("melde_start", "Neue Aufgabe beginnt: Projekt, Aufgabe in einem Satz, Werkzeug/Modell.", "start",
     {"projekt": dict(_T, description="Projektname, z. B. der Ordnername"),
      "aufgabe": dict(_T, description="Was du vorhast, ein Satz"),
      "werkzeug": dict(_T, description="Optional: Werkzeug oder Modell, z. B. Claude Code (Opus)")}, ["aufgabe"]),
    ("melde_fortschritt", "Kurzer Zwischenstand (ein Satz).", "fortschritt",
     {"text": dict(_T, description="Zwischenstand")}, ["text"]),
    ("melde_pruefung", "Ergebnis einer Prüfung: Tests, Review, Build, Lint, Typen …", "pruefung",
     {"art": dict(_T, description="Art der Prüfung, z. B. Tests, Review, Build"),
      "ergebnis": dict(_T, enum=["bestanden", "fehlgeschlagen", "hinweise"]),
      "details": dict(_T, description="Kurz: z. B. 812 grün, 2 rot in test_x")}, ["art", "ergebnis"]),
    ("melde_entscheidung", "Ralph muss etwas entscheiden. Frage und Wahlmöglichkeiten.", "entscheidung",
     {"frage": dict(_T, description="Die Frage, ein Satz"),
      "optionen": {"type": "array", "items": _T, "maxItems": 6, "description": "Wahlmöglichkeiten, kurz"}}, ["frage"]),
    ("melde_naechster_schritt", "Geplanter nächster Schritt.", "naechster_schritt",
     {"text": dict(_T, description="Nächster Schritt")}, ["text"]),
    ("melde_ende", "Aufgabe beendet, mit Zusammenfassung in ein bis drei Sätzen.", "ende",
     {"zusammenfassung": _T, "status": dict(_T, enum=["fertig", "fehler"], description="Standard: fertig")},
     ["zusammenfassung"]),
    ("melde_wartet", "Du wartest auf Ralph (Freigabe, Antwort, Zugang …).", "wartet",
     {"grund": dict(_T, description="Worauf du wartest")}, ["grund"]),
]
NACH_NAME = {w[0]: w for w in WERKZEUGE}


class Sitzung(object):
    def __init__(self):
        self.werkzeug = melden.werkzeug_name()
        # Claude Code gives its MCP servers the session id: then MCP and hook reports land in the same session
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        gueltig = 0 < len(sid) <= 80 and all(c.isalnum() or c in "._:-" for c in sid)
        self.sitzung = sid if gueltig else "mcp-" + uuid.uuid4().hex[:12]
        self.ort = os.getcwd()
        self.projekt = os.environ.get("LEITSTAND_PROJEKT") or melden._projekt(self.ort)

    def rufen(self, name, args):
        w = NACH_NAME.get(name)
        if not w:
            raise KeyError(name)
        _, _, art, felder, pflicht = w
        if not isinstance(args, dict):
            args = {}
        daten = {}
        for k, schema in felder.items():
            v = args.get(k)
            if v is None:
                continue
            if schema.get("type") == "array":
                if not isinstance(v, list):
                    return False, "%s muss eine Liste sein." % k
                daten[k] = [melden._kurz(x, 80) for x in v[:6] if isinstance(x, (str, int, float))]
            else:
                if not isinstance(v, (str, int, float)):
                    return False, "%s muss Text sein." % k
                v = melden._kurz(v, 600)
                if "enum" in schema and v not in schema["enum"]:
                    return False, "%s muss eins von %s sein." % (k, ", ".join(schema["enum"]))
                daten[k] = v
        fehlt = [k for k in pflicht if not daten.get(k)]
        if fehlt:
            return False, "Es fehlt: %s." % ", ".join(fehlt)
        if art == "start" and daten.get("projekt"):
            self.projekt = melden._kurz(daten.pop("projekt"), 60)
        n = melden.meldung(art, self.werkzeug, self.sitzung, daten, self.projekt, self.ort, quelle="mcp")
        try:
            ergebnis = melden.senden(n)
        except ValueError as e:
            return False, str(e)
        if ergebnis == "ok":
            return True, "Gemeldet."
        if ergebnis == "gepuffert":
            return True, "Leitstand gerade nicht erreichbar, Meldung gepuffert (wird nachgereicht)."
        return False, "Nicht gemeldet: " + ergebnis


def antwort(ident, ergebnis=None, fehler=None):
    a = {"jsonrpc": "2.0", "id": ident}
    if fehler is not None:
        a["error"] = fehler
    else:
        a["result"] = ergebnis
    return a


def bearbeiten(s, nachricht):
    """One JSON-RPC message -> answer (dict) or None for notifications."""
    if not isinstance(nachricht, dict) or nachricht.get("jsonrpc") != "2.0":
        return antwort(None, fehler={"code": -32600, "message": "Invalid Request"})
    methode, ident, p = nachricht.get("method"), nachricht.get("id"), nachricht.get("params") or {}
    if ident is None:                                   # notification (initialized, cancelled …): no answer
        return None
    if methode == "initialize":
        gewuenscht = p.get("protocolVersion") if isinstance(p, dict) else None
        return antwort(ident, {"protocolVersion": gewuenscht if gewuenscht in PROTOKOLLE else PROTOKOLLE[0],
                               "capabilities": {"tools": {"listChanged": False}},
                               "serverInfo": {"name": "leitstand", "version": melden.VERSION},
                               "instructions": HINWEIS})
    if methode == "ping":
        return antwort(ident, {})
    if methode == "tools/list":
        return antwort(ident, {"tools": [
            {"name": n, "description": b, "annotations": {"readOnlyHint": False, "destructiveHint": False,
                                                          "openWorldHint": False},
             "inputSchema": {"type": "object", "properties": f, "required": r, "additionalProperties": False}}
            for n, b, _, f, r in WERKZEUGE]})
    if methode == "tools/call":
        name = p.get("name") if isinstance(p, dict) else None
        if name not in NACH_NAME:
            return antwort(ident, fehler={"code": -32602, "message": "Unknown tool: %s" % str(name)[:40]})
        ok, text = s.rufen(name, p.get("arguments"))
        return antwort(ident, {"content": [{"type": "text", "text": text}], "isError": not ok})
    if methode in ("resources/list", "prompts/list"):
        return antwort(ident, {methode.split("/")[0]: []})
    return antwort(ident, fehler={"code": -32601, "message": "Method not found"})


def main():
    s = Sitzung()
    ein = sys.stdin.buffer
    aus = sys.stdout.buffer
    sperre = threading.Lock()

    def schreiben(obj):
        with sperre:
            aus.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            aus.flush()

    # buffered reports of this tool go out right away if the Leitstand is back
    def nachreichen():
        try:
            token = melden.schluessel(s.werkzeug)
            if token:
                melden.nachreichen(s.werkzeug, token, melden.url())
        except Exception:
            pass
    threading.Thread(target=nachreichen, daemon=True).start()

    for zeile in ein:
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            nachricht = json.loads(zeile.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            schreiben(antwort(None, fehler={"code": -32700, "message": "Parse error"}))
            continue
        try:
            a = bearbeiten(s, nachricht)
        except Exception as e:                          # one broken call must not end the server
            print("leitstand-mcp: %s" % type(e).__name__, file=sys.stderr)
            a = antwort(nachricht.get("id") if isinstance(nachricht, dict) else None,
                        fehler={"code": -32603, "message": "Internal error"})
        if a is not None:
            schreiben(a)


if __name__ == "__main__":
    main()
