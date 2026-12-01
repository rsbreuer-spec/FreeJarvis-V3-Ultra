# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Gekoppelte Geräte im Heimnetz-Modus: Kopplung, Geräteschlüssel, Rechte, Sperren.

Ablauf der Kopplung:
1. Am PC (nur dort, über http://localhost) wählst du Name und Rechte und bekommst einen Einmal-Code: 10 Zeichen,
   5 Minuten gültig, nur einmal nutzbar. Der PC zeigt ihn als QR-Code (Adresse mit dem Code hinter #, das # geht
   nie an den Server und landet in keinem Protokoll).
2. Das Handy schickt den Code an /api/geraete/koppeln und bekommt dafür seinen Geräteschlüssel als Cookie:
   __Host-jarvis, HttpOnly (kein Skript kommt heran), Secure (nur HTTPS), SameSite=Strict (fremde Seiten schicken
   ihn nicht mit). Gespeichert wird auf dem PC nur ein Hash des Schlüssels.
3. Nach 5 falschen Codes ist der aktuelle Code ungültig und die Kopplung 5 Minuten gesperrt. Bei 50 Bit Zufall und
   5 Versuchen ist Raten aussichtslos.
4. Wer mit falschen Geräteschlüsseln anklopft, wird nach 10 Versuchen für 10 Minuten abgewiesen (je IP).

Rechte (alle standardmäßig aus): pc (PC-Steuerung und Freigaben), haus (Home Assistant), einstellungen (alles
ändern: Einstellungen, Bots, Notizen, Workflows …). Chat, Stimme, Kamera-Foto, Missionen und das Starten von
Workflows gehen immer – aber ohne PC und Home Assistant, wenn das Recht fehlt. Geräte verwalten geht nur am PC.
"""
import hashlib
import re
import secrets
import socket
import threading
import time

from . import dateien, sicherheit

# „einstellungen“ ist fast Vollzugriff: Wer Einstellungen, Zeitpläne und Workflows ändern kann, kann sich auf Umwegen
# auch PC-Aktionen einrichten. Deshalb steht das so in der Oberfläche – nur für das eigene Gerät vergeben.
RECHTE = {"pc": "PC-Steuerung und Freigaben", "haus": "Home Assistant",
          "einstellungen": "Einstellungen ändern (fast Vollzugriff – nur für dein eigenes Gerät)"}
CODE_ZEICHEN = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # ohne 0/O, 1/I/L
CODE_LAENGE = 10
CODE_GUELTIG = 300
CODE_VERSUCHE = 5
KOPPEL_SPERRE = 300
SCHLUESSEL_VERSUCHE = 10
SCHLUESSEL_SPERRE = 600
MAX_GERAETE = 20
COOKIE = "__Host-jarvis"
COOKIE_RE = re.compile(r"^([0-9a-f]{16})\.([A-Za-z0-9_-]{43})$")
NAME_RE = re.compile(r"^[^\x00-\x1f<>]{1,40}$")

# Was ein Gerät ohne besondere Rechte schreiben darf (POST). Alles andere braucht „einstellungen“.
NUTZUNG = frozenset(("/api/chat", "/api/chat/loeschen", "/api/gedaechtnis/vorschlag", "/api/missionen",
                     "/api/missionen/stopp", "/api/sehen", "/api/stimme", "/api/stimme/gemini", "/api/workflows/starten",
                     "/api/workflows/stopp", "/api/gesicht/erkennen", "/api/ki/vorwaermen", "/api/hoeren",
                     "/api/hoeren/start"))
NUR_PC_RECHT = frozenset(("/api/freigabe", "/api/pc/antwort", "/api/pc/waehlen", "/api/pc/log"))
# Ohne Gerät erreichbar (nur über HTTPS im Heimnetz): Kopplungsseite und was sie braucht.
OEFFENTLICH = frozenset(("/koppeln.html", "/app/koppeln.js", "/app/koppeln.css", "/kern/design.css", "/kern/jarvis.js",
                         "/api/geraete/koppeln", "/api/geraete/ca", "/favicon.ico",
                         # App-Symbole und Manifest: Browser holen das Manifest ohne Cookie. Nichts davon ist privat.
                         "/manifest.webmanifest", "/symbole/jarvis-192.png", "/symbole/jarvis-512.png",
                         "/symbole/jarvis-maskierbar-192.png", "/symbole/jarvis-maskierbar-512.png",
                         "/symbole/apple-touch-icon.png"))
# Verwaltung: nie über das Heimnetz (außer den öffentlichen Kopplungs-Routen und den Plugin-Listen der Zentrale)
NUR_AM_PC = ("/api/geraete/", "/api/plugins", "/api/update/", "/api/system/neustart")
GERAET_LESEN = frozenset(("/api/plugins/oberflaechen", "/api/plugins/zentrale"))


def _hash(geheim):
    return hashlib.sha256(geheim.encode("ascii")).hexdigest()


def darf(methode, pfad, rechte, plugin_nutzung=(), plugin_pc=()):
    """Darf ein gekoppeltes Gerät mit diesen Rechten diese Anfrage stellen? (Gibt (ok, grund) zurück.)
    plugin_nutzung, plugin_pc: Routen, die Plugins dafür angemeldet haben (kern/plugins.py)."""
    if pfad.startswith(NUR_AM_PC) and pfad not in OEFFENTLICH and pfad not in GERAET_LESEN:
        return False, "Geräte lassen sich nur am PC verwalten."
    if pfad in NUR_PC_RECHT or pfad in plugin_pc:
        return ("pc" in rechte), "Dieses Gerät darf den PC nicht steuern."
    if methode == "POST" and pfad not in NUTZUNG and pfad not in plugin_nutzung and "einstellungen" not in rechte:
        return False, "Dieses Gerät darf nichts an den Einstellungen ändern."
    return True, ""


def einschraenkung(rechte, plugin_ohne_pc=None):
    """Einstellungen, die für Anfragen dieses Geräts überschrieben werden (siehe Speicher.einschraenken).
    plugin_ohne_pc: Einstellungen, die Plugins für Geräte ohne PC-Recht ausschalten."""
    e = {}
    if "pc" not in rechte:
        e.update(plugin_ohne_pc or {})
        e["pc_an"] = False
    if "haus" not in rechte:
        e["ha_an"] = False
    return e


heimnetz_ip = sicherheit.heimnetz_ip


def lokale_ips():
    """IPv4-Adressen dieses PCs im Heimnetz (ohne 127.x). Zuerst die Adresse der Standardroute – die erreicht das
    Handy. Andere (z. B. virtuelle Netzkarten von WSL, Hyper-V oder VPN) folgen danach."""
    haupt, ips = None, set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))          # Testadresse, es wird nichts gesendet
            haupt = s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            ips.add(ip)
    except OSError:
        pass
    gut = lambda ip: heimnetz_ip(ip) and not ip.startswith("127.")   # noqa: E731
    vorne = [haupt] if haupt and gut(haupt) else []
    return vorne + sorted(ip for ip in ips if gut(ip) and ip not in vorne)


class Zugang(object):
    """Welche Host-Namen der HTTPS-Zugang annimmt: localhost, die Heimnetz-Adressen dieses PCs und eingetragene
    Namen (z. B. jarvis.fritz.box oder ein Tailscale-Name), jeweils mit dem Port. Ändert sich die Adresse im Heimnetz,
    wird höchstens alle 30 Sekunden neu nachgesehen."""

    def __init__(self, port, namen=()):
        self.port, self.namen = port, [n.lower() for n in namen]
        self._ips, self._stand = lokale_ips(), time.time()

    def adressen(self):
        return ["localhost", "127.0.0.1"] + self._ips + self.namen

    def __call__(self, host):
        if host in self._erlaubt():
            return True
        if time.time() - self._stand > 30:
            self._ips, self._stand = lokale_ips(), time.time()
            return host in self._erlaubt()
        return False

    def _erlaubt(self):
        return {"%s:%d" % (a, self.port) for a in self.adressen()}


class Geraete(object):
    def __init__(self, pfad):
        self.pfad = pfad
        self._sperre = threading.RLock()
        self._code = None                 # {"code", "bis", "name", "rechte"}
        self._fehl_koppeln = 0
        self._koppeln_gesperrt_bis = 0.0
        self._fehl_ip = {}                # ip -> [anzahl, erster, gesperrt_bis]
        self._zuletzt_gespeichert = 0.0
        daten = dateien.json_lesen(pfad, {})
        liste = daten.get("geraete") if isinstance(daten, dict) else None
        self._liste = [g for g in (liste or []) if isinstance(g, dict) and re.match(r"^[0-9a-f]{16}$", str(g.get("id")))
                       and re.match(r"^[0-9a-f]{64}$", str(g.get("hash")))]

    def _speichern(self):
        dateien.json_schreiben(self.pfad, {"geraete": self._liste})
        self._zuletzt_gespeichert = time.time()

    # ------------------------------------------------------------------ am PC
    def liste(self):
        with self._sperre:
            return [{k: g.get(k) for k in ("id", "name", "rechte", "erstellt", "zuletzt")} for g in self._liste]

    def code_erstellen(self, name, rechte):
        name = (name or "").strip() or "Handy"
        if not NAME_RE.match(name):
            raise ValueError("Name: 1 bis 40 Zeichen, ohne < und >.")
        if not isinstance(rechte, list) or any(r not in RECHTE for r in rechte):
            raise ValueError("Unbekanntes Recht.")
        with self._sperre:
            if len(self._liste) >= MAX_GERAETE:
                raise ValueError("Höchstens %d Geräte. Entferne erst ein altes." % MAX_GERAETE)
            code = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(CODE_LAENGE))
            self._code = {"code": code, "bis": time.time() + CODE_GUELTIG, "name": name, "rechte": sorted(set(rechte))}
            self._fehl_koppeln = 0
            self._koppeln_gesperrt_bis = 0.0
            return code, CODE_GUELTIG

    def code_verwerfen(self):
        with self._sperre:
            self._code = None

    def entfernen(self, gid):
        with self._sperre:
            vorher = len(self._liste)
            self._liste = [g for g in self._liste if g["id"] != gid]
            if len(self._liste) != vorher:
                self._speichern()
                return True
            return False

    # ------------------------------------------------------------------ vom Handy
    def koppeln(self, code, jetzt=None):
        """Gibt (cookie_wert, geraet) zurück oder wirft ValueError mit einer Meldung für den Nutzer."""
        jetzt = jetzt or time.time()
        with self._sperre:
            if jetzt < self._koppeln_gesperrt_bis:
                raise ValueError("Zu viele falsche Codes. Bitte in ein paar Minuten am PC einen neuen Code erzeugen.")
            c = self._code
            eingabe = re.sub(r"[\s-]", "", str(code or "")).upper()[:40]
            if not c or jetzt > c["bis"]:
                self._code = None
                raise ValueError("Kein gültiger Code. Bitte am PC einen neuen Code erzeugen.")
            if not sicherheit.gleich(eingabe, c["code"]):
                self._fehl_koppeln += 1
                if self._fehl_koppeln >= CODE_VERSUCHE:
                    self._code = None
                    self._koppeln_gesperrt_bis = jetzt + KOPPEL_SPERRE
                raise ValueError("Code falsch.")
            self._code = None                                   # nur einmal nutzbar
            gid, geheim = secrets.token_hex(8), secrets.token_urlsafe(32)
            g = {"id": gid, "name": c["name"], "rechte": c["rechte"], "hash": _hash(geheim),
                 "erstellt": int(jetzt), "zuletzt": int(jetzt)}
            self._liste.append(g)
            self._speichern()
            return gid + "." + geheim, {k: g[k] for k in ("id", "name", "rechte")}

    def pruefen(self, cookie_wert, ip, jetzt=None):
        """Gibt das Gerät zurück (dict mit id, name, rechte) oder None. Merkt sich Fehlversuche je IP."""
        jetzt = jetzt or time.time()
        with self._sperre:
            f = self._fehl_ip.get(ip)
            if f and jetzt < f[2]:
                return "gesperrt"
            m = COOKIE_RE.match(cookie_wert or "")
            g = None
            if m:
                h = _hash(m.group(2))
                for x in self._liste:
                    if x["id"] == m.group(1) and sicherheit.gleich(x["hash"], h):
                        g = x
                        break
            if g is None:
                if cookie_wert:                                  # nur echte Fehlversuche zählen, nicht „noch nicht gekoppelt“
                    if not f or jetzt - f[1] > SCHLUESSEL_SPERRE:
                        f = self._fehl_ip[ip] = [0, jetzt, 0.0]
                    f[0] += 1
                    if f[0] >= SCHLUESSEL_VERSUCHE:
                        f[2] = jetzt + SCHLUESSEL_SPERRE
                    if len(self._fehl_ip) > 1000:                # kein Speicherfresser
                        self._fehl_ip.clear()
                return None
            g["zuletzt"] = int(jetzt)
            if jetzt - self._zuletzt_gespeichert > 300:
                self._speichern()
            return {"id": g["id"], "name": g["name"], "rechte": list(g.get("rechte") or [])}


def cookie_lesen(kopf):
    """Liest den Geräteschlüssel aus der Cookie-Kopfzeile. Mehrere Cookies gleichen Namens: ungültig."""
    werte = []
    for zeile in (kopf.get_all("Cookie") if hasattr(kopf, "get_all") else [kopf.get("Cookie")]) or []:
        for teil in (zeile or "").split(";"):
            k, _, v = teil.strip().partition("=")
            if k == COOKIE:
                werte.append(v.strip())
    return werte[0] if len(werte) == 1 else ("ungueltig" if werte else "")


def cookie_setzen(wert):
    return "%s=%s; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=34560000" % (COOKIE, wert)
