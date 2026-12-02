# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul chat: Gespräche mit Jarvis.

Der Verlauf liegt auf dem Server (daten/gespraeche/), nicht im Browser. Jede Nachricht trägt, wo sie war:
  ort = "lokal"  -> hat PC und Heimnetz nie verlassen
  ort = "cloud"  -> wurde an eine Cloud-KI geschickt bzw. kam von ihr
Eine Cloud-KI bekommt als Verlauf nur Nachrichten mit ort = "cloud". Lokale Gespräche, von der Privat-Weiche
umgeleitete Nachrichten und Befehle ohne KI bleiben also auf dem PC, auch wenn man später zu Claude wechselt.
(2.1 hat das mit Prüfsummen über den Browser-Verlauf gelöst. Jetzt entscheidet allein der Server.)

Ablauf einer Nachricht:
  1. Befehle ohne KI: Merk dir / Vergiss, Home Assistant
  2. Bot direkt angesprochen (@Name): der Bot antwortet
  3. Strikt lokal: Cloud-Anbieter wird durch lokale KI ersetzt oder es wird nichts gesendet
  4. Privat-Weiche: private Daten -> lokale KI, sonst nichts senden
  5. Befehle: PC, Timer, Webseite, Wetter, System, Briefing, Routinen (Sparmodus: Antwort ohne KI)
  6. Kostenlimit
  7. KI fragen (mit Websuche, wenn an), Antwort als Strom, Verbrauch buchen. Ist Gemini ausgelastet oder am Limit,
     antwortet die lokale KI (Einstellung „gemini_rueckfall“)
     danach: [suche: …] einmal suchen und neu fragen, [pc: …] bis zu 4 Schritte, [merken: …], [bot: …] abgeben
Fremder Text (Suchtreffer, Dateiinhalte) macht die Runde „fremd“: Danach braucht jede PC-Aktion eine Freigabe.
"""
import datetime
import os
import re
import threading
import uuid

from jarvis.ki import anbieter, denken, privat, prompt, sprachweg
from jarvis.ki.filter import Filter
from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.kern.http import Abgebrochen, JarvisFehler
from jarvis.module import befehle as befehle_mod
from jarvis.module import kette as kette_mod
from jarvis.module.pc import beschreibung as pc_beschreibung

NAME = "chat"
TITEL = "Chat"
OPTIONEN = [
    Option("chat_speichern", "bool", True, "datenschutz", "Gespräche speichern",
           "Aus: Gespräche liegen nur im Arbeitsspeicher und sind nach einem Neustart weg."),
    Option("chat_wissen_cloud", "bool", False, "datenschutz", "Gedächtnis an Cloud-Modelle im Chat geben",
           "Achtung, das wird ins Internet geschickt: Antwortet im Chat Gemini, OpenRouter oder Claude, bekommt das "
           "Modell dein Kurzprofil, die zur Frage passenden Notizen, den Projektüberblick (Namen und Zahl offener "
           "Aufgaben) und bei einer Frage nach einem Projekt dessen Stand. Als privat markierte oder erkannte Notizen "
           "und Zugangsdaten bleiben auf dem PC."),
    Option("gemini_rueckfall", "bool", True, "ki", "Bei vollem Gemini lokal antworten",
           "Ist Gemini ausgelastet oder dein Anfragelimit erreicht, antwortet die lokale KI (z. B. Bonsai), wenn sie "
           "läuft. Jarvis sagt das dazu."),
]
CHAT_WISSEN = ("gemini", "openrouter", "claude")       # the cloud models "chat_wissen_cloud" is about
ID_RE = re.compile(r"^[0-9a-f]{32}$")
FAEHIGKEIT_RE = re.compile(r"^\s*(?:fähigkeit|faehigkeit|skill)\s*:\s*(.+)$", re.I | re.S)
MISSION_RE = re.compile(r"^\s*(?:mission|auftrag)\s*:\s*(.+)$", re.I | re.S)
MAX_TEXT = 6000
MAX_NACHRICHTEN = 400


class Gespraeche(object):
    def __init__(self, app):
        self.app = app
        self.ordner = os.path.join(app.daten, "gespraeche")
        self.fluechtig = {}
        # new conversations until their first save: a second question may name one while the first still waits for the
        # model (that gave "Gespräch nicht gefunden." when Bonsai was waking up and Gemini Live asked again)
        self.offen = {}
        self.neue_zf = {}               # summaries written since start: a running request must not overwrite them
        self.sperre = threading.RLock()

    def _speichern_an(self):
        return self.app.einstellungen.wert("chat_speichern")

    def _pfad(self, gid):
        if not ID_RE.match(gid or ""):
            raise JarvisFehler(400, "Ungültige Gesprächs-Kennung.")
        return os.path.join(self.ordner, gid + ".json")

    def laden(self, gid):
        with self.sperre:
            if gid in self.fluechtig:
                return self.fluechtig[gid]
            if gid in self.offen:
                return self.offen[gid]
            d = dateien.json_lesen(self._pfad(gid), None, protokoll.fehler)
            if not isinstance(d, dict) or not isinstance(d.get("nachrichten"), list):
                return None
            return d

    def neu(self):
        jetzt = datetime.datetime.now().isoformat(timespec="seconds")
        g = {"id": uuid.uuid4().hex, "titel": "", "erstellt": jetzt, "nachrichten": []}
        with self.sperre:
            self.offen[g["id"]] = g
        return g

    def speichern(self, g):
        g["nachrichten"] = g["nachrichten"][-MAX_NACHRICHTEN:]
        g["geaendert"] = datetime.datetime.now().isoformat(timespec="seconds")
        with self.sperre:
            self.offen.pop(g["id"], None)
            if g["id"] in self.neue_zf:
                g.setdefault("zusammenfassung", {}).update(self.neue_zf[g["id"]])
            if self._speichern_an():
                self.fluechtig.pop(g["id"], None)
                os.makedirs(self.ordner, exist_ok=True)
                dateien.json_schreiben(self._pfad(g["id"]), g)
            else:
                self.fluechtig[g["id"]] = g

    def zusammenfassung(self, g, sicht):
        """Summary of the older part as {"text", "bis"}. sicht "lokal" covers all messages, "cloud" only cloud ones."""
        with self.sperre:
            return self.neue_zf.get(g["id"], {}).get(sicht) or (g.get("zusammenfassung") or {}).get(sicht) or {}

    def zusammenfassung_setzen(self, gid, sicht, eintrag):
        with self.sperre:
            g = self.laden(gid)
            if g is None:
                return                      # deleted in the meantime: must not come back
            self.neue_zf.setdefault(gid, {})[sicht] = eintrag
            g.setdefault("zusammenfassung", {})[sicht] = eintrag
            if gid not in self.fluechtig and self._speichern_an():
                dateien.json_schreiben(self._pfad(gid), g)

    def liste(self):
        out = []
        with self.sperre:
            namen = os.listdir(self.ordner) if os.path.isdir(self.ordner) else []
            for n in namen:
                gid = n[:-5]
                if n.endswith(".json") and ID_RE.match(gid):
                    g = self.laden(gid)
                    if g:
                        out.append({"id": gid, "titel": g.get("titel", ""), "geaendert": g.get("geaendert", "")})
            for g in self.fluechtig.values():
                out.append({"id": g["id"], "titel": g.get("titel", ""), "geaendert": g.get("geaendert", "")})
        return sorted(out, key=lambda x: x["geaendert"], reverse=True)

    def loeschen(self, gid):
        with self.sperre:
            self.fluechtig.pop(gid, None)
            self.offen.pop(gid, None)
            self.neue_zf.pop(gid, None)
            try:
                os.remove(self._pfad(gid))
                return True
            except FileNotFoundError:
                return False


def nachricht(rolle, text, ort="lokal", **extra):
    m = {"rolle": rolle, "text": text, "zeit": datetime.datetime.now().isoformat(timespec="seconds"), "ort": ort}
    m.update(extra)
    return m


class Zusammenfasser(object):
    """Summarizes what the history cut drops, in the background after an answer, so no question has to wait for it.

    Privacy: there are two separate summaries. "cloud" is built only from messages that were in the cloud anyway.
    "lokal" is built from everything, only by a local model, and no cloud request ever reads it."""

    def __init__(self, app, gs):
        self.app, self.gs = app, gs
        self.laufend = {}
        self.sperre = threading.Lock()

    def anstossen(self, s, a, modell, cloud, g, n):
        """Starts a summary if the next question will drop a whole stage that is not covered yet."""
        if not s.get("verlauf_zusammenfassen"):
            return
        sicht = "cloud" if cloud else "lokal"
        bisher = [m for m in g["nachrichten"] if m.get("ort") == "cloud"] if cloud else g["nachrichten"]
        weg = prompt.teilen(bisher + [nachricht("user", "…")], n)[0]
        alt = self.gs.zusammenfassung(g, sicht)
        neu = prompt.neu_seit(weg, alt.get("bis"))
        if len(neu) < prompt.stufe(n):
            return
        schluessel = (g["id"], sicht)
        with self.sperre:
            if schluessel in self.laufend:
                return
            t = threading.Thread(target=self._arbeiten, daemon=True, name="jarvis-zusammenfassung",
                                 args=(schluessel, dict(s), a, modell, cloud, alt.get("text") or "", neu))
            self.laufend[schluessel] = t
            t.start()

    def _arbeiten(self, schluessel, s, a, modell, cloud, alt, neu):
        try:
            s.update(_maxtok=1000, _claude_websuche=False, denken="aus")
            if not cloud:
                s["strikt_lokal"] = True    # contains local messages: the network layer refuses any internet address
            kosten = self.app.dienste.get("kosten")
            if cloud and kosten and kosten.sperre_grund(a, modell):
                return
            msgs = prompt.zusammenfassung_auftrag(alt, neu)
            z, filt, teile = {}, Filter(), []
            gen = anbieter.stream(s, a, modell, prompt.ZUSAMMENFASSEN, msgs, z)
            try:
                for stueck in gen:
                    teile.append(filt(stueck))
                teile.append(filt("", ende=True))
            finally:
                gen.close()
                if kosten:
                    if not z.get("ein") and not z.get("aus"):
                        z.update(ein=int((len(prompt.ZUSAMMENFASSEN) + len(msgs[0]["content"])) / 3.5),
                                 aus=int(len("".join(teile)) / 3.5), geschaetzt=True)
                    kosten.buchen(a, modell, z, cloud)
            text = "".join(teile).strip()[:prompt.ZUSAMMENFASSUNG_MAX]
            if text:
                self.gs.zusammenfassung_setzen(schluessel[0], schluessel[1], {"text": text, "bis": neu[-1]["marke"]})
        except (anbieter.KIFehler, OSError) as e:      # the chat goes on without it, next answer tries again
            protokoll.fehler("Zusammenfassung fehlgeschlagen: %s" % e)
        finally:
            with self.sperre:
                self.laufend.pop(schluessel, None)

    def warten(self, zeit=10):
        with self.sperre:
            threads = list(self.laufend.values())
        for t in threads:
            t.join(zeit)


def einrichten(app):
    gs = Gespraeche(app)
    app.dienste["gespraeche"] = gs
    app.dienste["zusammenfassung"] = Zusammenfasser(app, gs)

    def chat(a):
        text = a.daten.get("text")
        if not isinstance(text, str) or not text.strip():
            raise JarvisFehler(400, "Leere Nachricht.")
        text = text.strip()
        if len(text) > MAX_TEXT:
            raise JarvisFehler(400, "Nachricht zu lang (höchstens %d Zeichen)." % MAX_TEXT)
        gid = a.daten.get("gespraech")
        g = None
        if gid is not None:
            if not isinstance(gid, str):
                raise JarvisFehler(400, "Ungültige Gesprächs-Kennung.")
            g = gs.laden(gid)
            if g is None:
                raise JarvisFehler(404, "Gespräch nicht gefunden.")
        g = g or gs.neu()
        erzwingen = a.daten.get("erzwingen_cloud") is True
        senden = a.strom()
        try:
            gespraech_fuehren(app, gs, g, text, erzwingen, senden, am_pc=a.geraet is None,
                              gesprochen=a.daten.get("gesprochen") is True,
                              mund=a.daten.get("mund") if isinstance(a.daten.get("mund"), str) else "",
                              kette=a.daten.get("kette") if kette_mod.gueltig(a.daten.get("kette")) else "")
        except Abgebrochen:
            pass
        finally:
            with gs.sperre:
                gs.offen.pop(g["id"], None)         # never saved (an error): it must not stay in memory
        return None

    def verlauf(a):
        g = gs.laden(a.query.get("id") or "")
        if g is None:
            raise JarvisFehler(404, "Gespräch nicht gefunden.")
        return {"ok": True, "gespraech": g}

    def loeschen(a):
        if a.daten.get("alle") is True:
            n = sum(1 for e in gs.liste() if gs.loeschen(e["id"]))
            return {"ok": True, "geloescht": n}
        gid = a.daten.get("id")
        if not isinstance(gid, str):
            raise JarvisFehler(400, "Ungültige Gesprächs-Kennung.")
        return {"ok": True, "geloescht": int(gs.loeschen(gid))}

    app.route("POST", "/api/chat", chat)
    app.route("GET", "/api/chat/gespraeche", lambda a: {"ok": True, "gespraeche": gs.liste()})
    app.route("GET", "/api/chat/verlauf", verlauf)
    app.route("POST", "/api/chat/loeschen", loeschen)
    app.dienste["vorwaerm_prompt"] = lambda s: lokaler_prompt(app, s)


def lokaler_prompt(app, s):
    """Die Anweisungen, die eine gewöhnliche lokale Nachricht bekommt – genauso gebaut wie in gespraech_fuehren.
    Das Vorwärmen schickt sie einmal an Ollama. Ollama merkt sich den Anfang, und die erste echte Frage muss ihn
    nicht mehr lesen (gemessen: erstes Wort nach 0,2 statt 2,9 s)."""
    ged, team, pc, suche = (app.dienste.get(k) for k in ("gedaechtnis", "bots", "pc", "websuche"))
    mem = (ged.fuer_ki(s, s.get("anbieter"), False)[0] if ged else "")
    sichtbar = [b for b in (team.aktive() if team else []) if not team.ist_cloud(s, b)]
    art = "marke" if suche and suche.searx_an(s) else ""
    return prompt.system(s, mem, [], team=sichtbar, delegieren=bool(s.get("bot_delegieren")), suche=art,
                         pc_text=pc.prompt(s) if pc and s.get("pc_an") else "")


def cloud_zum_denken(s, kosten, frage, vorher):
    """Setting "denken_cloud": (provider, model) of the cloud AI that answers this message instead of local thinking,
    None if it stays local. Unlike the privacy switch this is never skipped: a conversation in which anything looks
    private stays local."""
    if not (s.get("denken_cloud") and s.get("denken") == "auto" and s.get("_anlass")) or s.get("strikt_lokal"):
        return None
    a, modell = s.get("denken_cloud_anbieter"), (s.get("denken_cloud_modell") or "").strip()
    if not modell or not s.get("%s_key" % a):
        return None
    for m in vorher + [frage]:
        if m.get("rolle") == "user" and (m.get("privat") or privat.erkennen(m.get("text"), s.get("privat_woerter"))):
            return None
    if kosten:
        if a == "openrouter" and s.get("kosten_limit") and not anbieter.openrouter_preis(modell):
            anbieter.modelle_openrouter(s)                # the limit needs the price, which comes with the model list
        if kosten.sperre_grund(a, modell):
            return None
    return a, modell


def gespraech_fuehren(app, gs, g, text, erzwingen, senden, am_pc=False, gesprochen=False, mund="", kette=""):
    """am_pc: the message was typed or spoken in the page on this PC. Only then may the AI ask for a camera picture
    (never for a paired device or a schedule). gesprochen: the question was spoken and the answer is read out, so it
    gets the length of a conversation (prompt.LAENGE "gespraech") whatever the setting "antwortlaenge" says.
    kette: id of a chain conversation (jarvis/module/kette.py): its text model thinks, in the tone of a Live call, and
    the tokens are booked to it."""
    s = app.einstellungen.alle()
    fr = app.dienste.get("fragerunde")
    if fr:
        roh = senden

        def senden(e):                 # a question round waits for an answer: the voice allows longer pauses
            return roh(dict(e, fragerunde=True) if e.get("t") == "fertig" and fr.aktiv() else e)
    if gesprochen:
        s["antwortlaenge"] = "gespraech"
    kette = kette if gesprochen else ""                  # only spoken questions belong to a chain conversation
    s["_anlass"] = denken.anlass(text)                    # "auto": think about this message? (bots see it too)
    kosten = app.dienste.get("kosten")
    ged = app.dienste.get("gedaechtnis")
    team = app.dienste.get("bots")
    befehle = app.dienste.get("befehle")
    ha = app.dienste.get("homeassistant")
    pc = app.dienste.get("pc")
    suche = app.dienste.get("websuche")
    n = 8 if s.get("sparmodus") else 20
    vorher = list(g["nachrichten"])
    frage = nachricht("user", text)
    g["nachrichten"].append(frage)
    if not g.get("titel"):
        g["titel"] = text[:60]
    senden({"t": "gespraech", "id": g["id"], "titel": g["titel"]})

    def fertig_ohne_ki(antwort, **extra):
        g["nachrichten"].append(nachricht("assistant", antwort, ohne_ki=True, **extra))
        gs.speichern(g)
        senden({"t": "delta", "text": antwort})
        senden({"t": "fertig", "text": antwort, "index": len(g["nachrichten"]) - 1})

    def abbruch(meldung, **extra):
        gs.speichern(g)
        senden(dict({"t": "fehler", "text": meldung}, **extra))

    # 1. Befehle ohne KI: Gedächtnis
    if ged:
        b = ged.befehl(text)
        if b:
            senden(b[1])
            return fertig_ohne_ki(b[0])

    # 1'. Fragerunde: start, "Stopp" and the "yes" to the summary need no AI; "" = the AI goes on with the round
    fr = app.dienste.get("fragerunde")
    if fr:
        antwort = fr.eingang(s, text, ged, senden)
        if antwort:
            return fertig_ohne_ki(antwort)

    # 1a. Room watcher (plugin anwesenheit): "Wächter an", "Privatmodus" switch the camera. Only from this PC
    anwesenheit = app.dienste.get("anwesenheit")
    if anwesenheit and am_pc:
        antwort = anwesenheit.befehl(text)
        if antwort:
            return fertig_ohne_ki(antwort)

    # 1a2. Mail bot (plugin mailbot): "Räum mein Postfach auf" shows the preview in its window. Only from this PC
    mailbot = app.dienste.get("mailbot")
    if mailbot and am_pc:
        antwort = mailbot.command(text)
        if antwort:
            senden({"t": "aktion", "typ": "mailbot_zeigen"})
            return fertig_ohne_ki(antwort)

    # 1a3. Calls (plugin videoanruf): "Ruf Daniel per Video an" and the user's own "Ja" to its question, before any AI
    # sees it. Only from this PC
    videoanruf = app.dienste.get("videoanruf")
    if videoanruf and am_pc:
        antwort = videoanruf.befehl(text, senden)
        if antwort:
            senden({"t": "aktion", "typ": "videoanruf"})
            return fertig_ohne_ki(antwort)

    # 1b. Home Assistant: "Schalte das Licht an" läuft direkt, ohne KI. Die KI selbst kann nichts schalten.
    if ha:
        h = ha.befehl(text, s)
        if h:
            senden({"t": "aktion", "typ": "ha", "ok": h[0], "text": "Home Assistant", "info": h[1]})
            return fertig_ohne_ki(h[1])

    # 1c. Mission: "Mission: …" oder "Auftrag: …" arbeitet Jarvis als Agent mit Werkzeugen ab (eigene Weiche drin)
    missionen = app.dienste.get("missionen")
    faehigkeiten = app.dienste.get("faehigkeiten")
    mm = MISSION_RE.match(text) if missionen else None
    fm = FAEHIGKEIT_RE.match(text) if faehigkeiten and missionen else None
    if fm:
        f, zusatz = faehigkeiten.finden(fm.group(1))
        if f is None:
            namen = ", ".join(x["name"] for x in faehigkeiten.alle()) or "noch keine"
            return fertig_ohne_ki("Diese Fähigkeit kenne ich nicht. Gespeichert: %s." % namen)
    if mm or fm:
        try:
            if fm:
                status, zusammenfassung, mcloud = faehigkeiten.ausfuehren(f, zusatz, senden, erzwingen)
            else:
                status, zusammenfassung, mcloud = missionen.fuehren(mm.group(1).strip(), senden, erzwingen)
        finally:
            gs.speichern(g)
        if mcloud:
            frage["ort"] = "cloud"
        if status != "fehler":
            g["nachrichten"].append(nachricht("assistant", zusammenfassung, "cloud" if mcloud else "lokal", mission=status))
            gs.speichern(g)
            senden({"t": "delta", "text": zusammenfassung})
            senden({"t": "fertig", "text": zusammenfassung, "index": len(g["nachrichten"]) - 1})
        return

    # 2. Bot direkt angesprochen (@Name, "Name, ...", Stichwort): der Bot antwortet selbst
    if team:
        bot, aufgabe = team.finden(text)
        if bot:
            ziel_cloud = team.ist_cloud(s, bot)
            bisher = [m for m in vorher if m.get("ort") == "cloud"] if ziel_cloud else vorher
            msgs = prompt.verlauf(bisher + [nachricht("user", aufgabe)], n=n)
            frage["bot"] = bot["name"]
            bm = MISSION_RE.match(aufgabe) if missionen else None
            if bm and bot.get("art") != "bild":
                # "@Bot Mission: …": der Bot arbeitet als Agent mit SEINER KI und NUR seinen Werkzeugen
                try:
                    status, res, bcloud = missionen.fuehren(bm.group(1).strip(), senden, erzwingen, bot=bot)
                finally:
                    gs.speichern(g)
                if status == "fehler":
                    res = None
                else:
                    senden({"t": "delta", "text": res})
            else:
                res, bcloud = team.arbeiten(s, bot, aufgabe, msgs, senden, strom=True, erzwingen=erzwingen, wie="direkt",
                                            bleibt_lokal=True)    # shown here and stored as local, never sent on
            if bcloud:
                frage["ort"] = "cloud"
            if res:
                g["nachrichten"].append(nachricht("assistant", res, "cloud" if bcloud else "lokal", bot=bot["name"]))
            gs.speichern(g)
            if res:
                senden({"t": "fertig", "text": res, "index": len(g["nachrichten"]) - 1})
            return

    # 3. Strikt lokal
    a, modell = anbieter.modell_waehlen(s)
    kette_gehirn = kette_mod.gehirn(s) if kette else None
    if kette_gehirn:                                 # the chain thinks with its own cloud model, not the header's
        a, modell = kette_gehirn
    if s.get("strikt_lokal") and anbieter.ist_cloud(s, a):
        a, modell = "ollama", anbieter.lokales_modell(s)
        if not modell:
            return abbruch("Strikt lokal ist an, aber keine lokale KI erreichbar. Es wurde nichts gesendet.")

    # 4. Privat-Weiche
    gruende = []
    if anbieter.ist_cloud(s, a) and s.get("privat_weiche") and not erzwingen:
        gruende = privat.erkennen(text, s.get("privat_woerter"))
        if gruende:
            frage["privat"] = True
            lm = anbieter.lokales_modell(s)
            if not lm:
                return abbruch("Private Daten erkannt (%s). Die lokale KI ist nicht erreichbar, deshalb habe ich nichts "
                               "an die Cloud geschickt." % ", ".join(gruende), privat=gruende)
            a, modell = "ollama", lm
            senden({"t": "privat", "weiter": "lokal", "gruende": gruende, "modell": lm})
    cloud = anbieter.ist_cloud(s, a)

    # 5. Befehle (PC, Timer, Webseite, Wetter, System, Briefing, Routinen)
    zustand = {"rein_cloud": cloud, "fremd": False}  # fremd: in dieser Runde kam Text von außen (Suche, Datei)
    pcb = pc.befehl(text, s) if pc else None
    pc_kontext = []
    if pcb:
        ergebnis = pc.aktion(s, pcb[0], pcb[1], "", senden, cloud)
        if pcb[0] in ("liste", "lesen") and ergebnis.startswith("ERFOLGREICH"):
            zustand["fremd"] = True
        pc_kontext.append("PC-AKTION (%s): %s\nBestätige kurz oder gib das Ergebnis wieder. Löse keine weitere Aktion aus."
                          % (pcb[0], ergebnis))
    erg = befehle.erkennen(text, s, ohne_webseite=bool(pcb), vorher=vorher) if befehle else None

    def teilbar(e):
        """A weather answer without AI for another place than home, in a message without private data: a cloud AI
        that takes over later may see it, so the conversation does not break. The home place stays local."""
        heimat = str(s.get("ort") or "").lower()
        return (bool(e.wetter_ort) and not e.wetter_ort.lower().startswith(heimat + ",")
                and all(a.get("typ") in ("wetter", "wetter_vorschau") for a in e.aktionen) and len(e.kontext) == 1
                and not privat.erkennen(text, s.get("privat_woerter")))
    if erg and erg.wetter_ort:
        frage["wetter_ort"] = erg.wetter_ort          # a follow-up without a place means this one
    for aktion in (erg.aktionen if erg else []):
        senden(aktion)
    if erg is not None and erg.fremd:
        zustand["fremd"] = True                       # Schlagzeilen/Videotitel: danach PC nur mit Klick
    if erg and erg.direkt:
        return fertig_ohne_ki(erg.direkt)
    if erg and erg.kurz and not pcb and len(text) <= 90 and s.get("sparmodus") and \
            befehle_mod.eigenstaendig(text, erg, vorher):
        # Sparmodus: Ein reiner Befehl braucht keine KI-Bestätigung. Spart in der Cloud Geld und ist lokal schneller
        # und verlässlicher (kleine Modelle formulieren Bestätigungen oft schief). Bezieht sich der Satz auf den
        # Verlauf, antwortet die KI, die das Gespräch kennt.
        if teilbar(erg):
            frage["teilbar"] = True
            return fertig_ohne_ki(erg.kurz, teilbar=True)
        return fertig_ohne_ki(erg.kurz)
    if not modell:
        if erg and erg.kurz:
            return fertig_ohne_ki(erg.kurz)          # keine KI erreichbar, der Befehl ist aber erledigt
        return abbruch({
            "ollama": "Kein Ollama-Modell gefunden. Läuft Ollama und ist ein Modell installiert? (ollama pull llama3.2)",
            "claude": "Kein Claude-Modell verfügbar. Ist der Schlüssel in den Einstellungen eingetragen?",
            "openai": "Kein Modell verfügbar. Sind Basis-Adresse und Schlüssel eingetragen?",
            "gemini": "Kein Gemini-Modell verfügbar. Ist der Gemini-Schlüssel eingetragen?",
            "openrouter": "Kein OpenRouter-Modell verfügbar. Ist der OpenRouter-Schlüssel eingetragen?"}[a])

    # 5b. Optional: a message worth thinking about goes to a cloud model instead. Never with a command in play, its
    # results (files, system values, headlines) would travel along.
    umgeleitet = False
    if not cloud and not pcb and not (erg and (erg.kontext or erg.aktionen)):
        ziel = cloud_zum_denken(s, kosten, frage, vorher)
        if ziel:
            (a, modell), cloud, umgeleitet = ziel, True, True
            zustand["rein_cloud"] = True

    # 6. Kostenlimit
    if cloud and kosten:
        grund = kosten.sperre_grund(a, modell)
        if grund:
            return abbruch(grund)

    # 7. KI fragen
    bisher = [m for m in vorher if m.get("ort") == "cloud" or m.get("teilbar")] if cloud else vorher
    weg, msgs = prompt.teilen(bisher + [frage], n=n)
    if weg and s.get("verlauf_zusammenfassen"):      # same view as the history: cloud never sees the local summary
        msgs = prompt.mit_zusammenfassung(msgs, gs.zusammenfassung(g, "cloud" if cloud else "lokal").get("text"))
    wissen = cloud and a in CHAT_WISSEN and bool(s.get("chat_wissen_cloud"))
    mem_ok = (not cloud) or bool(s.get("gedaechtnis_cloud")) or wissen

    def gedaechtnis_holen():    # searched with this question and the one before it, from the history this AI sees
        davor = next((m.get("text") or "" for m in reversed(bisher) if m.get("rolle") == "user"), "")
        wie = dict(s, gedaechtnis_cloud=True) if wissen else s          # private notes are filtered either way
        return ged.fuer_ki(wie, a, cloud, "%s\n%s" % (text, davor)) if ged else ("", "")
    mem, passende = gedaechtnis_holen() if mem_ok else (None, "")
    ueberblick = sprachweg.projekt_ueberblick(app, s) if wissen else ""
    if ueberblick:
        mem = "%s\n%s" % (mem or "", ueberblick)
    sichtbar = team.aktive() if team else []
    if not cloud:                                    # lokal: Cloud-Bots tauchen im Team-Hinweis gar nicht erst auf
        sichtbar = [b for b in sichtbar if not team.ist_cloud(s, b)]
    kontext = (list(erg.kontext) if erg else []) + pc_kontext
    runde = fr.anweisung(s, cloud, mem_ok) if fr else ""
    if runde:
        kontext.append(runde)
    if gesprochen:                                   # who answers and which voice reads it out (jarvis/ki/sprachweg.py)
        kontext.append(sprachweg.sprech_hinweis(s, a, modell, mund))
        ton = app.dienste.get("live_ton") if kette else None
        if ton:                                      # a chain conversation: led like a Live call (plugin geminilive)
            kontext.append(ton(s))
    def projekt_holen():     # a project question: its state from the folder, not from the model's memory
        if pcb or (erg and erg.aktionen):
            return
        vorige = next((m.get("text") or "" for m in reversed(bisher) if m.get("rolle") == "user"), "")
        pf = sprachweg.projekt_frage(app, s, text, vorige,
                                     lambda n: senden({"t": "zwischen", "text": sprachweg.zwischensatz(n)}))
        if pf:
            kontext.append(pf[1])
            zustand["fremd"] = True
    darf_projekt = not cloud or wissen or bool(s.get("gedaechtnis_cloud"))        # to a cloud AI only with permission
    if darf_projekt:
        projekt_holen()
    s["_maxtok"] = 2500 if s.get("pc_an") and s.get("pc_schreiben") else prompt.MAXTOK.get(s.get("antwortlaenge"), 600)
    if umgeleitet:
        s["_maxtok"] = max(s["_maxtok"], 2500)            # many cloud models think too, and that counts against it
    senden({"t": "modell", "anbieter": a, "modell": modell, "cloud": cloud})
    if cloud:
        frage["ort"] = "cloud"
    frage.update(anbieter=a, modell=modell)
    teile = []

    # Websuche: Claude-eigene Suche oder SearXNG. Bei privaten Nachrichten gar nicht (keine Suchbegriffe ins Netz).
    searx = bool(suche and suche.searx_an(s) and not gruende)
    s["_claude_websuche"] = bool(suche and suche.claude_an(s, a) and not gruende)
    gesucht = False

    def suchen(begriff):
        txt, fremd = suche.kontext(s, begriff, senden)
        if fremd:
            zustand["fremd"] = True
        return txt
    begriff = suche.direkt_gemeint(text) if searx and not (erg and erg.aktionen) else ""
    if begriff:
        kontext.append(suchen(begriff))
        gesucht = True
    pc_an = bool(pc and s.get("pc_an")) and not umgeleitet   # a borrowed cloud model gets no PC control

    def frage_ki(system, filt):
        """Fragt die KI, reicht die Antwort durch, bucht den Verbrauch. Gibt den Fehlertext oder '' zurück."""
        z, eigene, gen = {}, [], None
        zustand["voll"] = None
        try:
            gen = anbieter.stream(s, a, modell, system, msgs, z, senden)
            for stueck in gen:
                out = filt(stueck)
                if out:
                    eigene.append(out)
                    senden({"t": "delta", "text": out})
            out = filt("", ende=True)
            if out:
                eigene.append(out)
                senden({"t": "delta", "text": out})
            return ""
        except anbieter.Ausgelastet as e:
            zustand["voll"] = e
            return str(e)
        except anbieter.KIFehler as e:
            return str(e)
        finally:
            if gen is not None:
                gen.close()
            teile.extend(eigene)
            if not z.get("ein") and not z.get("aus") and not zustand["voll"]:
                z.update(ein=int((len(system) + sum(len(m["content"]) for m in msgs)) / 3.5),
                         aus=int(len("".join(eigene)) / 3.5), geschaetzt=True)
            if kosten:
                try:
                    kosten.buchen(a, modell, z, cloud)                  # without tokens this books nothing
                except OSError as e:
                    protokoll.fehler("Kosten konnten nicht gespeichert werden: %s" % e)
            buch = app.dienste.get("kette") if kette else None
            if buch:
                try:
                    buch.text(kette, modell, z)
                except OSError as e:
                    protokoll.fehler("Kettenbuch: %s" % e)

    def sichern(unvollstaendig=False):
        antwort = "".join(teile).strip()
        if antwort:
            g["nachrichten"].append(nachricht("assistant", antwort, "cloud" if zustand["rein_cloud"] else "lokal",
                                              anbieter=a, modell=modell, unvollstaendig=unvollstaendig))
        gs.speichern(g)
        return antwort

    def luecke():
        if teile and not "".join(teile).endswith((" ", "\n")):
            teile.append(" ")
            senden({"t": "delta", "text": " "})

    def sagen(t):
        teile.append(t)
        senden({"t": "delta", "text": t})

    # Camera: only a local AI may look on its own, asked at this PC, in a round without foreign text
    sehen = app.dienste.get("sehen")
    sehen_fehlt = sehen.hindernis(s) if sehen and am_pc and not cloud else ""

    def kamera_grund():
        """Why the AI cannot look in this round, "" if it can."""
        if not am_pc:
            return "Die Kamera nutze ich nur für Nachrichten aus der Seite am PC selbst"
        if cloud:
            return "Gerade antwortet eine Cloud-KI, und von selbst schaue ich nur mit der lokalen KI"
        if zustand["fremd"]:
            return "In dieser Runde wurde fremder Text gelesen, zum Beispiel aus dem Web oder einer Datei"
        return sehen_fehlt

    def system_fuer(extra=(), pc_weiter=True, mit_team=True, darf_suchen=True):
        art = "claude" if s.get("_claude_websuche") and darf_suchen else ("marke" if searx and darf_suchen and not gesucht else "")
        grund = kamera_grund() if sehen else ""
        return prompt.system(s, mem, kontext + list(extra), team=sichtbar if mit_team else (),
                             delegieren=bool(s.get("bot_delegieren")) and mit_team, suche=art,
                             pc_text=pc.prompt(s) if pc_an and pc_weiter and not pcb else "",
                             kamera=(prompt.KAMERA_NEIN % grund if grund else prompt.KAMERA_JA) if sehen else "",
                             passend=passende)

    def lokal_uebernehmen(voll):
        """Gemini turned the request down: the local AI answers instead, with what a local round gets. False if none
        runs."""
        nonlocal s, a, modell, cloud, bisher, msgs, mem, passende, mem_ok, sichtbar, sehen_fehlt
        ziel = anbieter.lokale_ki(s)
        if not ziel:
            return False
        a, modell, s = ziel
        s["_claude_websuche"] = False
        cloud, zustand["rein_cloud"] = False, False       # the answer may use local memory: it stays local
        bisher = vorher
        weg, msgs = prompt.teilen(bisher + [frage], n=n)
        if weg and s.get("verlauf_zusammenfassen"):
            msgs = prompt.mit_zusammenfassung(msgs, gs.zusammenfassung(g, "lokal").get("text"))
        mem_ok = True
        mem, passende = gedaechtnis_holen()
        sichtbar = [b for b in (team.aktive() if team else []) if not team.ist_cloud(s, b)]
        sehen_fehlt = sehen.hindernis(s) if sehen and am_pc else ""
        if gesprochen:
            kontext[:] = [k for k in kontext if not k.startswith("SPRACHE:")]
            kontext.append(sprachweg.sprech_hinweis(s, a, modell, mund))
        frage.update(anbieter=a, modell=modell)
        name = next((str(f.get("namen") or "").split(",")[0].strip() for f in s.get("modell_favoriten") or []
                     if f.get("anbieter") == a and f.get("modell") == modell), "") or modell
        senden({"t": "zwischen", "text": "%s, ich nehme %s." % (voll.lage, name)})
        senden({"t": "modell", "anbieter": a, "modell": modell, "cloud": False})
        if not darf_projekt:
            projekt_holen()
        return True

    filt = Filter()
    try:
        fehler = frage_ki(system_fuer(), filt)
        if fehler and zustand["voll"] and not teile and s.get("gemini_rueckfall") and lokal_uebernehmen(zustand["voll"]):
            filt = Filter()
            fehler = frage_ki(system_fuer(), filt)
        # Die KI hat selbst eine Suche angefordert ([suche: …]): einmal suchen, dann neu fragen
        if not fehler and filt.gesammelt["suche"] and searx and not gesucht:
            kontext.append(suchen(filt.gesammelt["suche"][0]))
            gesucht = True
            luecke()
            filt = Filter()
            fehler = frage_ki(system_fuer(), filt)
        if not fehler and filt.gesammelt["suche"] and not "".join(teile).strip():
            sagen("Dazu müsste ich im Web suchen, und das klappt gerade nicht.")      # never an empty answer
    except Abgebrochen:
        sichern(True)
        raise
    if fehler:
        sichern(True)
        return senden({"t": "fehler", "text": fehler})

    # Die KI will durch die Kamera sehen ([kamera: Frage]): Der Browser holt EIN Bild vom Raumwächter und schickt es an
    # /api/sehen. Die Antwort kommt von dort, deshalb endet diese Runde hier.
    if filt.gesammelt["kamera"] and sehen:
        grund = kamera_grund()
        if grund:
            luecke()
            sagen("Ich kann gerade nicht durch die Kamera sehen. %s." % grund)
        else:
            antwort = sichern()                   # saved first: /api/sehen adds its answer to this conversation
            # "sehen_bot" is the event the chat page already hands to sinne.js; "selbst" means: no click needed
            senden({"t": "aktion", "typ": "sehen_bot", "selbst": True, "quelle": "kamera", "gespraech": g["id"],
                    "frage": (filt.gesammelt["kamera"][0] or text)[:1000]})
            return senden({"t": "fertig", "text": antwort, "index": len(g["nachrichten"]) - 1})

    # PC-Steuerung: Die KI hat eine Aktion verlangt ([pc: aktion | ziel | inhalt]). Höchstens 4 Schritte, jede Aktion
    # pro Runde nur einmal (sonst Endlosschleifen bei manchen Modellen, Meldung aus der Community zu 2.1).
    schritt, verlauf, getan = 0, [], set()
    s_ohne_suche = dict(s, _claude_websuche=False)
    while filt.gesammelt["pc"] and pc_an and schritt < 4:
        schritt += 1
        ak, ziel, inhalt = filt.gesammelt["pc"][0]
        schluessel = (ak.strip().lower(), ziel.strip().lower(), inhalt.strip())
        doppelt = schluessel in getan
        getan.add(schluessel)
        if doppelt:
            verlauf.append("HINWEIS: Die Aktion (%s) wurde in dieser Runde bereits ausgeführt. Sie wird nicht wiederholt."
                           % pc_beschreibung(ak, ziel))
        else:
            try:
                ergebnis = pc.aktion(s, ak, ziel, inhalt, senden, cloud, fremd=zustand["fremd"])
            except Abgebrochen:
                sichern(True)
                raise
            if ak.strip().lower() in ("liste", "lesen") and ergebnis.startswith("ERFOLGREICH"):
                zustand["fremd"] = True
            verlauf.append("ERGEBNIS DER PC-AKTION %d (%s):\n%s" % (schritt, pc_beschreibung(ak, ziel), ergebnis))
        weiter = schritt < 4 and not doppelt
        extra = "\n\n".join(verlauf) + ("\n\nAntworte dem Nutzer jetzt auf Grundlage dieses Ergebnisses. Eine weitere Aktion "
                                         "nur, wenn sie etwas anderes tut als die bisherigen." if weiter else
                                         "\n\nAntworte jetzt, keine weitere Aktion.")
        luecke()
        filt = Filter()
        s_alt, s = s, s_ohne_suche
        try:
            fehler = frage_ki(system_fuer([extra], pc_weiter=weiter, mit_team=False, darf_suchen=False), filt)
        except Abgebrochen:
            sichern(True)
            raise
        finally:
            s = s_alt
        if fehler:
            sichern(True)
            return senden({"t": "fehler", "text": fehler})
        if not weiter:
            break

    zusatz = fr.nach_ki(filt.gesammelt["merken"], ged) if fr else None    # None: no round turn
    if zusatz:
        luecke()
        sagen(zusatz)
    elif zusatz is None and s.get("auto_merken") and mem_ok and ged:
        for m in filt.gesammelt["merken"][:2]:
            ged.lernen(m, s.get("lern_modus") or "vorschlag", senden)

    # 8. Delegation: Jarvis gibt eine Aufgabe an einen Bot ab ([bot: Name | Aufgabe])
    if filt.gesammelt["bot"] and s.get("bot_delegieren") and team:
        bname, aufgabe = filt.gesammelt["bot"][0]
        bot = team.nach_name(bname)
        luecke()
        if not bot:
            sagen("Den Bot %s gibt es nicht." % bname[:40])
        elif not cloud and team.ist_cloud(s, bot):
            # Ein lokales Gespräch kann Gedächtnis und lokalen Verlauf enthalten. Was davon in der Aufgabe steht,
            # ginge mit in die Cloud. Deshalb gibt Jarvis lokal nichts selbst an einen Cloud-Bot ab.
            sagen("Das wäre eine Aufgabe für %s, aber %s arbeitet in der Cloud. Aus einem lokalen Gespräch gebe ich "
                  "nichts selbst dorthin ab. Wenn du willst, sprich ihn direkt an: @%s und die Aufgabe."
                  % (bot["name"], bot["name"], bot["name"]))
        else:
            spar = bool(s.get("sparmodus"))
            try:
                res, bcloud = team.arbeiten(s, bot, aufgabe, [{"role": "user", "content": aufgabe}], senden, strom=spar,
                                            erzwingen=erzwingen, muss_lokal=bool(gruende), wie="delegiert",
                                            bleibt_lokal=not cloud or spar)    # else the result goes to the cloud AI
                if bot.get("art") == "suche":
                    zustand["fremd"] = True           # das Ergebnis stützt sich auf Webseiten: danach PC nur mit Klick
            except Abgebrochen:
                sichern(True)
                raise
            if not bcloud:
                zustand["rein_cloud"] = False         # ein lokaler Bot hat mitgeschrieben: die Antwort bleibt lokal
            if spar:
                if res:
                    teile.append(res)                 # wurde schon gestreamt
            else:
                if res:
                    extra = ("ERGEBNIS VON BOT %s (Aufgabe: %s):\n%s\n\nGib dem Nutzer jetzt die Antwort in deinen Worten "
                             "weiter und erwähne kurz, dass %s das erledigt hat. Erfinde nichts dazu."
                             % (bot["name"], aufgabe, res[:6000], bot["name"]))
                else:
                    extra = ("Der Bot %s konnte die Aufgabe nicht erledigen (Fehler). Sag das ehrlich und biete an, "
                             "es selbst zu versuchen." % bot["name"])
                fehler = frage_ki(prompt.system(s, mem, kontext + [extra], passend=passende), Filter())
                if fehler and res:
                    sagen(res)
    elif fr and zusatz is None and not gruende and not schritt and not pcb and not (erg and erg.aktionen):
        angebot = fr.angebot(s, len(g["nachrichten"]))      # an ordinary answer: offer a round now and then
        if angebot:
            luecke()
            sagen(angebot)
    antwort = sichern()
    zusammenfasser = app.dienste.get("zusammenfassung")
    if zusammenfasser:
        zusammenfasser.anstossen(s, a, modell, cloud, g, n)
    senden({"t": "fertig", "text": antwort, "index": len(g["nachrichten"]) - 1})
