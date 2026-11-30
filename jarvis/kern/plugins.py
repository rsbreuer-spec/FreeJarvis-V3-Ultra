# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Plugins: Erweiterungen, die neben Jarvis im Ordner plugins/ liegen und bei Updates erhalten bleiben.

Aufbau eines Plugins (ein Ordner oder eine .zip mit genau diesem Inhalt):
    plugins/<id>/plugin.json      Pflicht: Beschreibung (siehe unten)
    plugins/<id>/modul.py         optional: neue Funktionen im Server (wie die Module in jarvis/module/)
    plugins/<id>/oberflaeche.js   optional: neue Oberfläche für die Zentrale (wie web/themen/*.js)
    plugins/<id>/vorschau.jpg     optional: Vorschaubild der Oberfläche (480 × 270)
    plugins/<id>/web/…            optional: eigene Seiten, Bilder, Skripte (erreichbar unter /plugins/<id>/…)

plugin.json:
    {"id": "videoschnitt", "name": "Videoschnitt", "version": "1.0.0", "autor": "…", "beschreibung": "…",
     "mindest_version": "3.0.0",
     "oberflaeche": {"name": "…", "beschreibung": "…", "farben": ["#05070d", "#36d6ff", "#ffffff"]},   (optional)
     "seite": "index.html",                                                                          (optional, in web/)
     "zentrale": ["zentrale.js"],       (optional: Skripte in web/, die die Zentrale lädt, solange das Plugin aktiv ist)
     "geraet_nutzung": ["/api/plugin/<id>/…"],      (optional: POST-Routen, die jedes gekoppelte Gerät nutzen darf)
     "geraet_pc": ["/api/plugin/<id>/…"],           (optional: Routen, die das Geräte-Recht „pc“ brauchen)
     "geraet_ohne_pc": {"<id>_…": false}}           (optional: eigene Einstellungen, aus für Geräte ohne „pc“)

Sicherheit – ein Plugin ist ein Programm:
- Neu installierte oder neu hineinkopierte Plugins sind AUS. Einschalten geht nur am PC, mit ausdrücklicher Bestätigung.
- Beim Einschalten wird eine Prüfsumme über alle Dateien gespeichert. Ändert sich danach eine Datei, ist das Plugin
  wieder aus, bis du es erneut bestätigst. So kann nichts unbemerkt nachträglich ausgetauscht werden.
- Python-Code (modul.py) läuft mit denselben Rechten wie Jarvis. Deshalb: nur Plugins aus vertrauenswürdiger Quelle.
- Beim Installieren aus einer .zip werden Pfade, Größe, Anzahl und Dateiarten geprüft. Ausführbare Dateien
  (.exe, .bat, .ps1 …) werden abgelehnt.
- Ein fehlerhaftes Plugin legt Jarvis nicht lahm: Es wird übersprungen und im Bericht genannt.
"""
import base64
import datetime
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import threading
import time
import uuid
import zipfile

from . import dateien, protokoll
from .pfade import WURZEL, innerhalb

ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
DATEI_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
ERLAUBT = {".py", ".js", ".css", ".json", ".md", ".txt", ".html", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif",
           ".mp3", ".wav", ".ogg", ".woff2", ".csv", ".wasm", ".onnx"}
# .wasm and .onnx: in-browser models (WebAssembly runs in the browser's sandbox, like the plugin's scripts)
WEB_ENDUNGEN = {".js", ".css", ".json", ".html", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3", ".wav",
                ".ogg", ".woff2", ".txt", ".md", ".csv", ".wasm", ".onnx"}
MAX_ZIP = 25_000_000                # gepackt
MAX_ENTPACKT = 100_000_000          # entpackt (gegen „Zip-Bomben“)
MAX_DATEIEN = 500
MAX_GERAETE_EINTRAEGE = 30
MAX_ZENTRALE = 10
SKRIPT_RE = re.compile(r"[A-Za-z0-9_-]{1,60}\.js")
ROUTE_RE = re.compile(r"[a-z0-9_-]+(/[a-z0-9_-]+)*")


class PluginFehler(Exception):
    pass


def ordner():
    p = os.path.realpath(os.environ.get("JARVIS_PLUGINS") or os.path.join(WURZEL, "plugins"))
    try:
        os.makedirs(p, exist_ok=True)
        liesmich = os.path.join(p, "LIESMICH.txt")
        if not os.path.exists(liesmich):
            with open(liesmich, "w", encoding="utf-8") as f:
                f.write("Hier liegen deine Plugins (je ein Ordner). Updates von Project FreeJarvis lassen diesen Ordner\n"
                        "in Ruhe. Neue Plugins sind zuerst aus: einschalten unter Einstellungen -> Updates & Plugins.\n"
                        "Eigene Plugins bauen: docs/PLUGINS.md\n")
    except OSError:
        pass                       # schreibgeschützt (z. B. Docker ohne Volume): dann eben ohne Plugins
    return p


def _version(text):
    return tuple(int(x) for x in re.findall(r"\d+", str(text or "0"))[:3]) or (0,)


def manifest_pruefen(m, jarvis_version):
    """Gibt das bereinigte Manifest zurück oder wirft PluginFehler."""
    if not isinstance(m, dict):
        raise PluginFehler("plugin.json ist kein Objekt.")
    pid = str(m.get("id") or "")
    if not ID_RE.match(pid):
        raise PluginFehler("Ungültige Kennung „%s“ (erlaubt: a–z, 0–9, _; 2 bis 31 Zeichen)." % pid[:40])
    text = lambda k, n: re.sub(r"[\x00-\x1f<>]", "", str(m.get(k) or ""))[:n]
    out = {"id": pid, "name": text("name", 60) or pid, "version": text("version", 20) or "1.0.0",
           "autor": text("autor", 80), "beschreibung": text("beschreibung", 400), "mindest_version": text("mindest_version", 20)}
    if out["mindest_version"] and _version(out["mindest_version"]) > _version(jarvis_version):
        raise PluginFehler("Braucht Project FreeJarvis %s oder neuer (du hast %s)." % (out["mindest_version"], jarvis_version))
    o = m.get("oberflaeche")
    if o is not None:
        if not isinstance(o, dict):
            raise PluginFehler("„oberflaeche“ muss ein Objekt sein.")
        farben = [f for f in (o.get("farben") or []) if isinstance(f, str) and re.match(r"^#[0-9a-fA-F]{6}$", f)][:3]
        while len(farben) < 3:
            farben.append(["#05070d", "#36d6ff", "#ffffff"][len(farben)])
        out["oberflaeche"] = {"name": re.sub(r"[\x00-\x1f<>]", "", str(o.get("name") or out["name"]))[:40],
                              "beschreibung": re.sub(r"[\x00-\x1f<>]", "", str(o.get("beschreibung") or ""))[:200],
                              "farben": [f.lower() for f in farben]}
    seite = m.get("seite")
    if seite is not None:
        if not isinstance(seite, str) or not DATEI_RE.match(seite) or not seite.endswith(".html"):
            raise PluginFehler("„seite“ muss ein Dateiname wie index.html sein (liegt in web/).")
        out["seite"] = seite
    zentrale = m.get("zentrale")
    if zentrale is not None:
        if not isinstance(zentrale, list) or len(zentrale) > MAX_ZENTRALE or not all(
                isinstance(n, str) and SKRIPT_RE.fullmatch(n) for n in zentrale):
            raise PluginFehler("„zentrale“ muss eine Liste von Skripten sein, z. B. [\"zentrale.js\"] (liegen in web/).")
        out["zentrale"] = list(zentrale)
    out.update(_geraete_pruefen(m, pid))
    return out


def _geraete_pruefen(m, pid):
    """What a plugin declares for paired devices (kern/geraete.py). A plugin can only name its own routes and
    settings, and a setting can only be switched off."""
    out, praefix = {}, "/api/plugin/%s/" % pid
    for k in ("geraet_nutzung", "geraet_pc"):
        v = m.get(k)
        if v is None:
            continue
        if not isinstance(v, list) or len(v) > MAX_GERAETE_EINTRAEGE or not all(
                isinstance(r, str) and r.startswith(praefix) and ROUTE_RE.fullmatch(r[len(praefix):]) for r in v):
            raise PluginFehler("„%s“ muss eine Liste eigener Routen sein (%s…)." % (k, praefix))
        out[k] = list(v)
    v = m.get("geraet_ohne_pc")
    if v is not None:
        if not isinstance(v, dict) or len(v) > MAX_GERAETE_EINTRAEGE or not all(
                k.startswith(pid + "_") and (w is False or w == "") for k, w in v.items()):
            raise PluginFehler("„geraet_ohne_pc“ darf nur eigene Einstellungen (%s_…) auf false oder leer setzen." % pid)
        out["geraet_ohne_pc"] = dict(v)
    return out


def pruefsumme(pfad):
    """SHA-256 über alle Dateien (Pfad + Inhalt), unabhängig von der Reihenfolge im Dateisystem."""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(pfad):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            voll = os.path.join(root, f)
            h.update(os.path.relpath(voll, pfad).replace("\\", "/").encode("utf-8") + b"\0")
            with open(voll, "rb") as d:
                h.update(hashlib.sha256(d.read()).digest())
    return h.hexdigest()


class Plugins(object):
    def __init__(self, daten, jarvis_version):
        self.pfad_status = os.path.join(daten, "plugins.json")
        self.version = jarvis_version
        self.geladen = {}            # id -> {"modul": ..., "fehler": ""}
        self.bericht = []            # Meldungen vom Start
        self._mit_code = {}          # id -> Manifest der Plugins, deren Code beim Start geladen wurde
        # Die Liste (mit Prüfsummen über alle Dateien) wird kurz gepuffert: Sonst würde jede Anfrage an eine
        # Plugin-Datei alle Plugins neu einlesen, und viele Anfragen könnten den Server ausbremsen.
        self._puffer, self._puffer_zeit, self._sperre = None, 0.0, threading.Lock()

    # ------------------------------------------------------------------ Zustand (in daten/, bleibt bei Updates)
    def status(self):
        d = dateien.json_lesen(self.pfad_status, {})
        return {k: v for k, v in d.items() if isinstance(v, dict) and ID_RE.match(k)} if isinstance(d, dict) else {}

    def _status_schreiben(self, st):
        dateien.json_schreiben(self.pfad_status, st)
        self.vergessen()

    def vergessen(self):
        with self._sperre:
            self._puffer = None

    # ------------------------------------------------------------------ Liste
    def liste(self):
        with self._sperre:
            if self._puffer is not None and time.time() - self._puffer_zeit < 5:
                return [dict(p) for p in self._puffer]
        out = self._liste_lesen()
        with self._sperre:
            self._puffer, self._puffer_zeit = out, time.time()
        return [dict(p) for p in out]

    def _liste_lesen(self):
        st, out = self.status(), []
        basis = ordner()
        if not os.path.isdir(basis):
            return out
        for name in sorted(os.listdir(basis)):
            pfad = os.path.join(basis, name)
            if name.startswith(".") or not os.path.isdir(pfad):
                continue
            eintrag = {"ordner": name, "aktiv": False, "fehler": "", "geaendert": False}
            try:
                with open(os.path.join(pfad, "plugin.json"), encoding="utf-8-sig") as f:
                    m = manifest_pruefen(json.load(f), self.version)
                if m["id"] != name:
                    raise PluginFehler("Der Ordner muss genauso heißen wie die Kennung (%s)." % m["id"])
                eintrag.update(m)
                eintrag["python"] = os.path.isfile(os.path.join(pfad, "modul.py"))
                eintrag["hat_oberflaeche"] = "oberflaeche" in m and os.path.isfile(os.path.join(pfad, "oberflaeche.js"))
                s = st.get(m["id"]) or {}
                summe = pruefsumme(pfad)
                eintrag["sha256"] = summe
                eintrag["installiert"] = s.get("installiert", "")
                if s.get("aktiv"):
                    if s.get("sha256") == summe:
                        eintrag["aktiv"] = True
                    else:
                        eintrag["geaendert"] = True        # Dateien wurden nach dem Einschalten verändert
                g = self.geladen.get(m["id"])
                if g and g.get("fehler"):
                    eintrag["fehler"] = g["fehler"]
            except FileNotFoundError:
                eintrag["fehler"] = "plugin.json fehlt."
            except (ValueError, OSError, PluginFehler) as e:
                eintrag["fehler"] = str(e)[:300]
            out.append(eintrag)
        return out

    def aktive(self):
        return [p for p in self.liste() if p["aktiv"] and not p["fehler"]]

    # ------------------------------------------------------------------ Laden beim Start
    def module_laden(self):
        """Importiert modul.py der aktiven Plugins. Fehler werden gemeldet, Jarvis startet trotzdem."""
        mods = []
        for p in self.aktive():
            if not p["python"]:
                continue
            datei = os.path.join(ordner(), p["id"], "modul.py")
            try:
                spec = importlib.util.spec_from_file_location("jarvis_plugin_" + p["id"], datei)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if not callable(getattr(mod, "einrichten", None)):
                    raise PluginFehler("modul.py hat keine Funktion einrichten(app).")
                mod.NAME = getattr(mod, "NAME", p["id"])
                mod.TITEL = getattr(mod, "TITEL", p["name"])
                self.geladen[p["id"]] = {"modul": mod, "fehler": ""}
                # only settings that really exist may be switched off, an unknown key would break the settings
                eigene = {o.schluessel for o in getattr(mod, "OPTIONEN", [])}
                aus = {k: v for k, v in p.get("geraet_ohne_pc", {}).items() if k in eigene}
                self._mit_code[p["id"]] = dict(p, geraet_ohne_pc=aus)
                mods.append((p, mod))
            except Exception as e:
                self.geladen[p["id"]] = {"modul": None, "fehler": "Konnte nicht geladen werden: %s" % str(e)[:200]}
                self.bericht.append("Plugin %s übersprungen: %s" % (p["id"], e))
                protokoll.fehler("Plugin %s übersprungen: %s" % (p["id"], e))
        return mods

    # ------------------------------------------------------------------ Gekoppelte Geräte
    def geraete_routen(self):
        """(usage, pc_only) route sets for paired devices. Extra access needs the plugin to be active right now.
        The "pc" requirement stays as long as the code is loaded, because its routes stay registered until restart."""
        aktiv = {p["id"] for p in self.aktive()}
        nutzung, nur_pc = set(), set()
        for pid, m in self._mit_code.items():
            nur_pc.update(m.get("geraet_pc", ()))
            if pid in aktiv:
                nutzung.update(m.get("geraet_nutzung", ()))
        return nutzung, nur_pc

    def geraete_ohne_pc(self):
        """Plugin settings that are switched off for requests of devices without the "pc" right."""
        werte = {}
        for m in self._mit_code.values():
            werte.update(m.get("geraet_ohne_pc", {}))
        return werte

    def oberflaechen(self):
        out = []
        for p in self.aktive():
            if p.get("hat_oberflaeche"):
                o = p["oberflaeche"]
                out.append({"id": "p_" + p["id"], "name": o["name"], "beschreibung": o["beschreibung"] or p["beschreibung"],
                            "farben": o["farben"], "skript": "/plugins/%s/oberflaeche.js" % p["id"],
                            "vorschau": "/plugins/%s/vorschau.jpg" % p["id"] if os.path.isfile(os.path.join(ordner(), p["id"], "vorschau.jpg")) else "",
                            "plugin": p["id"]})
        return out

    def zentrale_skripte(self):
        """Scripts the main page loads (plugin.json "zentrale"), in manifest order. Only of active plugins, and for a
        plugin with Python code only once that code is loaded (after the restart), because the scripts call its routes."""
        out = []
        for p in self.aktive():
            if p["python"] and p["id"] not in self.geladen:
                continue
            out.extend("/plugins/%s/web/%s" % (p["id"], n) for n in p.get("zentrale", ())
                       if self.datei("%s/web/%s" % (p["id"], n)))
        return out

    def datei(self, rel):
        """Pfad einer Datei eines AKTIVEN Plugins für den Browser, sonst None. rel: '<id>/web/bild.png' usw."""
        teile = rel.split("/")
        if len(teile) < 2 or not ID_RE.match(teile[0]) or any(not t or t.startswith(".") for t in teile):
            return None
        if not any(p["id"] == teile[0] for p in self.aktive()):
            return None
        erlaubt = teile[1:] in (["oberflaeche.js"], ["vorschau.jpg"]) or (teile[1] == "web" and len(teile) > 2)
        voll = os.path.join(ordner(), *teile)
        if not erlaubt or os.path.splitext(voll)[1].lower() not in WEB_ENDUNGEN:
            return None
        if not innerhalb(os.path.join(ordner(), teile[0]), voll) or not os.path.isfile(voll):
            return None
        return voll

    # ------------------------------------------------------------------ Verwalten
    def schalten(self, pid, an, bestaetigt=False):
        p = next((x for x in self.liste() if x.get("id") == pid), None)
        if p is None:
            raise PluginFehler("Dieses Plugin gibt es nicht.")
        if p["fehler"] and an:
            raise PluginFehler(p["fehler"])
        if an and not bestaetigt:
            raise PluginFehler("Bitte bestätige, dass du diesem Plugin vertraust.")
        st = self.status()
        e = st.setdefault(pid, {"installiert": datetime.date.today().isoformat()})
        e["aktiv"] = bool(an)
        e["sha256"] = p["sha256"] if an else ""
        self._status_schreiben(st)
        return True

    def entfernen(self, pid):
        if not ID_RE.match(pid or ""):
            raise PluginFehler("Ungültige Kennung.")
        pfad = os.path.join(ordner(), pid)
        if not innerhalb(ordner(), pfad) or not os.path.isdir(pfad):
            raise PluginFehler("Dieses Plugin gibt es nicht.")
        shutil.rmtree(pfad)
        self.vergessen()
        st = self.status()
        st.pop(pid, None)
        self._status_schreiben(st)
        return True

    def installieren(self, zip_bytes):
        """Entpackt eine Plugin-.zip nach plugins/<id>/. Das Plugin ist danach AUS. Gibt das Manifest zurück."""
        if len(zip_bytes) > MAX_ZIP:
            raise PluginFehler("Die Datei ist zu groß (höchstens 25 MB).")
        try:
            z = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile:
            raise PluginFehler("Das ist keine gültige .zip-Datei.")
        eintraege = [i for i in z.infolist() if not i.is_dir()]
        if not eintraege:
            raise PluginFehler("Die .zip ist leer.")
        if len(eintraege) > MAX_DATEIEN:
            raise PluginFehler("Zu viele Dateien (höchstens %d)." % MAX_DATEIEN)
        if sum(i.file_size for i in eintraege) > MAX_ENTPACKT:
            raise PluginFehler("Entpackt zu groß (höchstens 100 MB).")
        namen = [i.filename.replace("\\", "/") for i in eintraege]
        # Entweder plugin.json liegt oben oder in genau einem Ordner darüber
        if "plugin.json" in namen:
            praefix = ""
        else:
            oben = {n.split("/", 1)[0] for n in namen}
            if len(oben) != 1 or (list(oben)[0] + "/plugin.json") not in namen:
                raise PluginFehler("In der .zip fehlt plugin.json.")
            praefix = list(oben)[0] + "/"
        for n in namen:
            rel = n[len(praefix):] if n.startswith(praefix) else None
            teile = (rel or "").split("/")
            if rel is None or n.startswith("/") or ":" in n or any(t in ("", ".", "..") or t.startswith(".") for t in teile):
                raise PluginFehler("Unzulässiger Pfad in der .zip: %s" % n[:80])
            if "__pycache__" in teile:
                continue
            if os.path.splitext(rel)[1].lower() not in ERLAUBT:
                raise PluginFehler("Dateiart nicht erlaubt: %s (Programme und Skripte für das System sind gesperrt)." % rel[:80])
        try:
            m = manifest_pruefen(json.loads(z.read(praefix + "plugin.json").decode("utf-8-sig")), self.version)
        except ValueError:
            raise PluginFehler("plugin.json ist kein gültiges JSON.")
        basis = ordner()
        tmp = os.path.join(basis, ".neu-" + uuid.uuid4().hex[:8])
        ziel = os.path.join(basis, m["id"])
        try:
            for i, n in zip(eintraege, namen):
                rel = n[len(praefix):]
                if "__pycache__" in rel.split("/"):
                    continue
                voll = os.path.join(tmp, *rel.split("/"))
                if not innerhalb(tmp, voll):
                    raise PluginFehler("Unzulässiger Pfad in der .zip.")
                os.makedirs(os.path.dirname(voll), exist_ok=True)
                with z.open(i) as quelle, open(voll, "wb") as d:
                    d.write(quelle.read(MAX_ENTPACKT + 1))
            alt = None
            if os.path.isdir(ziel):
                alt = os.path.join(basis, ".alt-" + uuid.uuid4().hex[:8])
                os.replace(ziel, alt)
            os.replace(tmp, ziel)
            if alt:
                shutil.rmtree(alt, ignore_errors=True)
        finally:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
        st = self.status()
        st[m["id"]] = {"aktiv": False, "sha256": "", "installiert": datetime.date.today().isoformat()}
        self._status_schreiben(st)
        m["python"] = os.path.isfile(os.path.join(ziel, "modul.py"))
        m["sha256"] = pruefsumme(ziel)
        m["zip_sha256"] = hashlib.sha256(zip_bytes).hexdigest()
        return m


def b64_lesen(text, grenze):
    if not isinstance(text, str) or not text:
        raise PluginFehler("Keine Datei bekommen.")
    if "," in text[:100] and text.startswith("data:"):
        text = text.split(",", 1)[1]
    if len(text) > grenze * 4 // 3 + 16:
        raise PluginFehler("Die Datei ist zu groß.")
    try:
        return base64.b64decode(text, validate=True)
    except ValueError:
        raise PluginFehler("Datei nicht lesbar.")
