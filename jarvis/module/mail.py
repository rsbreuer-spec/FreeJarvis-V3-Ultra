# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul mail: E-Mails lesen und Entwürfe speichern (IMAP). NIE senden. Standardmäßig aus.

Einrichten: IMAP-Server, Benutzer und App-Passwort (z. B. bei Gmail: Google-Konto -> Sicherheit -> App-Passwörter).

Sicherheit und Datenschutz:
- Es gibt keine Sende-Funktion. Entwürfe landen im Ordner „Entwürfe“; abschicken musst du selbst.
- Jeder Entwurf braucht deinen Klick (Freigabe-Karte zeigt Empfänger, Betreff und Text). Ohne Mensch (Zeitplan):
  abgelehnt.
- Mails werden nur gelesen, nichts wird als gelesen markiert (BODY.PEEK, readonly).
- Mail-Inhalte sind FREMDER TEXT: Sie werden markiert, und danach braucht jede PC-Aktion einen Klick.
- Mail-Inhalte gehen nicht an eine Cloud-KI, außer du erlaubst es („Mails an Cloud-KI“). Die Mail-Werkzeuge werden
  einer Cloud-Mission sonst gar nicht angeboten.
- Verbindung ins Internet nur verschlüsselt (IMAPS). Unverschlüsselt nur zu Servern auf diesem PC oder im Heimnetz.
- Bei „Strikt lokal“ nur ein Mailserver auf diesem PC oder im Heimnetz.
"""
import email
import email.header
import email.message
import email.utils
import html as htmllib
import imaplib
import re
import ssl
import time
import urllib.parse

from jarvis.agenten.werkzeuge import Werkzeug, WerkzeugFehler, registrieren
from jarvis.kern import netz
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import JarvisFehler

NAME = "mail"
TITEL = "Mail"
G = "mail"
OPTIONEN = [
    Option("mail_an", "bool", False, G, "Mail",
           "An: Jarvis darf deine Mails lesen und Antworten als Entwurf speichern. Verschicken kann er nie, das machst "
           "du selbst."),
    Option("mail_server", "text", "imap.gmail.com", G, "Server zum Abholen der Mails (IMAP)",
           "Steht in der Hilfe deines Mail-Anbieters unter „IMAP“, z. B. imap.gmx.net oder imap.web.de.",
           max_laenge=200),
    Option("mail_port", "int", 993, G, "Anschlussnummer (Port)", "Fast immer 993.", minimum=1, maximum=65535),
    Option("mail_ssl", "bool", True, G, "Verschlüsselte Verbindung",
           "Anlassen. Ins Internet verbindet sich Jarvis nur verschlüsselt."),
    Option("mail_benutzer", "text", "", G, "Deine Mail-Adresse", "Die vollständige Adresse, z. B. name@gmail.com.",
           max_laenge=200),
    Option("mail_passwort", "text", "", G, "App-Passwort",
           "Ein eigenes Passwort nur für Jarvis, nicht dein normales Kennwort. Du erzeugst es bei deinem Mail-Anbieter "
           "und kannst es dort jederzeit löschen. Es bleibt auf diesem PC.", geheim=True, max_laenge=200),
    Option("mail_cloud", "bool", False, "datenschutz", "Mails an Cloud-KI",
           "Aus: Den Inhalt deiner Mails bekommt nur die lokale KI. An: Auch eine KI aus dem Internet (Gemini, ChatGPT, "
           "Claude) darf ihn lesen."),
]
UID_RE = re.compile(r"^\d{1,12}$")
ADRESSE_RE = re.compile(r"^[^@\s<>\"',;]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


class MailFehler(Exception):
    pass


def _kopf(v):
    try:
        return str(email.header.make_header(email.header.decode_header(v or ""))).replace("\r", " ").replace("\n", " ").strip()
    except Exception:
        return str(v or "")[:200]


def _text(m, grenze=4000):
    plain = html = None
    for teil in (m.walk() if m.is_multipart() else [m]):
        if teil.get_content_disposition() == "attachment":
            continue
        art = teil.get_content_type()
        if art in ("text/plain", "text/html"):
            try:
                t = teil.get_payload(decode=True).decode(teil.get_content_charset() or "utf-8", "replace")
            except Exception:
                continue
            if art == "text/plain" and plain is None:
                plain = t
            elif art == "text/html" and html is None:
                html = t
    if plain is None and html:
        h = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
        plain = htmllib.unescape(re.sub(r"(?s)<[^>]+>", " ", h))
    plain = re.sub(r"[ \t]+", " ", plain or "")
    return re.sub(r"\n\s*\n+", "\n\n", plain).strip()[:grenze]


def suchbegriff(t):
    """Nur harmlose Zeichen in die IMAP-Suche (keine Anführungszeichen, Klammern, Steuerzeichen)."""
    return re.sub(r"[^\w@.\- äöüÄÖÜß]", "", str(t or ""))[:60].strip()


class Mail(object):
    def __init__(self, app):
        self.app = app

    def pruefen(self, s):
        if not s.get("mail_an"):
            raise MailFehler("Mail ist ausgeschaltet.")
        if not s.get("mail_server") or not s.get("mail_benutzer") or not s.get("mail_passwort"):
            raise MailFehler("Für Mail fehlen Server, Benutzer oder App-Passwort.")
        arten = netz.einstufen("imap://%s:%d" % (s["mail_server"], s["mail_port"]))
        draussen = netz.INTERNET in arten or netz.GESPERRT in arten
        if draussen and s.get("strikt_lokal"):
            raise MailFehler("Strikt lokal ist an, der Mailserver liegt im Internet.")
        if draussen and not s.get("mail_ssl"):
            raise MailFehler("Ins Internet nur verschlüsselt. Bitte SSL einschalten (meist Port 993).")

    def verbinden(self, s):
        """Eine angemeldete IMAP-Verbindung. (In Tests ersetzt.)"""
        self.pruefen(s)
        if s.get("mail_ssl"):
            c = imaplib.IMAP4_SSL(s["mail_server"], s["mail_port"], ssl_context=ssl.create_default_context(), timeout=25)
        else:
            c = imaplib.IMAP4(s["mail_server"], s["mail_port"], timeout=25)
        c.login(s["mail_benutzer"], s["mail_passwort"])
        return c

    def _mit(self, fn):
        s = self.app.einstellungen.alle()
        try:
            c = self.verbinden(s)
        except MailFehler:
            raise
        except imaplib.IMAP4.error:
            raise MailFehler("Anmeldung abgelehnt. Stimmen Benutzer und App-Passwort?")
        except (OSError, ssl.SSLError):
            raise MailFehler("Mailserver nicht erreichbar.")
        try:
            return fn(c, s)
        except imaplib.IMAP4.error as e:
            raise MailFehler("Mailserver meldet einen Fehler (%s)." % str(e)[:80])
        finally:
            try:
                c.logout()
            except Exception:
                pass

    def liste(self, anzahl=8, nur_ungelesen=False, suche=""):
        n = max(1, min(15, int(anzahl or 8)))
        suche = suchbegriff(suche)

        def fn(c, s):
            c.select("INBOX", readonly=True)
            krit = ["UNSEEN" if nur_ungelesen else "ALL"]
            if suche:
                krit += ["TEXT", '"%s"' % suche]
                typ, d = c.uid("SEARCH", "CHARSET", "UTF-8", *krit)
            else:
                typ, d = c.uid("SEARCH", *krit)
            uids = (d[0] or b"").split()[-n:][::-1]
            out = []
            for u in uids:
                if not UID_RE.match(u.decode("ascii", "replace")):
                    continue
                typ, md = c.uid("FETCH", u, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                roh = next((x[1] for x in md if isinstance(x, tuple)), b"")
                m = email.message_from_bytes(roh)
                out.append({"id": u.decode(), "von": _kopf(m["From"])[:80], "betreff": _kopf(m["Subject"])[:120],
                            "datum": _kopf(m["Date"])[:40]})
            return out
        return self._mit(fn)

    def lesen(self, uid):
        uid = str(uid or "").strip()
        if not UID_RE.match(uid):
            raise MailFehler("Ungültige Mail-Kennung.")

        def fn(c, s):
            c.select("INBOX", readonly=True)
            typ, md = c.uid("FETCH", uid.encode(), "(BODY.PEEK[])")
            roh = next((x[1] for x in md if isinstance(x, tuple)), None)
            if not roh:
                raise MailFehler("Mail nicht gefunden.")
            m = email.message_from_bytes(roh)
            return {"von": _kopf(m["From"]), "betreff": _kopf(m["Subject"]), "datum": _kopf(m["Date"]), "text": _text(m)}
        return self._mit(fn)

    def entwurf(self, text, an="", betreff="", antwort_auf=""):
        antwort_auf = str(antwort_auf or "").strip()
        if antwort_auf and not UID_RE.match(antwort_auf):
            raise MailFehler("Ungültige Mail-Kennung.")

        def fn(c, s):
            ziel, sj, ref = str(an or "").strip(), str(betreff or "").strip(), None
            if antwort_auf:
                c.select("INBOX", readonly=True)
                typ, md = c.uid("FETCH", antwort_auf.encode(), "(BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO SUBJECT MESSAGE-ID)])")
                orig = email.message_from_bytes(next((x[1] for x in md if isinstance(x, tuple)), b""))
                ziel = ziel or email.utils.parseaddr(orig["Reply-To"] or orig["From"] or "")[1]
                o = _kopf(orig["Subject"])
                sj = sj or (o if o.lower().startswith("re:") else "Re: " + o)
                ref = (orig["Message-ID"] or "").strip() or None
            if ziel and not ADRESSE_RE.match(ziel):
                raise MailFehler("Ungültige Empfänger-Adresse.")
            m = email.message.EmailMessage()
            m["From"], m["Subject"] = s["mail_benutzer"], (sj or "(ohne Betreff)")[:200].replace("\n", " ").replace("\r", " ")
            if ziel:
                m["To"] = ziel
            m["Date"] = email.utils.formatdate(localtime=True)
            if ref and re.match(r"^<[^<>\s]{1,300}>$", ref):
                m["In-Reply-To"] = m["References"] = ref
            m.set_content(str(text or "")[:20000])
            ordner = self._entwuerfe(c)
            typ, _ = c.append('"%s"' % ordner.replace('"', ""), "\\Draft", imaplib.Time2Internaldate(time.time()), m.as_bytes())
            if typ != "OK":
                raise MailFehler("Entwurf konnte nicht gespeichert werden.")
            return {"an": ziel, "betreff": m["Subject"], "ordner": ordner}
        return self._mit(fn)

    @staticmethod
    def _entwuerfe(c):
        typ, lst = c.list()
        for l in lst or []:
            zeile = l.decode("utf-8", "replace") if isinstance(l, bytes) else str(l)
            if "\\Drafts" in zeile:
                m = re.search(r'"([^"]*)"\s*$', zeile) or re.search(r"(\S+)\s*$", zeile)
                if m:
                    return m.group(1)
        return "Drafts"


def _mail(ktx):
    return ktx.app.dienste["mail"]


def _verfuegbar(ktx):
    s = ktx.s
    return bool(s.get("mail_an") and (not ktx.cloud or s.get("mail_cloud")) and "mail" in ktx.app.dienste)


def _w_liste(ktx, a):
    try:
        mails = _mail(ktx).liste(a.get("anzahl") or 8, (a.get("nur_ungelesen") or "").lower() in ("1", "ja", "true"),
                                 a.get("suche") or "")
    except MailFehler as e:
        raise WerkzeugFehler(str(e))
    return "Posteingang:\n" + ("\n".join("- id %s | %s | %s | %s" % (m["id"], m["datum"], m["von"], m["betreff"]) for m in mails)
                               or "(keine Mails)")


def _w_lesen(ktx, a):
    try:
        m = _mail(ktx).lesen(a.get("id"))
    except MailFehler as e:
        raise WerkzeugFehler(str(e))
    return "Mail von %s, %s, Betreff: %s\n%s" % (m["von"], m["datum"], m["betreff"], m["text"])


def _w_entwurf(ktx, a):
    try:
        r = _mail(ktx).entwurf(a.get("text"), a.get("an"), a.get("betreff"), a.get("antwort_auf"))
    except MailFehler as e:
        raise WerkzeugFehler(str(e))
    return "ERFOLGREICH: Entwurf an %s (%s) im Ordner %s gespeichert. Nicht gesendet." % (r["an"] or "(ohne Empfänger)",
                                                                                     r["betreff"], r["ordner"])


registrieren(Werkzeug("mail_liste", "Listet die neuesten Mails (id, Datum, Absender, Betreff). Markiert nichts als gelesen.",
                      {"anzahl": "1 bis 15", "nur_ungelesen": "ja/nein", "suche": "optional: Absender oder Stichwort"},
                      _w_liste, "lesen", fremd=True, nur_lokal=True, verfuegbar=_verfuegbar))
registrieren(Werkzeug("mail_lesen", "Liest den Text einer Mail (id aus mail_liste).", {"id": "id der Mail"},
                      _w_lesen, "lesen", pflicht=("id",), fremd=True, nur_lokal=True, verfuegbar=_verfuegbar))
registrieren(Werkzeug("mail_entwurf", "Speichert einen Entwurf im Ordner Entwürfe. SENDET NICHT. Braucht einen Klick.",
                      {"text": "Text der Mail", "an": "Empfänger (optional bei Antwort)", "betreff": "Betreff (optional)",
                       "antwort_auf": "id der Mail, auf die geantwortet wird (optional)"},
                      _w_entwurf, "kritisch", pflicht=("text",), nur_lokal=True, verfuegbar=_verfuegbar))


def einrichten(app):
    m = Mail(app)
    app.dienste["mail"] = m

    def liste(a):
        try:
            return {"ok": True, "mails": m.liste(int(a.query.get("anzahl") or 8) if (a.query.get("anzahl") or "8").isdigit() else 8,
                                                 a.query.get("ungelesen") == "1", a.query.get("suche") or "")}
        except MailFehler as e:
            raise JarvisFehler(409, str(e))

    def testen(a):
        try:
            m.liste(1)
            return {"ok": True, "text": "Verbunden."}
        except MailFehler as e:
            return {"ok": False, "text": str(e)}

    app.route("GET", "/api/mail", liste)
    app.route("POST", "/api/mail/testen", testen)
