# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Eingehende Anfragen: Wer darf Jarvis steuern?

Modus „Nur dieser PC“ (Standard). Eine Anfrage kommt nur durch, wenn ALLES stimmt:

1. Absender ist dieser Rechner (127.0.0.1 / ::1). Der Server lauscht ohnehin nur dort.
2. Host-Kopfzeile ist genau localhost, 127.0.0.1 oder [::1] mit unserem Port.
   -> Schutz gegen DNS-Rebinding: Eine fremde Seite (evil.example), deren Name kurz auf 127.0.0.1 zeigt, schickt
      Host: evil.example und wird abgewiesen.
3. Ein mitgeschickter Origin muss exakt http://<host> sein (Schema, Name, Port). „null“ wird abgewiesen.
   -> Schutz gegen andere Dienste auf localhost (anderer Port) und gegen Sandbox-iframes.
4. API-Anfragen mit Sec-Fetch-Site „cross-site“ oder „same-site“ werden abgewiesen. Same-site wäre z. B. eine Seite
   auf localhost:3000. (Doppelt gemoppelt zu 3., hilft aber, falls ein Browser keinen Origin schickt.)
5. Schreibende Anfragen brauchen X-Jarvis: 1 und Content-Type application/json. Beides darf eine fremde Seite
   nur nach einer CORS-Vorabfrage setzen, und die beantwortet Jarvis immer mit 403.

Modus „Heimnetz“ (bewusst eingeschaltet): Zusätzlich lauscht ein zweiter Zugang mit HTTPS auf allen Netzkarten.
Dort gilt statt 1.–3.: Absender nur aus dem Heimnetz (keine Internet-Adresse, auch nicht bei einer Portfreigabe),
Host nur eine Adresse dieses PCs oder ein eingetragener Name, Origin genau https://<host>. Danach braucht jede
Anfrage einen gültigen Geräteschlüssel (kern/geraete.py) – auch von diesem PC selbst.

Ehrlich: Ein Programm, das unter deinem Benutzerkonto läuft, kann all das erfüllen. Es könnte aber ohnehin die
Dateien in daten/ lesen. Gegen Schadsoftware auf dem eigenen PC hilft nur ein sauberer PC.
"""
import hmac
import ipaddress

LOKALE_IPS = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
LOKALE_NAMEN = ("localhost", "127.0.0.1", "[::1]")

# Inline-Skripte sind verboten: Selbst wenn irgendwo Text als HTML landet, läuft darin kein Skript.
# (2.1 brauchte noch 'unsafe-inline'. Die Oberflächen werden beim Umzug darauf umgestellt.)
# 'wasm-unsafe-eval' erlaubt nur das Übersetzen von WebAssembly (für die Handerkennung), kein eval() für JavaScript.
# Fremde Ziele gibt es nur je Seite (CONNECT_SEITEN, CONNECT_ERLAUBT), nie für alle: die Weltkarte lädt so ihre Kacheln.
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
       "frame-src 'none'; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

SCHUTZ_KOPF = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", CSP),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(self), microphone=(self), geolocation=(self), display-capture=(self), "
                           "payment=(), usb=(), serial=(), bluetooth=(), hid=()"),
)

# Plugins may allow extra connect-src targets for their own pages only: {"/plugins/<id>/": ("wss://…",)}.
# Registered in the plugin's einrichten(), so it only applies while the plugin is active.
CONNECT_ERLAUBT = {}
# Single core files a plugin (plugin.json "zentrale") or the world map module extends: {"/exact/path": function() ->
# targets}. The path must match exactly, never as a prefix ("/" would cover everything). The function is asked on every
# request and returns nothing once the plugin is switched off (map: with "Strikt lokal").
CONNECT_SEITEN = {}


def schutz_kopf(pfad):
    ziele = []
    for praefix, erlaubt in CONNECT_ERLAUBT.items():
        if pfad.startswith(praefix) and ".." not in pfad and "%" not in pfad:
            ziele.extend(erlaubt)
            break
    if pfad in CONNECT_SEITEN:
        ziele.extend(CONNECT_SEITEN[pfad]())
    if not ziele:
        return SCHUTZ_KOPF
    csp = CSP.replace("connect-src 'self'", "connect-src 'self' " + " ".join(ziele))
    return tuple((k, csp if k == "Content-Security-Policy" else v) for k, v in SCHUTZ_KOPF)


class Abgewiesen(Exception):
    def __init__(self, code, grund):
        Exception.__init__(self, grund)
        self.code, self.grund = code, grund


def gleich(a, b):
    """Vergleich in konstanter Zeit (für Schlüssel und Codes)."""
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def host_ok(host, port):
    host = (host or "").strip().lower()
    for name in LOKALE_NAMEN:
        if host == "%s:%d" % (name, port):
            return True
    return False


def heimnetz_ip(ip):
    """Nur Adressen, die nicht im Internet liegen: Heimnetz, Tailscale (100.64/10), Link-local, dieser PC."""
    try:
        a = ipaddress.ip_address((ip or "").split("%", 1)[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return not a.is_global and not a.is_multicast and not a.is_unspecified and not a.is_reserved


def pruefen(client_ip, kopf, port, api, schreibend, heimnetz=None):
    """Wirft Abgewiesen, wenn die Anfrage nicht durchdarf. kopf: Mapping der Kopfzeilen.
    heimnetz: None für den Zugang „nur dieser PC“, sonst eine Funktion host_erlaubt(host) des HTTPS-Zugangs."""
    hosts = kopf.get_all("Host") if hasattr(kopf, "get_all") else [kopf.get("Host")]
    if heimnetz is None:
        if client_ip not in LOKALE_IPS:
            raise Abgewiesen(403, "Nur vom eigenen Rechner erreichbar.")
        if not hosts or len(hosts) != 1 or not host_ok(hosts[0], port):
            raise Abgewiesen(403, "Falsche Adresse. Bitte Jarvis über http://localhost:%d öffnen." % port)
        schema = "http://"
    else:
        if not heimnetz_ip(client_ip):
            raise Abgewiesen(403, "Nur aus dem Heimnetz erreichbar.")
        if not hosts or len(hosts) != 1 or not heimnetz(hosts[0].strip().lower()):
            raise Abgewiesen(403, "Unbekannte Adresse. Bitte die Adresse nutzen, die Jarvis am PC anzeigt.")
        schema = "https://"
    host = hosts[0].strip().lower()
    origin = kopf.get("Origin")
    if origin is not None and origin.strip().lower() != schema + host:
        raise Abgewiesen(403, "Anfrage von einer fremden Seite abgewiesen.")
    seite = (kopf.get("Sec-Fetch-Site") or "").strip().lower()
    if api and seite in ("cross-site", "same-site"):
        raise Abgewiesen(403, "Anfrage von einer fremden Seite abgewiesen.")
    if schreibend:
        if kopf.get("X-Jarvis") != "1":
            raise Abgewiesen(403, "Schreibende Anfragen brauchen den Kopfzeilen-Eintrag X-Jarvis: 1.")
        art = (kopf.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if art != "application/json":
            raise Abgewiesen(415, "Nur JSON.")
