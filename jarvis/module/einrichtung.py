# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul einrichtung: the step-by-step setup assistant (web/einrichtung.html).

Part of the core, not a plugin, because switching on plugins is one of its steps. It only READS the real state (to tick
steps that are already done) and stores the user's progress in daten/einrichtung.json. Everything that changes Jarvis
goes through the existing routes: settings through /api/einstellungen, plugins through /api/plugins/schalten, faces
through /api/gesicht/anlernen, the voice profile through /api/stimmprofil. So no security check exists twice or gets
bypassed.

Paired phones get a reduced state (no paths, project names or plugin details) and cannot change the progress.
"""
import datetime
import os
import re
import secrets
import shutil
import threading
import urllib.error

from jarvis.kern import dateien, netz, protokoll
from jarvis.kern.http import JarvisFehler
from jarvis.kern.pfade import WURZEL

NAME = "einrichtung"
TITEL = "Einrichtung"
OPTIONEN = []

SCHRITTE = ("jarvis", "plugins", "kischalter", "schluessel", "projekte", "stimme", "live", "weckwort", "kosten",
            "kamera", "handy", "abschluss")
HANDY_SCHRITTE = ("jarvis", "stimme", "live", "handy", "abschluss")
MANUELL = ("stimme", "live")            # the server cannot see whether these worked, so the user confirms them
PLUGINS = ("geminilive", "claudecode", "lokalki", "anwesenheit")
GEMERKT = ("erledigt", "uebersprungen")
KONFIG = os.path.join(WURZEL, "dienst", "jarvis-config.ps1")
# suggested project folders; only those that exist are offered
PROJEKT_ORDNER = (os.path.join(os.path.expanduser("~"), "ClaudeCowork", "projects"),
                  r"E:\Claude Code\Eigene Projekte", r"E:\Claude Code\Kunden")
KONFIG_ZEILE = re.compile(r"^\s*(Bonsai[A-Za-z]+)\s*=\s*(?:'([^'\r\n]*)'|(\d+))", re.M)


def konfig_lesen(pfad=None):
    """The Bonsai values of dienst/jarvis-config.ps1 (single-quoted text or numbers). The script is never run."""
    try:
        with open(pfad or KONFIG, encoding="utf-8-sig") as f:
            text = f.read(100_000)
    except (OSError, UnicodeDecodeError):
        return {}
    return {name: wert or zahl for name, wert, zahl in KONFIG_ZEILE.findall(text)}


def programm_ok(pfad):
    return bool(pfad) and os.path.isfile(pfad) and os.path.basename(pfad).lower() in ("llama-server", "llama-server.exe")


def modell_ok(pfad):
    return bool(pfad) and pfad.lower().endswith(".gguf") and os.path.isfile(pfad)


def vorschlag_ki(konfig):
    """Paths to prefill for the plugin KI-Schalter: only files that really exist."""
    prog, modell = konfig.get("BonsaiProgramm", ""), konfig.get("BonsaiModell", "")
    return {"lokalki_programm": prog if programm_ok(prog) else "", "lokalki_modell": modell if modell_ok(modell) else ""}


def vorschlag_ordner(kandidaten=None):
    return [p for p in (PROJEKT_ORDNER if kandidaten is None else kandidaten) if os.path.isdir(p)]


def bonsai_port(s, konfig):
    for wert in (s.get("lokalki_port"), konfig.get("BonsaiPort"), 8080):
        try:
            port = int(wert)
        except (TypeError, ValueError):
            continue
        if 1 <= port <= 65535:
            return port
    return 8080


def bonsai_zustand(port):
    """"bereit", "laedt" or "aus". Asked by the server, always on this PC only."""
    try:
        status, _, _ = netz.anfrage("http://127.0.0.1:%d/health" % int(port), erlaubt=(netz.PC,), zeit=2, grenze=10000)
        return "bereit" if status == 200 else "aus"
    except urllib.error.HTTPError as fehler:
        fehler.close()
        return "laedt" if fehler.code == 503 else "aus"      # llama-server answers 503 while the model loads
    except Exception:
        return "aus"


def schritt_status(schritt, erkannt, gemerkt):
    """What the user sees: the real state wins, then what was remembered."""
    if erkannt:
        return "erledigt"
    if gemerkt == "uebersprungen" or (gemerkt == "erledigt" and schritt in MANUELL):
        return gemerkt
    return "offen"


class Fortschritt(object):
    """daten/einrichtung.json: remembered steps and whether the setup was finished."""

    def __init__(self, pfad):
        self.pfad = pfad
        self._sperre = threading.Lock()

    def lesen(self):
        d = dateien.json_lesen(self.pfad, {}, protokoll.fehler)
        d = d if isinstance(d, dict) else {}
        schritte = d.get("schritte") if isinstance(d.get("schritte"), dict) else {}
        return {"schritte": {k: v for k, v in schritte.items() if k in SCHRITTE and v in GEMERKT},
                "fertig": d.get("fertig") is True, "fertig_am": str(d.get("fertig_am") or "")[:10]}

    def schritt(self, sid, status):
        """status "offen" forgets the step again."""
        if sid not in SCHRITTE or status not in GEMERKT + ("offen",):
            raise ValueError("Unbekannter Schritt oder Status.")
        if status == "erledigt" and sid not in MANUELL:
            raise ValueError("Dieser Schritt wird automatisch erkannt.")
        with self._sperre:
            d = self.lesen()
            if status == "offen":
                d["schritte"].pop(sid, None)
            else:
                d["schritte"][sid] = status
            dateien.json_schreiben(self.pfad, d)

    def abschliessen(self, fertig):
        with self._sperre:
            d = self.lesen()
            d["fertig"] = bool(fertig)
            d["fertig_am"] = datetime.date.today().isoformat() if fertig else ""
            dateien.json_schreiben(self.pfad, d)


def plugin_modul(app, pid):
    """The module of a plugin whose code runs in this process, else None."""
    g = app.plugins.geladen.get(pid)
    return g.get("modul") if g and not g.get("fehler") else None


def plugin_stand(app):
    liste = {p.get("id"): p for p in app.plugins.liste()}
    out = []
    for pid in PLUGINS:
        p = liste.get(pid)
        if p is None:
            out.append({"id": pid, "name": pid, "beschreibung": "", "vorhanden": False, "aktiv": False,
                        "geladen": False, "geaendert": False, "fehler": "Der Plugin-Ordner fehlt."})
            continue
        out.append({"id": pid, "name": p.get("name") or pid, "beschreibung": p.get("beschreibung", ""),
                    "vorhanden": True, "aktiv": bool(p.get("aktiv")), "geladen": plugin_modul(app, pid) is not None,
                    "geaendert": bool(p.get("geaendert")), "fehler": p.get("fehler", "")})
    return out


def _projekte(app, s):
    """Project folders: saved ones, suggestions and how many projects each set finds (counted by the plugin itself)."""
    cc = plugin_modul(app, "claudecode")
    vorschlag = vorschlag_ordner()
    d = {"geladen": cc is not None, "vorschlag": vorschlag, "anzahl": 0, "namen": [], "vorschlag_anzahl": 0,
         "programm": False, "befehl": "claude"}
    if cc is None:
        return d
    try:
        namen = list(cc._projekte(s))
        d["vorschlag_anzahl"] = len(cc._projekte({"claudecode_ordner": "\n".join(vorschlag)}))
    except OSError:
        namen = []                                  # an unreadable folder must not break the assistant
    d["anzahl"], d["namen"] = len(namen), namen[:40]
    prog = cc.claude_programm(s)
    d["programm"] = bool(prog)
    if prog and not shutil.which("claude"):
        d["befehl"] = '& "%s"' % prog              # PowerShell: call a program that is not on the PATH
    return d


def _gemini_ohne_preis(app, s):
    """Is a Gemini model in use whose price Jarvis does not know?"""
    k = app.dienste.get("kosten")
    modelle = [s.get(m) for a, m in (("anbieter", "modell"), ("lokalki_cloud_anbieter", "lokalki_cloud_modell"))
               if s.get(a) == "gemini"]
    return bool(k) and any(k.preis("gemini", m) is None for m in modelle)


def stand_lesen(app, am_pc=True):
    """Real state of every step: {"erkannt": {step: bool}, "daten": {step: {...}}}."""
    s = app.einstellungen.alle()
    konfig = konfig_lesen()
    port = bonsai_port(s, konfig)
    bonsai = bonsai_zustand(port)
    live = {"geladen": plugin_modul(app, "geminilive") is not None, "schluessel": bool(s.get("gemini_key")),
            "strikt": bool(s.get("strikt_lokal"))}
    geraete = app.geraete.liste()
    erkannt = {"jarvis": bonsai == "bereit", "handy": s.get("netz_modus") == "heimnetz" and bool(geraete)}
    daten = {"jarvis": {"version": app.version, "bonsai": bonsai, "port": port}, "live": live,
             "handy": {"modus": s.get("netz_modus"), "aktiv": bool(app.heimnetz), "geraete": len(geraete)}}
    if not am_pc:
        return {"erkannt": erkannt, "daten": daten}

    plugins = plugin_stand(app)
    projekte = _projekte(app, s)
    gesicht = app.dienste.get("gesicht")
    personen = gesicht.liste() if gesicht else []
    ki = {"geladen": plugin_modul(app, "lokalki") is not None, "vorschlag": vorschlag_ki(konfig),
          "programm_ok": programm_ok(s.get("lokalki_programm") or ""),
          "modell_ok": modell_ok(s.get("lokalki_modell") or "")}
    waechter = plugin_modul(app, "anwesenheit") is not None
    stimmprofil = app.dienste.get("stimmprofil")
    profil = stimmprofil.stand() if stimmprofil else {"vorhanden": False}
    daten.update({
        "plugins": {"liste": plugins, "neustart_moeglich": bool(app.neustart),
                    "neustart_noetig": any(not p["fehler"] and p["aktiv"] != p["geladen"] for p in plugins)},
        "kischalter": ki,
        "schluessel": {"gemini": bool(s.get("gemini_key")), "openrouter": bool(s.get("openrouter_key")),
                       "strikt": bool(s.get("strikt_lokal"))},
        "projekte": projekte,
        # with a limit, Jarvis refuses cloud chat models whose price it does not know (module kosten)
        "kosten": {"gemini_ohne_preis": _gemini_ohne_preis(app, s)},
        "kamera": {"geladen": waechter, "personen": personen},
        "weckwort": {"geladen": live["geladen"], "profil": profil},
    })
    erkannt.update({
        "plugins": all(p["aktiv"] and p["geladen"] for p in plugins),
        "kischalter": ki["geladen"] and ki["programm_ok"] and ki["modell_ok"],
        "schluessel": bool(s.get("gemini_key")),
        "weckwort": profil["vorhanden"],
        "projekte": projekte["geladen"] and projekte["anzahl"] > 0,
        "kosten": float(s.get("kosten_limit") or 0) > 0,
        "kamera": bool(waechter and s.get("sehen_an") and s.get("gesicht_an") and s.get("anwesenheit_an") and personen),
    })
    return {"erkannt": erkannt, "daten": daten}


def einrichten(app):
    fortschritt = Fortschritt(os.path.join(app.daten, "einrichtung.json"))
    instanz = secrets.token_hex(8)        # new after every restart: the page knows when Jarvis is really back

    def am_pc(a):
        return not a.heimnetz and a.geraet is None

    def kurz(a):
        return {"ok": True, "instanz": instanz, "am_pc": am_pc(a), "fertig": fortschritt.lesen()["fertig"]}

    def alles(a):
        pc = am_pc(a)
        stand, gemerkt = stand_lesen(app, pc), fortschritt.lesen()
        schritte = [{"id": x, "status": schritt_status(x, stand["erkannt"].get(x), gemerkt["schritte"].get(x))}
                    for x in (SCHRITTE if pc else HANDY_SCHRITTE)]
        rechte = a.geraet["rechte"] if a.geraet else []
        return {"ok": True, "instanz": instanz, "am_pc": pc, "darf_speichern": pc or "einstellungen" in rechte,
                "fertig": gemerkt["fertig"], "fertig_am": gemerkt["fertig_am"], "schritte": schritte,
                "daten": stand["daten"]}

    def nur_am_pc(a):
        if not am_pc(a):
            raise JarvisFehler(403, "Der Fortschritt der Einrichtung lässt sich nur am PC ändern.")

    def schritt(a):
        nur_am_pc(a)
        sid, status = a.daten.get("schritt"), a.daten.get("status")
        if not isinstance(sid, str) or not isinstance(status, str):
            raise JarvisFehler(400, "Schritt oder Status fehlt.")
        try:
            fortschritt.schritt(sid, status)
        except ValueError as e:
            raise JarvisFehler(400, str(e))
        return {"ok": True}

    def abschliessen(a):
        nur_am_pc(a)
        if not isinstance(a.daten.get("fertig"), bool):
            raise JarvisFehler(400, "„fertig“ muss true oder false sein.")
        fortschritt.abschliessen(a.daten["fertig"])
        return {"ok": True}

    app.route("GET", "/api/einrichtung", alles)
    app.route("GET", "/api/einrichtung/stand", kurz)
    app.route("POST", "/api/einrichtung/schritt", schritt)
    app.route("POST", "/api/einrichtung/abschliessen", abschliessen)
