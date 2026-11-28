# Claude Code plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Lets Jarvis (chat, missions, Gemini Live) see your projects and ask Claude Code about them.

Tools:
  projekte_liste       project folders with open task counts and last activity          read only
  projekt_stand        open tasks (TASKS.md), README start, recent commits, uncommitted   read only, foreign text
  claude_code_fragen   runs the official Claude Code CLI headless (claude -p) in plan       sends to Anthropic,
                       mode inside the project folder: it may read, never edit             foreign text

Claude Code runs on your own Claude subscription/login (run `claude` once and /login).
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern.einstellungen import Option

NAME = "claudecode"
TITEL = "Claude Code & Projekte"
G = "claudecode"
OPTIONEN = [
    Option("claudecode_ordner", "text", "", G, "Projektordner",
           "Ordner, in denen deine Projekte liegen, einer pro Zeile. Jeder Unterordner gilt als Projekt.",
           max_laenge=2000),
    Option("claudecode_pfad", "text", "", G, "Claude-Code-Programm",
           "Voller Pfad zu claude.exe. Leer = automatisch suchen.", max_laenge=400),
    Option("claudecode_minuten", "int", 5, G, "Höchstdauer je Claude-Code-Frage (Minuten)", minimum=1, maximum=30),
    Option("claudecode_an", "bool", True, G, "Claude Code fragen erlauben",
           "Aus: Jarvis liest nur Projektstände, ruft aber Claude Code nicht auf."),
]

MAX_TEXT = 6000
OFFEN = re.compile(r"^\s*[-*]\s*\[ \]\s*(.+)$")
ERLEDIGT = re.compile(r"^\s*[-*]\s*\[[xX]\]\s*")
_sitzungen = {}            # project path -> last Claude Code session id (for follow-up questions)
_sperre = threading.Lock()


def _wurzeln(s):
    return [os.path.realpath(z.strip()) for z in (s.get("claudecode_ordner") or "").splitlines()
            if z.strip() and os.path.isdir(z.strip())]


def _projekte(s):
    out = {}
    for w in _wurzeln(s):
        for n in sorted(os.listdir(w)):
            p = os.path.join(w, n)
            if os.path.isdir(p) and not n.startswith((".", "_")) and not n.endswith("-wt"):
                out.setdefault(n, p)
    return out


def _finden(s, name):
    alle = _projekte(s)
    name = (name or "").strip().lower()
    if not name:
        raise WerkzeugFehler("Welches Projekt? Verfügbar: " + ", ".join(alle)[:800])
    genau = [n for n in alle if n.lower() == name]
    teil = genau or [n for n in alle if name in n.lower()] or \
        [n for n in alle if all(t in n.lower() for t in name.split())]
    if len(teil) == 1:
        return teil[0], alle[teil[0]]
    if not teil:
        raise WerkzeugFehler("Kein Projekt '%s'. Verfügbar: %s" % (name[:60], ", ".join(alle)[:800]))
    raise WerkzeugFehler("Mehrdeutig: %s. Bitte genauer." % ", ".join(teil))


def _lesen(pfad, grenze=200_000):
    try:
        with open(pfad, "rb") as f:
            return f.read(grenze).decode("utf-8", "replace")
    except OSError:
        return ""


def _aufgaben(p):
    t = _lesen(os.path.join(p, "TASKS.md"))
    offen = [m.group(1).strip() for z in t.splitlines() for m in [OFFEN.match(z)] if m]
    fertig = sum(1 for z in t.splitlines() if ERLEDIGT.match(z))
    stand = next((z.strip() for z in t.splitlines() if z.strip().lower().startswith("stand")), "")
    return offen, fertig, stand, bool(t)


def _git(p, *args):
    if not os.path.isdir(os.path.join(p, ".git")):
        return ""
    try:
        r = subprocess.run(["git", "-C", p] + list(args), capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _zuletzt(p):
    try:
        t = max(os.path.getmtime(os.path.join(p, n)) for n in os.listdir(p) if not n.startswith("."))
        return time.strftime("%d.%m.%Y", time.localtime(t))
    except (OSError, ValueError):
        return "?"


def projekte_liste(ktx, a):
    alle = _projekte(ktx.s)
    if not alle:
        return "Keine Projektordner eingestellt (Einstellungen → Claude Code & Projekte → Projektordner)."
    zeilen = []
    for n, p in alle.items():
        offen, fertig, _, hat = _aufgaben(p)
        zeilen.append("- %s: %s, zuletzt geändert %s" % (
            n, ("%d offen, %d erledigt" % (len(offen), fertig)) if hat else "keine TASKS.md", _zuletzt(p)))
    return "Projekte (%d):\n%s" % (len(zeilen), "\n".join(zeilen))


def projekt_stand(ktx, a):
    name, p = _finden(ktx.s, a.get("projekt"))
    offen, fertig, stand, hat = _aufgaben(p)
    teile = ["Projekt %s (%s)" % (name, p)]
    if hat:
        teile.append("%s\nOffene Aufgaben (%d, erledigt %d):\n%s" % (
            stand or "TASKS.md", len(offen), fertig, "\n".join("- " + x for x in offen[:25]) or "- keine"))
    else:
        teile.append("Keine TASKS.md vorhanden.")
    log = _git(p, "log", "-5", "--date=short", "--format=%ad %s")
    if log:
        geaendert = [z for z in _git(p, "status", "--porcelain").splitlines() if z.strip()]
        teile.append("Git, letzte Commits:\n%s\nNicht committete Dateien: %d" % (log, len(geaendert)))
    readme = _lesen(os.path.join(p, "README.md"), 3000).strip()
    if readme:
        teile.append("README (Anfang):\n" + readme[:1200])
    return "\n\n".join(teile)[:MAX_TEXT]


def claude_programm(s):
    eigen = (s.get("claudecode_pfad") or "").strip()
    if eigen:
        return eigen if os.path.isfile(eigen) and os.path.basename(eigen).lower() in ("claude", "claude.exe") else ""
    gefunden = shutil.which("claude")
    if gefunden:
        return gefunden
    for muster in (os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe"),
                   os.path.join(os.environ.get("LOCALAPPDATA", ""), "Claude-Data", "*", "claude-code", "*", "*", "claude.exe")):
        treffer = sorted(glob.glob(muster), key=os.path.getmtime)
        if treffer:
            return treffer[-1]
    return ""


def ausfuehren(befehl, ordner, sekunden):
    """Runs Claude Code. Returns (returncode, stdout). Separate function so tests can replace it."""
    r = subprocess.run(befehl, cwd=ordner, capture_output=True, timeout=sekunden, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, r.stdout.decode("utf-8", "replace")


def claude_code_fragen(ktx, a):
    s = ktx.s
    name, p = _finden(s, a.get("projekt"))
    frage = (a.get("frage") or "").strip()
    prog = claude_programm(s)
    if not prog:
        return "NICHT AUSGEFÜHRT: Claude Code nicht gefunden. Pfad unter Einstellungen → Claude Code & Projekte eintragen."
    befehl = [prog, "-p", frage[:8000], "--output-format", "json", "--permission-mode", "plan", "--max-turns", "25"]
    weiter = str(a.get("weiter") or "").lower() in ("ja", "true", "1", "yes")
    with _sperre:
        alt = _sitzungen.get(p)
    if weiter and alt:
        befehl += ["--resume", alt]
    try:
        code, out = ausfuehren(befehl, p, int(s.get("claudecode_minuten") or 5) * 60)
    except subprocess.TimeoutExpired:
        return "FEHLER: Claude Code hat länger als %s Minuten gebraucht und wurde abgebrochen." % s.get("claudecode_minuten")
    except OSError as e:
        return "FEHLER: Claude Code ließ sich nicht starten (%s)." % type(e).__name__
    try:
        j = json.loads(out.strip().splitlines()[-1] if out.strip() else "{}")
    except ValueError:
        j = {}
    ergebnis = str(j.get("result") or "").strip()
    if j.get("is_error") or code != 0 and not ergebnis:
        if "not logged in" in ergebnis.lower() or "/login" in ergebnis.lower():
            return "NICHT AUSGEFÜHRT: Claude Code ist nicht angemeldet. Einmal im Terminal `claude` starten und /login."
        return "FEHLER: Claude Code meldet: %s" % (ergebnis or out.strip()[-300:] or "keine Ausgabe")[:400]
    if j.get("session_id"):
        with _sperre:
            _sitzungen[p] = j["session_id"]
    return ("Claude Code zu %s (Plan-Modus, nichts geändert):\n%s" % (name, ergebnis or "(leer)"))[:MAX_TEXT]


def einrichten(app):
    def verfuegbar_cc(k):
        return bool(k.s.get("claudecode_an")) and not k.s.get("strikt_lokal") and bool(_wurzeln(k.s))

    werkzeuge = [
        Werkzeug("projekte_liste", "Listet Ralphs Projekte mit Zahl offener Aufgaben und letzter Änderung.", {},
                 projekte_liste, "lesen", verfuegbar=lambda k: bool(_wurzeln(k.s))),
        Werkzeug("projekt_stand", "Stand eines Projekts: offene Aufgaben aus TASKS.md, letzte Git-Commits, README.",
                 {"projekt": "Name oder Teil des Projektnamens"}, projekt_stand, "lesen", pflicht=("projekt",),
                 fremd=True, verfuegbar=lambda k: bool(_wurzeln(k.s))),
        Werkzeug("claude_code_fragen",
                 "Fragt Claude Code im Projektordner (Plan-Modus: liest Code und Dateien, ändert nichts). Für "
                 "Brainstorming, Pläne, Code-Fragen, nächste Schritte. Dauert oft eine Minute. weiter=ja setzt das "
                 "letzte Gespräch zu diesem Projekt fort.",
                 {"projekt": "Name oder Teil des Projektnamens", "frage": "die Frage oder der Planungsauftrag",
                  "weiter": "ja = an das letzte Claude-Code-Gespräch zu diesem Projekt anknüpfen"},
                 claude_code_fragen, "aussen", pflicht=("projekt", "frage"), fremd=True, verfuegbar=verfuegbar_cc),
    ]
    for w in werkzeuge:
        if w.name not in REGISTER:
            registrieren(w)
