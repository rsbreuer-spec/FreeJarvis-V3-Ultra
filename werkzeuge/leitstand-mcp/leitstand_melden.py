#!/usr/bin/env python3
# Leitstand-MCP · Copyright (c) 2026 Ralph Breuer · MIT License (see LICENSE next to this file)
"""Sends short status reports ("Meldungen") of a coding tool to a Leitstand on this PC.

Used by leitstand_mcp.py (the MCP server) and on the command line by hooks:

  python leitstand_melden.py hook   --werkzeug claude-code   (Claude Code hooks: event JSON on stdin)
  python leitstand_melden.py codex  '<json>'                 (Codex "notify": event JSON as last argument)
  python leitstand_melden.py melde  --werkzeug opencode --art wartet --text "Freigabe nötig" [--ort DIR]
  python leitstand_melden.py einrichten codex                (asks for the key, stores it for this user)
  python leitstand_melden.py test   --werkzeug codex         (checks key and way; the Leitstand only confirms it)

Only the Python standard library. Reports go only to http://127.0.0.1 / localhost / [::1]. If the Leitstand is not
reachable, the report is buffered in a file and sent with the next successful report. The key never goes into the
buffer, a log or a command line.
"""
import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

VERSION = "0.1.0"
STANDARD_URL = "http://127.0.0.1:5050/api/plugin/leitstand/meldung"
ARTEN = ("start", "fortschritt", "pruefung", "entscheidung", "naechster_schritt", "wartet", "ende",
         "weiter", "runde", "schluss", "test")
LOKAL = ("127.0.0.1", "localhost", "::1")
PUFFER_MAX = 1000                # reports kept while the Leitstand is unreachable
PUFFER_TAGE = 3                  # older buffered reports are dropped
CLAIM_ALT_S = 60                 # a claimed buffer part this old was left behind by a crashed process


# ---------------------------------------------------------------------------------------------------- configuration
def ordner():
    """Where the key file and the buffer live (per user, never inside a project)."""
    eigen = os.environ.get("LEITSTAND_ORDNER")
    if eigen:
        return eigen
    if os.name == "nt" and os.environ.get("APPDATA"):
        return os.path.join(os.environ["APPDATA"], "leitstand-mcp")
    return os.path.join(os.path.expanduser("~"), ".config", "leitstand-mcp")


def _konfig_pfad():
    return os.path.join(ordner(), "konfig.json")


def konfig():
    try:
        with open(_konfig_pfad(), encoding="utf-8-sig") as f:
            k = json.load(f)
        return k if isinstance(k, dict) else {}
    except (OSError, ValueError):
        return {}


def url():
    u = os.environ.get("LEITSTAND_URL") or konfig().get("url") or STANDARD_URL
    teile = urllib.parse.urlsplit(u)
    if teile.scheme != "http" or (teile.hostname or "") not in LOKAL:
        raise ValueError("LEITSTAND_URL muss auf diesen PC zeigen (http://127.0.0.1:…).")
    return u


def schluessel(werkzeug):
    return os.environ.get("LEITSTAND_TOKEN") or (konfig().get("schluessel") or {}).get(werkzeug) or ""


def werkzeug_name(wert=None):
    w = (wert or os.environ.get("LEITSTAND_WERKZEUG") or "").strip().lower()
    return w or "unbekannt"


def schluessel_speichern(werkzeug, wert):
    k = konfig()
    k.setdefault("schluessel", {})[werkzeug] = wert
    os.makedirs(ordner(), exist_ok=True)
    tmp = _konfig_pfad() + ".neu"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(k, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _konfig_pfad())
    return _konfig_pfad()


# ---------------------------------------------------------------------------------------------------- reports
def meldung(art, werkzeug, sitzung, daten=None, projekt="", ort="", quelle="mcp"):
    """One report. `daten` holds the fields of the art (text, frage, optionen …)."""
    if art not in ARTEN:
        raise ValueError("Unbekannte Art: %s" % art)
    return {"v": 1, "id": uuid.uuid4().hex, "zeit": time.time(), "art": art, "werkzeug": werkzeug,
            "sitzung": str(sitzung)[:80], "projekt": projekt or "", "ort": ort or "", "quelle": quelle,
            "daten": daten or {}}


def _post(ziel, token, nachricht, wartezeit):
    body = json.dumps(nachricht, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(ziel, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Jarvis": "1", "X-Leitstand": "1",
        "Authorization": "Bearer " + token, "User-Agent": "leitstand-mcp/" + VERSION})
    # no proxy: the Leitstand is on this PC
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=wartezeit) as r:
            r.read(4096)
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError, ValueError):
        return 0                                    # not reachable


def _nochmal(status):
    """Worth buffering: the Leitstand is off, busy or briefly broken. Not: a wrong key or a rejected report."""
    return status == 0 or status == 429 or status >= 500


def senden(nachricht, wartezeit=3.0):
    """Sends one report. Returns "ok", "gepuffert" or an error text. Never raises for network problems."""
    werkzeug = nachricht.get("werkzeug") or "unbekannt"
    token = schluessel(werkzeug)
    if not token:
        return "Kein Schlüssel für „%s“ (LEITSTAND_TOKEN oder konfig.json, siehe README)." % werkzeug
    ziel = url()
    status = _post(ziel, token, nachricht, wartezeit)
    if 200 <= status < 300:
        nachreichen(werkzeug, token, ziel, wartezeit)
        return "ok"
    if _nochmal(status):
        puffern(nachricht)
        return "gepuffert"
    return {401: "Schlüssel ungültig (im Leitstand neu erzeugen).", 403: "Vom Leitstand abgewiesen.",
            400: "Meldung ungültig.", 413: "Meldung zu groß."}.get(status, "Fehler %d." % status)


# ---------------------------------------------------------------------------------------------------- buffer
def _puffer_pfad():
    return os.path.join(ordner(), "puffer.jsonl")


def puffern(nachricht):
    """Appends one report (without the key). Keeps the newest PUFFER_MAX reports."""
    try:
        os.makedirs(ordner(), exist_ok=True)
        with open(_puffer_pfad(), "a", encoding="utf-8") as f:
            f.write(json.dumps(nachricht, ensure_ascii=False) + "\n")
        if os.path.getsize(_puffer_pfad()) > PUFFER_MAX * 600:
            _kuerzen()
    except OSError:
        pass


def _kuerzen():
    teil = _beanspruchen()
    if teil:
        zeilen = _lesen(teil)
        _zurueck(zeilen[-PUFFER_MAX:])
        _weg(teil)


def _beanspruchen():
    """Moves the buffer aside under a unique name, so two processes never send the same report twice."""
    teil = _puffer_pfad() + "." + uuid.uuid4().hex[:8] + ".claim"
    try:
        os.replace(_puffer_pfad(), teil)
        return teil
    except OSError:
        return None


def _lesen(pfad):
    grenze = time.time() - PUFFER_TAGE * 86400
    zeilen = []
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                try:
                    n = json.loads(z)
                except ValueError:
                    continue
                if isinstance(n, dict) and isinstance(n.get("zeit"), (int, float)) and n["zeit"] >= grenze:
                    zeilen.append(n)
    except OSError:
        pass
    return zeilen


def _zurueck(zeilen):
    for n in zeilen:
        puffern(n)


def _weg(pfad):
    try:
        os.remove(pfad)
    except OSError:
        pass


def nachreichen(werkzeug, token, ziel, wartezeit=3.0):
    """Sends this tool's buffered reports (others need their own key and stay). Stops at the first failure."""
    try:
        alt = [os.path.join(ordner(), n) for n in os.listdir(ordner()) if n.endswith(".claim")
               and time.time() - os.path.getmtime(os.path.join(ordner(), n)) > CLAIM_ALT_S]
    except OSError:
        return 0
    teile = [t for t in [_beanspruchen()] + alt if t and os.path.exists(t)]
    gesendet, rest, haengt = 0, [], False
    for teil in teile:
        for n in _lesen(teil):
            if n.get("werkzeug") != werkzeug or haengt:     # other tools' reports, or ours after a failure: keep
                rest.append(n)
                continue
            status = _post(ziel, token, n, wartezeit)
            if 200 <= status < 300:
                gesendet += 1
            elif _nochmal(status):
                rest.append(n)
                haengt = True                                # keep the order: the rest waits for the next time
            # rejected for good (wrong key, invalid): dropped
        _weg(teil)
    _zurueck(rest)
    return gesendet


# ---------------------------------------------------------------------------------------------------- hooks
def _projekt(ort):
    return os.path.basename(os.path.normpath(ort)) if ort else ""


def _kurz(text, n=200):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def claude_hook(ereignis, werkzeug):
    """Hook input (JSON on stdin) -> report, or None for events that are not reported. Understands Claude Code,
    Gemini CLI (same field names, AfterAgent/BeforeAgent) and Antigravity (camelCase fields).
    The prompt text, the model's answer and the transcript are never read."""
    name = ereignis.get("hook_event_name") or ereignis.get("hookEventName") or ""
    ort = ereignis.get("cwd") or os.getcwd()
    sitzung = ereignis.get("session_id") or ereignis.get("conversationId") or "ohne"
    if name == "SessionStart":
        art, daten = "start", {"quelle": _kurz(ereignis.get("source"), 20)}
    elif name in ("UserPromptSubmit", "BeforeAgent"):
        art, daten = "weiter", {}
    elif name in ("Notification", "PermissionRequest"):
        grund = ereignis.get("message") or ("Freigabe für %s nötig." % _kurz(ereignis.get("tool_name"), 40)
                                            if ereignis.get("tool_name") else "Wartet auf dich.")
        art, daten = "wartet", {"grund": _kurz(grund)}
    elif name in ("Stop", "AfterAgent"):
        art, daten = "runde", {}
    elif name == "SessionEnd":
        art, daten = "schluss", {"grund": _kurz(ereignis.get("reason"), 40)}
    else:
        return None
    return meldung(art, werkzeug, sitzung, daten, _projekt(ort), ort, quelle="hook")


def codex_notify(ereignis, werkzeug):
    """Codex `notify` (JSON as last argument). Only the end of a turn is reported, without the model's text."""
    if ereignis.get("type") != "agent-turn-complete":
        return None
    ort = ereignis.get("cwd") or os.getcwd()
    sitzung = ereignis.get("thread-id") or ereignis.get("turn-id") or "ohne"
    return meldung("runde", werkzeug, sitzung, {}, _projekt(ort), ort, quelle="hook")


def _testmeldung_weg(ident):
    teil = _beanspruchen()
    if teil:
        _zurueck([n for n in _lesen(teil) if n.get("id") != ident])
        _weg(teil)


def _json_lesen(text):
    try:
        e = json.loads(text or "{}")
        return e if isinstance(e, dict) else {}
    except ValueError:
        return {}


def main(argv=None):
    p = argparse.ArgumentParser(prog="leitstand_melden", description="Meldungen an den Leitstand schicken.")
    sub = p.add_subparsers(dest="befehl", required=True)
    h = sub.add_parser("hook", help="Claude Code: Ereignis-JSON auf stdin")
    h.add_argument("--werkzeug", default=None)
    c = sub.add_parser("codex", help="Codex notify: Ereignis-JSON als letztes Argument")
    c.add_argument("--werkzeug", default="codex")
    c.add_argument("json", nargs="?", default="{}")
    m = sub.add_parser("melde", help="eine Meldung von Hand")
    m.add_argument("--werkzeug", default=None)
    m.add_argument("--art", required=True, choices=[x for x in ARTEN if x != "test"])
    m.add_argument("--text", default="")
    m.add_argument("--sitzung", default=None)
    m.add_argument("--ort", default=None)
    m.add_argument("--projekt", default="")
    e = sub.add_parser("einrichten", help="Schlüssel für ein Werkzeug speichern (fragt danach)")
    e.add_argument("werkzeug")
    t = sub.add_parser("test", help="Schlüssel und Weg prüfen (der Leitstand bestätigt nur, zeigt nichts an)")
    t.add_argument("--werkzeug", default=None)
    a = p.parse_args(argv)

    if a.befehl == "einrichten":
        wert = getpass.getpass("Schlüssel für %s (wird nicht angezeigt): " % a.werkzeug).strip()
        if not wert:
            print("Abgebrochen.")
            return 1
        print("Gespeichert in", schluessel_speichern(a.werkzeug.strip().lower(), wert))
        return 0
    if a.befehl == "hook":
        n = claude_hook(_json_lesen(sys.stdin.read()), werkzeug_name(a.werkzeug or "claude-code"))
        wartezeit = 2.0
    elif a.befehl == "codex":
        n = codex_notify(_json_lesen(a.json), werkzeug_name(a.werkzeug))
        wartezeit = 2.0
    elif a.befehl == "melde":
        ort = a.ort or os.getcwd()
        feld = {"start": "aufgabe", "wartet": "grund", "ende": "zusammenfassung", "schluss": "grund"}.get(a.art, "text")
        n = meldung(a.art, werkzeug_name(a.werkzeug), a.sitzung or "cli-" + _projekt(ort),
                    {feld: _kurz(a.text, 400)} if a.text else {}, a.projekt or _projekt(ort), ort, quelle="cli")
        wartezeit = 3.0
    else:
        w = werkzeug_name(a.werkzeug)
        n = meldung("test", w, "pruefung", {}, "", "", quelle="cli")
        ergebnis = senden(n)
        if ergebnis == "gepuffert":                  # a test is not worth sending later
            _testmeldung_weg(n["id"])
            ergebnis = "Leitstand nicht erreichbar (läuft Jarvis? Plugin an?)."
        print(ergebnis)
        return 0 if ergebnis == "ok" else 1
    if n is not None:
        try:
            senden(n, wartezeit)
        except ValueError as fehler:
            print(fehler, file=sys.stderr)
    return 0                                     # a hook never blocks the tool


if __name__ == "__main__":
    sys.exit(main())
