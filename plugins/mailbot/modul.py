# Mail-Bot plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""The mail bot: tidies up the user's private Gmail inbox. In the Zentrale it circles the orb as a bot; a click on it
opens its window with the preview and the report.

How a run works:
  1. look: read the newest mails of the inbox (nothing is marked as read) through the login of the module "mail"
  2. sort: the local AI names a folder for each mail; fixed rules decide what is obvious advertising (einordnen.py)
  3. preview: nothing is changed until the user clicks „Ja, machen“ in the window
  4. afterwards, if switched on, new mails are handled regularly; advertising from a sender the user has not approved
     yet is only proposed (unless the user allowed that too)
  5. the last run can be undone

Hard limits: never sends, never deletes for good (only into Gmail's trash), never creates a forwarding (postfach.py has
no command for any of it). Mail contents only go to an AI on this PC or in the home network. Mails that look like
business are marked and not looked at any further. Over IMAP Gmail filters cannot be created, so the rules for
advertising senders live here and are applied on every run; as an extra they can be saved as a filter file that the user
imports into Gmail.
"""
import datetime
import email.utils
import imaplib
import importlib.util
import os
import re
import ssl
import threading
import time
import traceback
import uuid

from jarvis.agenten.werkzeuge import REGISTER, Werkzeug, registrieren
from jarvis.ki import anbieter
from jarvis.ki.filter import Filter
from jarvis.kern import dateien, protokoll
from jarvis.kern.einstellungen import Option
from jarvis.module.mail import ADRESSE_RE, MailFehler, _kopf, _text

NAME = "mailbot"
TITEL = "Mail-Bot"
G = "mailbot"
_HERE = os.path.dirname(os.path.abspath(__file__))


def _part(name):
    """Another file of this plugin (the plugin folder is not a Python package)."""
    spec = importlib.util.spec_from_file_location("jarvis_plugin_mailbot_" + name, os.path.join(_HERE, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


postfach, einordnen = _part("postfach"), _part("einordnen")

BUSINESS_WORDS = "rbe-events.com, rbe-media.app, mps-baumaschinen.de, RBE, MPS, Uferbar, Sommer an der Enz"
OPTIONEN = [
    Option("mailbot_an", "bool", True, G, "Mail-Bot",
           "Räumt dein Gmail-Postfach auf. Er kreist als Bot um die Mitte; ein Klick öffnet sein Fenster. Beim ersten "
           "Mal zeigt er nur eine Vorschau, geändert wird erst nach „Ja, machen“. Braucht „Mail“ (Bereich Mail) und "
           "die lokale KI. Er sendet nie und löscht nie endgültig."),
    Option("mailbot_automatik", "wahl", "60", G, "Danach neue Mails von selbst aufräumen",
           "Läuft erst, nachdem du eine Vorschau einmal mit „Ja, machen“ bestätigt hast.",
           wahl=["0", "60", "180", "720", "1440"],
           namen={"0": "nie", "60": "stündlich", "180": "alle 3 Stunden", "720": "alle 12 Stunden", "1440": "täglich"}),
    Option("mailbot_auto_neu", "bool", False, G, "Werbung neuer Absender ohne Frage entfernen",
           "Aus: Beim selbstständigen Aufräumen legt er nur Werbung von Absendern in den Papierkorb, die du schon "
           "bestätigt hast. Neue Werbe-Absender schlägt er dir in seinem Fenster vor."),
    Option("mailbot_archivieren", "bool", False, G, "Posteingang leer halten",
           "An: Jede Mail, die er einsortiert, verlässt den Posteingang und liegt nur noch in ihrem Ordner „Jarvis/…“, "
           "auch Privates, Geschäftliches und „Prüfen“ (das siehst du im Fenster „Mail“ nach Absender). Werbung kommt "
           "wie bisher in den Papierkorb. Aus: Die Mails bekommen nur ihren Ordner und bleiben im Posteingang."),
    Option("mailbot_anzahl", "int", 200, G, "So viele Mails je Durchgang ansehen",
           "Er arbeitet den ganzen Posteingang ab, die neuesten zuerst, in Durchgängen dieser Größe. Die lokale KI "
           "braucht je Mail etwa ein bis drei Sekunden.", minimum=20, maximum=1000),
    Option("mailbot_geschaeft", "text", BUSINESS_WORDS, G, "Woran er Geschäftliches erkennt (mit Komma)",
           "Kommt eines davon in Absender, Empfänger oder Betreff vor, legt er die Mail nur in „Geschäftlich – selbst "
           "ansehen“ und liest sie nicht weiter. Ergänze Namen deiner Kunden.", max_laenge=2000),
]

TICK_S = 30
KEEP_RUNS = 40
KEEP_SEEN = 20000
SHOW_MAILS = 300
SHOW_SENDERS = 150
ANSWER_TOKENS = 120
NO_AI = ("Die lokale KI läuft nicht. Lade sie (KI-Schalter → „Lokal laden“ oder Ollama starten) und versuch es noch "
         "einmal. Eine Cloud-KI bekommt deine Mails nie.")
STARTED = ("Ich sehe mir dein Postfach an. Im Fenster „Mail“ zeige ich dir gleich die Vorschau. Ich ändere nichts, "
           "bevor du dort auf „Ja, machen“ klickst.")


BACKFILL = "aus dem Posteingang"
REVIEW_KINDS = {"ads": "Prüfen: Werbung", "keep": "Prüfen: behalten", "folder": "Prüfen: in Ordner"}


class BotError(Exception):
    pass


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ the sentence in the chat
_MAILBOX = (r"(?:(?:mein(?:e|en|em)?|das|die|den) )?(?:(?:g ?mail|e ?mail|mail) ?)?"
            r"(?:postfach|posteingang|inbox|mails|e ?mails|gmail|mail ?konto)")
COMMANDS = tuple((kind, re.compile(r"^(?:%s)$" % "|".join(patterns))) for kind, patterns in (
    ("scan", (
        r"(?:raeum|raeume) " + _MAILBOX + r" auf",
        _MAILBOX + r" aufraeumen",
        r"(?:sortier|sortiere|ordne) " + _MAILBOX + r"(?: ein| auf)?",
        _MAILBOX + r" (?:sortieren|einsortieren)",
        r"(?:starte|aktiviere) (?:den )?mail ?bot",
        r"mail ?bot (?:starten|aufraeumen)")),
    ("show", (
        r"(?:zeig|zeige|oeffne) (?:(?:mir) )?(?:den )?mail ?bot",
        r"mail ?bot (?:zeigen|oeffnen)")),
))


def voice_command(text, name="Jarvis"):
    """"scan" or "show" if the whole sentence is that command, otherwise None."""
    u = str(text or "").lower()[:200]
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        u = u.replace(a, b)
    u = " ".join(re.sub(r"[^a-z0-9]+", " ", u).split())
    address = "|".join(sorted({"jarvis", re.sub(r"[^a-z0-9 ]", "", str(name or "jarvis").lower()) or "jarvis"}))
    u = re.sub(r"^(?:(?:hey|hallo|ok|okay) )?(?:(?:%s) )?" % address, "", u)
    u = re.sub(r" (?:%s)$" % address, "", u)
    u = re.sub(r"\b(?:bitte|mal|jetzt|wieder|doch|kurz)\b", " ", u)
    u = " ".join(u.split())
    u = re.sub(r"^(?:kannst|koenntest|wuerdest|magst) du ", "", u)
    return next((kind for kind, pattern in COMMANDS if pattern.match(u)), None)


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class MailBot(object):
    def __init__(self, app, clock=time.time):
        self.app, self.clock = app, clock
        self.path = os.path.join(app.daten, "mailbot.json")
        saved = dateien.json_lesen(self.path, {}, protokoll.fehler)
        saved = saved if isinstance(saved, dict) else {}
        self.rules = saved.get("rules") if isinstance(saved.get("rules"), dict) else {}      # address -> {since, run}
        self.kept = [x for x in saved.get("kept") or [] if isinstance(x, str)]
        self.seen = dict.fromkeys(x for x in saved.get("seen") or [] if isinstance(x, str))   # an ordered set
        self.runs = [r for r in saved.get("runs") or [] if isinstance(r, dict) and isinstance(r.get("mails"), list)]
        self.plan = saved.get("plan") if isinstance(saved.get("plan"), dict) else None
        self.confirmed = bool(saved.get("confirmed"))
        self.last_auto = saved.get("last_auto") or 0
        self.exported = [x for x in saved.get("exported") or [] if isinstance(x, str)]
        self.note = str(saved.get("note") or "")
        self.backfilled = bool(saved.get("backfilled"))     # sorted mails already taken out of the inbox once
        # Mails the user wants left where they are (an undone run, „Behalten“ in „Prüfen“). Only these are skipped
        # when they lie in the inbox without a folder of the bot; „seen“ alone no longer keeps a mail there.
        if isinstance(saved.get("hold"), list):
            self.hold = dict.fromkeys(x for x in saved["hold"] if isinstance(x, str))
        else:                                          # before the hold list: what older undos and „Behalten“ left
            self.hold = dict.fromkeys(m["msgid"] for r in self.runs for m in r["mails"]
                                      if isinstance(m, dict) and isinstance(m.get("msgid"), str)
                                      and (r.get("undone") or m.get("kept")))
        self.review = None                             # the folder "Prüfen" by sender, as last read (not saved)
        self.lock = threading.RLock()                  # the state above
        self.working = threading.Lock()                # one job at a time
        self.progress = None                           # {"step", "done", "total"} while a job runs
        self.stop = threading.Event()
        self.thread = None

    # ------------------------------------------------------------------ state
    def save(self):
        with self.lock:
            for marks in (self.seen, self.hold):
                while len(marks) > KEEP_SEEN:
                    del marks[next(iter(marks))]
            data = {"rules": self.rules, "kept": self.kept, "seen": list(self.seen), "runs": self.runs[-KEEP_RUNS:],
                    "plan": self.plan, "confirmed": self.confirmed, "last_auto": self.last_auto,
                    "exported": self.exported, "note": self.note, "backfilled": self.backfilled,
                    "hold": list(self.hold)}
            dateien.json_schreiben(self.path, data)

    def settings(self):
        return self.app.einstellungen.alle()

    def blocked(self, s=None):
        """Why the bot may do nothing right now, "" if it may."""
        s = s or self.settings()
        if not s.get("mailbot_an"):
            return "Der Mail-Bot ist ausgeschaltet (Einstellungen → Mail-Bot)."
        if not any(p["id"] == NAME for p in self.app.plugins.aktive()):
            return "Das Plugin Mail-Bot ist ausgeschaltet."
        mail = self.app.dienste.get("mail")
        if not mail:
            return "Das Mail-Modul fehlt."
        try:
            mail.pruefen(s)
        except MailFehler as e:
            return str(e) + " (Einstellungen → Mail)"
        return ""

    def _connected(self, fn):
        """fn(Gmail) with a fresh login through the module "mail"."""
        s = self.settings()
        why = self.blocked(s)
        if why:
            raise BotError(why)
        connection = None
        try:
            connection = self.app.dienste["mail"].verbinden(s)
            return fn(postfach.Gmail(connection))
        except (MailFehler, postfach.MailboxError) as e:
            raise BotError(str(e))
        except imaplib.IMAP4.abort:
            raise BotError("Die Verbindung zum Mailserver ist abgebrochen.")
        except imaplib.IMAP4.error:
            raise BotError("Anmeldung abgelehnt. Stimmen Adresse und App-Passwort?" if connection is None
                           else "Der Mailserver hat einen Befehl abgelehnt.")
        except (OSError, ssl.SSLError):
            raise BotError("Mailserver nicht erreichbar.")
        finally:
            if connection is not None:
                try:
                    connection.logout()                # never close(): that would expunge
                except Exception:
                    pass

    # ------------------------------------------------------------------ the local AI
    def local_ai(self):
        """A function mail -> (category, sure) that asks an AI on this PC or in the home network, or None."""
        s = dict(self.settings(), strikt_lokal=True)     # the network layer refuses every internet address
        found = anbieter.lokale_ki(s)
        if not found:
            return None
        provider, model, s = found
        if anbieter.ist_cloud(s, provider) or re.search(r"[:-]cloud$", model):   # Ollama's models that run elsewhere
            return None
        s = dict(s, strikt_lokal=True, denken="aus", _anlass=False, _auftrag=False, _maxtok=ANSWER_TOKENS,
                 _claude_websuche=False)

        def ask(mail):
            answer, filt = [], Filter()
            generator = anbieter.stream(s, provider, model, einordnen.SYSTEM,
                                        [{"role": "user", "content": einordnen.question(mail)}], {})
            try:
                for piece in generator:
                    answer.append(filt(piece))
                answer.append(filt("", ende=True))
            finally:
                generator.close()
            return einordnen.parse_verdict("".join(answer))
        return ask

    # ------------------------------------------------------------------ looking
    def _progress(self, step, done=0, total=0):
        with self.lock:
            self.progress = {"step": step, "done": done, "total": total, "cancel": True}
        if self.stop.is_set():
            raise Cancelled()

    def _read(self, box, s, auto):
        """(uidvalidity, mails of the inbox that are still to be looked at, how many wait for the next stage). The
        whole inbox counts, the newest first; one stage takes s["mailbot_anzahl"]. The text is only fetched where
        needed."""
        validity = box.select("INBOX")
        uids = sorted(box.search("ALL"))
        meta = box.meta(uids)
        own = (s.get("mail_benutzer") or "").strip().lower()
        with self.lock:
            hold, rules = set(self.hold), set(self.rules)
            waiting = {m["msgid"] for m in (self.plan or {}).get("mails", [])} if auto else set()
        todo = [m for m in (meta[u] for u in reversed(uids) if u in meta)
                if not any(label.startswith(postfach.JARVIS_PREFIX) for label in m["labels"])
                and m["msgid"] not in hold and not (auto and m["msgid"] in waiting)]
        remaining = max(0, len(todo) - s["mailbot_anzahl"])
        todo = todo[:s["mailbot_anzahl"]]
        out = []
        for i, m in enumerate(todo):
            self._progress("Mails holen", i, len(todo))
            head = box.headers(m["uid"])
            name, address = email.utils.parseaddr(str(head["From"] or ""))
            address = address.strip().lower()
            mail = dict(m, address=address if ADRESSE_RE.match(address) and address.isascii() else "",
                        name=_kopf(name)[:80], subject=_kopf(head["Subject"])[:200],
                        unsubscribe=bool(head["List-Unsubscribe"]), text="", business="")
            mail["from"] = _kopf(head["From"])[:160]
            mail["own"] = bool(own and mail["address"] == own)
            everyone = " ".join(_kopf(v) for k in ("From", "To", "Cc", "Delivered-To") for v in head.get_all(k, []))
            mail["business"] = einordnen.business_term(everyone + " " + mail["subject"], s.get("mailbot_geschaeft"))
            if not mail["business"] and not mail["own"] and mail["address"] not in rules:   # business: no further
                mail["text"] = einordnen.excerpt(_text(box.start_of_message(m["uid"]), 4000))
            out.append(mail)
        return validity, out, remaining

    @staticmethod
    def _entry(mail, action, label, reason, by_rule=False, repeat=False):
        return {"uid": mail["uid"], "msgid": mail["msgid"], "from": mail["from"], "address": mail["address"],
                "name": mail["name"] or mail["address"], "subject": "" if mail["business"] else mail["subject"],
                "labels": mail["labels"], "action": action, "label": label, "reason": reason, "rule": by_rule,
                "repeat": repeat}

    def look(self, auto=False):
        """Reads and judges, changes nothing. Returns a plan; plan["skipped"] counts mails left for next time because
        no local AI answered (only in an automatic run, a preview needs it)."""
        s = self.settings()
        why = self.blocked(s)
        if why:
            raise BotError(why)
        self._progress("Postfach öffnen")
        validity, mails, remaining = self._connected(lambda box: self._read(box, s, auto))
        with self.lock:
            rules, kept = set(self.rules), set(self.kept)
        entries, ads, ask, skipped, problem = [], [], None, 0, ""
        need_ai = [m for m in mails if not m["business"] and not m["own"] and m["address"] not in rules]
        if need_ai:
            self._progress("Lokale KI suchen")
            ask = self.local_ai()
            if not ask and not auto:
                raise BotError(NO_AI)
        asked = 0
        for mail in mails:
            if mail["business"]:
                entries.append(self._entry(mail, "label", einordnen.BUSINESS,
                                           "geschäftliches Stichwort „%s“" % mail["business"]))
                continue
            if mail["own"]:                                  # written by the user himself
                entries.append(self._entry(mail, "label", einordnen.FOLDERS["privat"], "von dir selbst"))
                continue
            if mail["address"] in rules:
                entries.append(self._entry(mail, *einordnen.apply_rule(mail), by_rule=True))
                continue
            self._progress("Lokale KI sortiert", asked, len(need_ai))
            asked += 1
            if ask:
                try:
                    category, sure = ask(mail)
                except anbieter.KIFehler as e:
                    if not auto:
                        raise BotError("Die lokale KI hat nicht geantwortet: %s" % str(e)[:200])
                    ask, problem = None, "Die lokale KI hat nicht geantwortet."
            if not ask:
                skipped += 1
                continue
            if category == "werbung" and mail["address"] and mail["address"] not in kept:
                ads.append((mail, sure))                  # needs the history of the sender first
            else:
                entries.append(self._entry(mail, *einordnen.decide(mail, category, sure, (None, None),
                                                                   mail["address"] in kept)))
        if ads:
            entries.extend(self._judge_ads(ads))
        order = {m["uid"]: i for i, m in enumerate(mails)}
        entries.sort(key=lambda e: order[e["uid"]])
        plan = {"id": uuid.uuid4().hex[:12], "time": self.clock(), "kind": "auto" if auto else "preview",
                "validity": validity, "mails": entries, "checked": len(entries), "skipped": skipped,
                "remaining": remaining,
                "problem": problem or (NO_AI if skipped else "")}
        plan["new_rules"] = self._new_rules(plan["mails"])
        return plan

    def _judge_ads(self, ads):
        """The hard check: only senders that were never opened and never written to. Their history is asked once."""
        def fn(box):
            history, out = {}, []
            addresses = sorted({m["address"] for m, _ in ads})
            for i, address in enumerate(addresses):
                self._progress("Verlauf der Werbe-Absender prüfen", i, len(addresses))
                history[address] = box.history(address)
            by_sender = {}
            for mail, _ in ads:
                by_sender.setdefault(mail["address"], []).append(mail)
            repeat = {a for a, group in by_sender.items() if einordnen.repeat_advertiser(group, history[a][1])}
            for mail, sure in ads:
                action, label, reason = einordnen.decide(mail, "werbung", sure, history[mail["address"]], False)
                if action != "trash" and mail["address"] in repeat:     # only proposed, never thrown away unasked
                    out.append(self._entry(mail, "trash", "", einordnen.repeat_reason(
                        len(by_sender[mail["address"]])), repeat=True))
                else:
                    out.append(self._entry(mail, action, label, reason))
            return out
        return self._connected(fn)

    def _new_rules(self, entries):
        """Senders that get a rule: every one of their mails in this run is obvious advertising."""
        good, bad = [], set()
        for e in entries:
            if e["action"] == "trash" and not e["rule"] and e["address"]:
                good.append(e["address"])
            else:
                bad.add(e["address"])
        with self.lock:
            return sorted(set(good) - bad - set(self.rules))

    # ------------------------------------------------------------------ jobs
    def _job(self, fn, background, step="Los geht’s"):
        if not self.working.acquire(blocking=False):
            return "Ich arbeite gerade schon. Einen Moment."
        self.stop.clear()
        with self.lock:
            self.progress = {"step": step, "done": 0, "total": 0, "cancel": background}

        def work():
            try:
                fn()
            except Cancelled:
                self._say("Abgebrochen, nichts weiter geändert.")
            except BotError as e:
                self._say(str(e))
            except Exception as e:
                protokoll.fehler("Mail-Bot: %s\n%s" % (type(e).__name__, "".join(traceback.format_tb(e.__traceback__))))
                self._say("Das hat nicht geklappt (%s). Details stehen in daten/fehler.log." % type(e).__name__)
            finally:
                with self.lock:
                    self.progress = None
                self.working.release()
        if background:
            self.thread = threading.Thread(target=work, daemon=True, name="jarvis-mailbot")
            self.thread.start()
        else:
            work()
        return ""

    def _say(self, text):
        with self.lock:
            self.note = text
        try:
            self.save()
        except OSError:
            protokoll.fehler("Mail-Bot: Zustand nicht gespeichert.")

    def start_preview(self):
        """Starts looking in the background. Returns "" or why it cannot."""
        why = self.blocked()
        if why:
            return why

        def preview():
            plan = self.look()
            with self.lock:
                self.plan, self.note = plan, ""
            self.save()
        return self._job(preview, True)

    def discard(self, ident):
        """„Nein“. A proposal from an automatic run also means: leave these senders alone."""
        if self.working.locked():
            raise BotError("Ich arbeite gerade schon. Einen Moment.")
        with self.lock:
            plan = self.plan
            if not plan or plan["id"] != ident:
                raise BotError("Diese Vorschau ist nicht mehr aktuell.")
            self.plan = None
            if plan["kind"] == "proposal":          # not „seen“: the next run files them as kept senders' mail
                self._keep(e["address"] for e in plan["mails"] if e["action"] == "trash")
            self.note = "In Ordnung, ich habe nichts geändert."
        self.save()
        return self.note

    def _keep(self, addresses):
        with self.lock:
            for a in addresses:
                if a and a not in self.kept:
                    self.kept.append(a)
                self.rules.pop(a, None)

    def apply(self, ident, without=()):
        """„Ja, machen“. without: senders the user has unticked; their mails go to the newsletters instead of the
        trash and they are never treated as advertising again."""
        result = {}

        def work():
            with self.lock:
                plan = self.plan
                if not plan or plan["id"] != ident:
                    raise BotError("Diese Vorschau ist nicht mehr aktuell.")
            out = {a for a in without if isinstance(a, str)}
            out &= {e["address"] for e in plan["mails"] if e["action"] == "trash"}
            chosen = [dict(e, action="label", label=einordnen.FOLDERS["newsletter"], reason="Absender behältst du")
                      if e["address"] in out and e["action"] == "trash" else e for e in plan["mails"]]
            rules = [a for a in plan["new_rules"] if a not in out]
            run = self._execute(chosen, rules, plan["validity"], "bestätigt")
            with self.lock:
                self._keep(out)
                self.seen.update(dict.fromkeys(e["msgid"] for e in plan["mails"]))
                self.plan, self.confirmed, self.last_auto = None, True, self.clock()
                self.note = summary(run)
                if plan.get("remaining"):
                    self.note += " " + self._go_on(plan["remaining"])
            result["text"] = self.note
            self.save()
        busy = self._job(work, False, "Ändere dein Postfach")
        if busy:
            raise BotError(busy)
        if "text" not in result:
            raise BotError(self.note)
        return result["text"]

    def _execute(self, entries, new_rules, validity, kind):
        """Changes the mailbox. The run is written down BEFORE each step, so that it can always be undone."""
        s = self.settings()
        run = self._new_run(kind)
        wanted = [e for e in entries if e["action"] in ("label", "trash")]
        archive = bool(s.get("mailbot_archivieren"))

        def note(items):
            self._write_down(run, items)

        def fn(box):
            trash = box.trash()
            for label in sorted({e["label"] for e in wanted if e["action"] == "label"}
                                | ({einordnen.ADS} if any(e["action"] == "trash" for e in wanted) else set())):
                box.create_label(label)
            if box.select("INBOX", write=True) != validity and wanted:
                with self.lock:
                    self.plan = None                     # the preview no longer fits: a new one is needed
                raise BotError("Gmail hat die Mails neu nummeriert, deshalb habe ich nichts geändert. Bitte lass mich "
                               "das Postfach noch einmal prüfen.")
            # still the same mail under the same number? Minutes or hours may have passed since the preview.
            now = box.meta([e["uid"] for e in wanted])
            here = [e for e in wanted if now.get(e["uid"], {}).get("msgid") == e["msgid"]]
            run["missing"] = len(wanted) - len(here)
            # advertising the user has opened, starred or filed in between is not thrown away, but filed and out of
            # the inbox like everything else
            here = [dict(e, action="label", label=einordnen.ADS,
                         reason="Werbung, aber " + einordnen.touched(now[e["uid"]]))
                    if e["action"] == "trash" and einordnen.touched(now[e["uid"]]) else e for e in here]

            def item(e, **how):
                return dict({"msgid": e["msgid"], "from": e["from"][:100], "address": e["address"],
                             "subject": e["subject"][:140], "label": e["label"], "trash": False, "moved": False,
                             "reason": (e.get("reason") or "")[:160],
                             "own_labels": [x for x in now[e["uid"]]["labels"] if not x.startswith("\\")]}, **how)
            for label in sorted({e["label"] for e in here if e["action"] == "label"}):
                group = [e for e in here if e["action"] == "label" and e["label"] == label]
                move = archive
                note([item(e, moved=move) for e in group])
                if move:                                        # moving out of the inbox also puts the label on
                    box.move([e["uid"] for e in group], postfach.utf7(label))
                else:
                    box.add_labels([e["uid"] for e in group], [postfach.utf7(label)])
            gone = [e for e in here if e["action"] == "trash"]
            if gone:
                note([item(e, label="", trash=True) for e in gone])
                box.move([e["uid"] for e in gone], trash)
            # the user confirmed these senders: a rule also where every mail of the sender had been opened
            confirmed = {e["address"] for e in gone} | {e["address"] for e in here if e["label"] == einordnen.ADS}
            with self.lock:
                for address in new_rules:
                    if address in confirmed and address not in self.rules:
                        self.rules[address] = {"since": self.clock(), "run": run["id"]}
                        run["rules"].append(address)
            if archive:                     # mails sorted earlier (or by an older version) leave the inbox as well
                self._sweep(box, run)
        if wanted or archive:
            self._connected(fn)
        return run

    def _go_on(self, remaining):
        """After a stage: the next one follows by itself, unless the automatic runs are switched off."""
        if _int(self.settings().get("mailbot_automatik"), 0) <= 0:
            return "Im Posteingang warten noch %s. Klick wieder auf „Postfach prüfen“." % plural(
                remaining, "Mail", "Mails")
        with self.lock:
            self.last_auto = 0                       # the next tick starts the next stage
        return "Im Posteingang warten noch %s, ich mache gleich im Hintergrund weiter." % plural(
            remaining, "Mail", "Mails")

    def _new_run(self, kind):
        return {"id": uuid.uuid4().hex[:12], "time": self.clock(), "kind": kind, "mails": [], "rules": [],
                "undone": False, "missing": 0}

    def _write_down(self, run, items):
        with self.lock:
            if run not in self.runs:
                self.runs = (self.runs + [run])[-KEEP_RUNS:]
            run["mails"].extend(items)
        self.save()

    def _known(self):
        """{msgid: (from, subject)} from the runs written down, for mails the bot does not read again."""
        with self.lock:
            return {m["msgid"]: (m["from"], m["subject"]) for r in self.runs for m in r["mails"]}

    # ------------------------------------------------------------------ the folder "Prüfen", by sender
    def start_review(self):
        """Reads the folder „Prüfen“ in the background (changes nothing). Returns "" or why it cannot."""
        why = self.blocked()
        if why:
            return why

        def work():
            review = self._connected(self._read_review)
            with self.lock:
                self.review = review
        return self._job(work, True, "Prüfen-Ordner lesen")

    def _read_review(self, box):
        empty = {"time": self.clock(), "senders": [], "total": 0, "unknown": 0}
        try:
            box.select(postfach.utf7(einordnen.CHECK))
        except postfach.MailboxError:                   # no such folder yet: nothing to look at
            return empty
        uids = sorted(box.search("ALL"), reverse=True)
        meta = box.meta(uids)
        with self.lock:                                 # the newest reason the bot gave for each mail
            reasons = {m["msgid"]: m["reason"] for r in self.runs if not r.get("undone") for m in r["mails"]
                       if m.get("reason") and m.get("label") == einordnen.CHECK}
        todo = [meta[u] for u in uids if u in meta]
        groups, unknown = {}, 0
        for i, m in enumerate(todo):
            self._progress("Prüfen-Ordner lesen", i, len(todo))
            head = box.headers(m["uid"])
            name, address = email.utils.parseaddr(str(head["From"] or ""))
            address = address.strip().lower()
            if not (ADRESSE_RE.match(address) and address.isascii()):
                unknown += 1
                continue
            g = groups.setdefault(address, {"address": address, "name": _kopf(name)[:80] or address,
                                            "from": _kopf(head["From"])[:100], "mails": [], "reasons": {}})
            g["mails"].append({"msgid": m["msgid"], "subject": _kopf(head["Subject"])[:200], "flags": m["flags"]})
            reason = reasons.get(m["msgid"]) or "Grund nicht gespeichert (älterer Lauf)"
            g["reasons"][reason] = g["reasons"].get(reason, 0) + 1
        senders = []
        for g in groups.values():
            subjects = []
            for x in g["mails"]:
                if x["subject"] not in subjects and len(subjects) < 3:
                    subjects.append(x["subject"])
            senders.append({"address": g["address"], "name": g["name"], "from": g["from"], "mails": g["mails"],
                            "count": len(g["mails"]), "subjects": subjects,
                            "reason": max(sorted(g["reasons"]), key=lambda k: g["reasons"][k]),
                            "guarded": sum(bool(einordnen.review_guard(x)) for x in g["mails"])})
        senders.sort(key=lambda x: (-x["count"], x["address"]))
        return dict(empty, senders=senders, total=len(todo), unknown=unknown)

    def review_act(self, address, kind, folder=""):
        """A decision about one sender in „Prüfen“: kind "ads" (into the trash, with a rule), "keep" (onto the list of
        kept senders, the label „Prüfen“ comes off) or "folder" (into one of the bot's folders). Can be undone."""
        if kind not in REVIEW_KINDS:
            raise BotError("Unbekannte Entscheidung.")
        if kind == "folder" and folder not in einordnen.BOT_FOLDERS:
            raise BotError("Diesen Ordner kenne ich nicht.")
        result = {}

        def work():
            with self.lock:
                group = next((g for g in (self.review or {}).get("senders", []) if g["address"] == address), None)
            if not group:
                raise BotError("Diesen Absender habe ich in „Prüfen“ nicht (mehr). Lade die Liste neu.")
            run = self._new_run(REVIEW_KINDS[kind])
            if kind == "keep":
                run["kept"] = [address]
            stayed = []

            def fn(box):
                if "all" not in box.special:
                    raise BotError("Gmail zeigt mir „Alle Nachrichten“ nicht (Gmail-Einstellungen → Labels).")
                trash = box.trash() if kind == "ads" else ""
                if kind == "folder":
                    box.create_label(folder)
                box.select(box.special["all"], write=True)
                found = box.find([m["msgid"] for m in group["mails"]])
                now = box.meta(sorted(found.values()))
                check = postfach.utf7(einordnen.CHECK)
                # still labelled „Prüfen“? The user may have sorted some of them himself in between.
                here = [dict(m, uid=found[m["msgid"]], now=now[found[m["msgid"]]]) for m in group["mails"]
                        if check in now.get(found.get(m["msgid"]), {}).get("labels", [])]
                run["missing"] = len(group["mails"]) - len(here)

                def item(m, **how):
                    return dict({"msgid": m["msgid"], "from": group["from"], "address": address,
                                 "subject": m["subject"][:140], "label": "", "trash": False, "moved": False,
                                 "reason": "deine Entscheidung in „Prüfen“",
                                 "inbox": "\\Inbox" in m["now"]["labels"],
                                 "own_labels": [x for x in m["now"]["labels"] if not x.startswith("\\")]}, **how)
                if kind == "ads":
                    stayed.extend(m for m in here if einordnen.review_guard(dict(m, flags=m["now"]["flags"])))
                    gone = [m for m in here if m not in stayed]
                    if gone:
                        self._write_down(run, [item(m, trash=True) for m in gone])
                        box.move([m["uid"] for m in gone], trash)
                elif kind == "folder" and here:
                    self._write_down(run, [item(m, unlabel=einordnen.CHECK, label=folder) for m in here])
                    box.add_labels([m["uid"] for m in here], [postfach.utf7(folder)])
                    box.remove_label([m["uid"] for m in here], einordnen.CHECK)
                elif here:
                    # outside the inbox a mail without any folder would only be in „Alle Nachrichten“: „Sonstiges“
                    away = [m for m in here if "\\Inbox" not in m["now"]["labels"]]
                    self._write_down(run, [item(m, unlabel=einordnen.CHECK, kept=True,
                                                label=einordnen.OTHER if m in away else "") for m in here])
                    if away:
                        box.create_label(einordnen.OTHER)
                        box.add_labels([m["uid"] for m in away], [postfach.utf7(einordnen.OTHER)])
                    box.remove_label([m["uid"] for m in here], einordnen.CHECK)
                return len(here) - len(stayed)
            done = self._connected(fn)
            with self.lock:
                if kind == "ads":
                    if address in self.kept:
                        self.kept.remove(address)
                    if address not in self.rules:
                        self.rules[address] = {"since": self.clock(), "run": run["id"]}
                        run["rules"].append(address)
                        if run not in self.runs:
                            self.runs = (self.runs + [run])[-KEEP_RUNS:]
                    text = "%s von %s in den Papierkorb, Regel für den Absender angelegt." % (
                        plural(done, "Mail", "Mails"), group["name"])
                    if stayed:
                        text += (" %s in „Prüfen“, weil Rechnung, Bestellung, Konto, Vertrag oder von dir markiert "
                                 "bzw. beantwortet." % plural(len(stayed), "Mail bleibt", "Mails bleiben"))
                elif kind == "keep":
                    self._keep([address])
                    text = "%s behältst du: %s aus „Prüfen“ genommen%s." % (
                        group["name"], plural(done, "Mail", "Mails"),
                        ", sie liegen jetzt in „Sonstiges“" if self.settings().get("mailbot_archivieren") else "")
                else:
                    text = "%s von %s nach „%s“ gelegt." % (plural(done, "Mail", "Mails"), group["name"], folder)
                if run["missing"]:
                    text += " %s nicht mehr in „Prüfen“ gefunden." % plural(run["missing"], "Mail habe ich",
                                                                            "Mails habe ich")
                self.seen.update(dict.fromkeys(m["msgid"] for m in group["mails"]))
                if kind == "keep":                     # „Behalten“: never sorted again
                    self.hold.update(dict.fromkeys(m["msgid"] for m in group["mails"]))
                if self.review:                        # what stayed in „Prüfen“ stays in the list
                    left = [x for x in group["mails"] if x["msgid"] in {m["msgid"] for m in stayed}]
                    rest = dict(group, mails=left, count=len(left), guarded=len(left),
                                subjects=list(dict.fromkeys(x["subject"] for x in left))[:3])
                    self.review["senders"] = [rest if g["address"] == address else g
                                              for g in self.review["senders"] if g["address"] != address or left]
                self.note = result["text"] = text
            self.save()
        busy = self._job(work, False, "Ändere dein Postfach")
        if busy:
            raise BotError(busy)
        if "text" not in result:
            raise BotError(self.note)
        return result["text"]

    # ------------------------------------------------------------------ once: sorted mails out of the inbox
    def _sweep(self, box, run):
        """Every mail in the inbox that carries one of the bot's folders leaves the inbox; the folder stays. The open
        folder must be the inbox, writable. Returns how many."""
        known = self._known()
        spelled = {postfach.utf7(x): x for x in list(einordnen.BOT_FOLDERS) + [einordnen.CHECK]}
        meta = box.meta(sorted(box.search("ALL")))
        groups = {}
        for m in meta.values():
            label = next((spelled[x] for x in m["labels"] if x in spelled), None)
            if label:                                          # one folder per mail is enough to move it
                groups.setdefault(label, []).append(m)
        for label, group in sorted(groups.items()):
            self._write_down(run, [{
                "msgid": m["msgid"], "from": known.get(m["msgid"], ("", ""))[0], "address": "",
                "subject": known.get(m["msgid"], ("", ""))[1], "label": "", "trash": False, "moved": False,
                "archived": True, "folder": label, "reason": "schon sortiert, aus dem Posteingang genommen",
                "own_labels": [x for x in m["labels"] if not x.startswith("\\")]} for m in group])
            box.move([m["uid"] for m in group], postfach.utf7(label))     # also keeps the label on
        return sum(len(g) for g in groups.values())

    def backfill(self):
        """Takes every mail the bot sorted earlier out of the inbox, once. Can be undone."""
        if not self.settings().get("mailbot_archivieren"):
            raise BotError("Schalte zuerst „Posteingang leer halten“ ein (Einstellungen → Mail-Bot).")
        result = {}

        def work():
            run = self._new_run(BACKFILL)

            def fn(box):
                box.select("INBOX", write=True)
                return self._sweep(box, run)
            n = self._connected(fn)
            with self.lock:
                self.backfilled = True
                self.note = result["text"] = (
                    "%s aus dem Posteingang genommen. Sie liegen weiter in ihren Ordnern." % plural(n, "Mail", "Mails")
                    if n else "Im Posteingang liegt nichts mehr, das schon sortiert ist.")
            self.save()
        busy = self._job(work, False, "Nehme sortierte Mails aus dem Posteingang")
        if busy:
            raise BotError(busy)
        if "text" not in result:
            raise BotError(self.note)
        return result["text"]

    # ------------------------------------------------------------------ undo
    def _undoable(self):
        with self.lock:
            return next((r for r in reversed(self.runs) if not r.get("undone") and (r["mails"] or r["rules"])), None)

    def undo(self, ident):
        """Takes the last run back: out of the trash, labels off, rules gone."""
        result = {}

        def work():
            run = self._undoable()
            if not run or run["id"] != ident:
                raise BotError("Nur der letzte Lauf lässt sich zurücknehmen.")
            counts = self._connected(lambda box: self._undo(box, run)) if run["mails"] else (0, 0, 0, 0)
            with self.lock:
                # undone means: he was wrong. Neither the mails nor these senders are touched again.
                self.seen.update(dict.fromkeys(m["msgid"] for m in run["mails"]))
                self.hold.update(dict.fromkeys(m["msgid"] for m in run["mails"]))     # undone: leave them alone
                senders = {m["address"] for m in run["mails"] if m["trash"]} | set(run["rules"])
                ruled = sorted(a for a in senders if a in self.rules)      # also an older rule that struck in this run
                for address in run.get("kept") or []:                     # „Behalten“ taken back
                    if address in self.kept:
                        self.kept.remove(address)
                self._keep(sorted(senders))
                if run["kind"] == BACKFILL:
                    self.backfilled = False                                # offer it again
                run["undone"] = True
                text = "Zurückgenommen: %d aus dem Papierkorb geholt, %d Ordner-Zuordnungen entfernt, %s gelöscht." % (
                    counts[0], counts[1], plural(len(ruled), "Regel", "Regeln"))
                if counts[3]:
                    text += " %s wieder im Posteingang oder in „Prüfen“." % plural(counts[3], "Mail liegt", "Mails liegen")
                if counts[2]:
                    text += " %s ich nicht mehr gefunden (verschoben oder von Gmail schon geleert)." % plural(
                        counts[2], "Mail habe", "Mails habe")
                filtered = [a for a in ruled if a in self.exported]
                if filtered:
                    text += (" Falls du die Filterdatei in Gmail importiert hast: Lösch dort die Filter mit dem Label "
                             "„%s“ für %s." % (einordnen.FILTER_LABEL, ", ".join(filtered)))
                self.note = result["text"] = text
            self.save()
        busy = self._job(work, False, "Nehme den letzten Lauf zurück")
        if busy:
            raise BotError(busy)
        if "text" not in result:
            raise BotError(self.note)
        return result["text"]

    def _undo(self, box, run):
        restored = unlabeled = missing = 0
        trashed = [m for m in run["mails"] if m["trash"]]
        if trashed:
            box.select(box.trash(), write=True)
            found = box.find([m["msgid"] for m in trashed])
            if found:
                box.move(sorted(found.values()), "INBOX")
            restored = len(found)
            missing += len(trashed) - len(found)
            back = [m for m in trashed if m["msgid"] in found and m.get("own_labels")]
            if back:                                              # Gmail may have dropped the user's own labels
                box.select("INBOX", write=True)
                for m in back:
                    hit = box.find([m["msgid"]])
                    if hit:
                        box.add_labels(list(hit.values()), m["own_labels"])
                        if m.get("inbox") is False:               # it was not in the inbox: out again
                            box.move(list(hit.values()), next((x for x in m["own_labels"] if x.startswith(
                                postfach.JARVIS_PREFIX)), m["own_labels"][0]))
        moved = {}
        for m in run["mails"]:
            if m["moved"] and not m["trash"]:
                moved.setdefault(m["label"], []).append(m)
        leftover = []
        for label, group in sorted(moved.items()):
            box.select(postfach.utf7(label), write=True)
            found = box.find([m["msgid"] for m in group])
            if found:
                box.move(sorted(found.values()), "INBOX")        # leaving the folder takes the label off
            unlabeled += len(found)
            leftover += [m for m in group if m["msgid"] not in found]
        labeled = {}
        for m in [m for m in run["mails"] if m["label"] and not m["moved"] and not m["trash"]] + leftover:
            labeled.setdefault(m["label"], []).append(m)
        if labeled:
            if "all" not in box.special:
                raise BotError("Gmail zeigt mir „Alle Nachrichten“ nicht, die Ordner-Zuordnungen bleiben.")
            box.select(box.special["all"], write=True)
            for label, group in sorted(labeled.items()):
                found = box.find([m["msgid"] for m in group])
                if found:
                    box.remove_label(sorted(found.values()), label)
                unlabeled += len(found)
                missing += len(group) - len(found)
        returned = 0
        archived = {}
        for m in run["mails"]:
            if m.get("archived"):
                archived.setdefault(m["folder"], []).append(m)
        for label, group in sorted(archived.items()):            # back into the inbox, the label stays
            box.select(postfach.utf7(label), write=True)
            found = box.find([m["msgid"] for m in group])
            if found:
                box.move(sorted(found.values()), "INBOX")        # leaving the folder takes the label off …
                box.select("INBOX", write=True)
                hit = box.find(sorted(found))
                if hit:
                    box.add_labels(sorted(hit.values()), [postfach.utf7(label)])     # … so it goes back on
            returned += len(found)
            missing += len(group) - len(found)
        relabel = {}
        for m in run["mails"]:
            if m.get("unlabel"):
                relabel.setdefault(m["unlabel"], []).append(m)
        if relabel:
            if "all" not in box.special:
                raise BotError("Gmail zeigt mir „Alle Nachrichten“ nicht, die Mails bekommen ihr Label nicht zurück.")
            box.select(box.special["all"], write=True)
            for label, group in sorted(relabel.items()):         # e.g. back into „Prüfen“
                found = box.find([m["msgid"] for m in group])
                if found:
                    box.add_labels(sorted(found.values()), [postfach.utf7(label)])
                returned += len(found)
                missing += len(group) - len(found)
        return restored, unlabeled, missing, returned

    # ------------------------------------------------------------------ rules
    def remove_rule(self, address):
        with self.lock:
            if address not in self.rules:
                raise BotError("Diese Regel gibt es nicht.")
            self._keep([address])
            exported = address in self.exported
        self.save()
        return "Regel gelöscht, %s behältst du.%s" % (address, " Falls importiert: Lösch auch den Gmail-Filter mit dem "
                                                      "Label „%s“." % einordnen.FILTER_LABEL if exported else "")

    def forget_kept(self, address):
        with self.lock:
            if address not in self.kept:
                raise BotError("Diesen Absender habe ich mir nicht gemerkt.")
            self.kept.remove(address)
        self.save()
        return "%s darf wieder als Werbung gelten." % address

    def filter_file(self):
        with self.lock:
            addresses = sorted(self.rules)
            if not addresses:
                raise BotError("Es gibt noch keine Regeln.")
            self.exported = sorted(set(self.exported) | set(addresses))
        self.save()
        return einordnen.gmail_filter_xml(addresses), len(addresses)

    # ------------------------------------------------------------------ on its own
    def automatic(self):
        """One automatic run: sorts and applies the approved rules. New advertising senders are proposed."""
        def work():
            s = self.settings()
            plan = self.look(auto=True)
            # a repeat advertiser is always only proposed, even when new senders may go without asking
            propose = [e for e in plan["mails"] if e["action"] == "trash" and not e["rule"]
                       and (e.get("repeat") or not s.get("mailbot_auto_neu"))]
            ids = {e["msgid"] for e in propose}
            direct = [e for e in plan["mails"] if e["msgid"] not in ids]
            rules = sorted(set(plan["new_rules"]) - {e["address"] for e in propose}) if s.get("mailbot_auto_neu") else []
            run = self._execute(direct, rules, plan["validity"], "automatisch")
            with self.lock:
                self.seen.update(dict.fromkeys(e["msgid"] for e in direct))
                if propose:
                    old = self.plan if self.plan and self.plan.get("validity") == plan["validity"] else None
                    merged = (old["mails"] if old else []) + propose
                    self.plan = {"id": uuid.uuid4().hex[:12], "time": self.clock(), "kind": "proposal",
                                 "validity": plan["validity"], "mails": merged, "checked": len(merged),
                                 "skipped": 0, "problem": "",
                                 "new_rules": sorted(set(plan["new_rules"]) | set(old["new_rules"] if old else []))}
                self.note = plan["problem"] or (summary(run) if run["mails"] else "")
            if plan.get("remaining") and not plan["problem"]:
                text = self._go_on(plan["remaining"])
                with self.lock:
                    self.note = (self.note + " " + text).strip()
            self.save()
        return self._job(work, False)

    def tick(self):
        s = self.settings()
        minutes = _int(s.get("mailbot_automatik"), 0)
        with self.lock:
            due = minutes > 0 and self.confirmed and self.clock() - self.last_auto >= 60 * minutes
            waiting = bool(self.plan and self.plan.get("kind") == "preview")      # the user has not answered yet
        if not due or waiting or self.working.locked() or self.blocked(s):
            return False
        with self.lock:
            self.last_auto = self.clock()                  # also after a failure: not again every half minute
        self.save()
        self.automatic()
        return True

    def run(self):
        """Background loop."""
        while True:
            time.sleep(TICK_S)
            try:
                self.tick()
            except Exception as e:
                protokoll.fehler("Mail-Bot, Hintergrund: %s" % type(e).__name__)

    # ------------------------------------------------------------------ telling
    def status(self):
        s = self.settings()
        why = self.blocked(s)
        now = self.clock()
        midnight = datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        undoable = self._undoable()
        with self.lock:
            today = [r for r in self.runs if r["time"] >= midnight and not r.get("undone")]
            mails = [m for r in today for m in r["mails"]]
            report = {"runs": len(today), "sorted": sum(kind_of(m) == "sorted" for m in mails),
                      "trashed": sum(m["trash"] for m in mails), "rules": sum(len(r["rules"]) for r in today),
                      "archived": sum(kind_of(m) == "archived" for m in mails),
                      "mails": [{"from": m["from"], "subject": m["subject"], "target": target_of(m),
                                 "reason": m.get("reason") or ""} for m in reversed(mails)][:SHOW_MAILS]}
            last = None
            if undoable:
                kinds = [kind_of(m) for m in undoable["mails"]]
                last = {"id": undoable["id"], "time": clock_text(undoable["time"], now), "kind": undoable["kind"],
                        "sorted": kinds.count("sorted"), "trashed": kinds.count("trash"),
                        "archived": kinds.count("archived"), "kept": kinds.count("kept"),
                        "rules": len(undoable["rules"])}
            return {"ok": True, "blocked": why, "automatic": _int(s.get("mailbot_automatik"), 0),
                    "confirmed": self.confirmed, "archive": bool(s.get("mailbot_archivieren")),
                    "count": _int(s.get("mailbot_anzahl"), 200), "auto_new": bool(s.get("mailbot_auto_neu")),
                    "business": s.get("mailbot_geschaeft") or "",
                    "progress": dict(self.progress) if self.progress else None,
                    "plan": plan_view(self.plan, now) if self.plan else None, "today": report, "last": last,
                    "rules": sorted(self.rules), "kept": sorted(self.kept), "note": self.note,
                    "review": review_view(self.review, now) if self.review else None,
                    "backfill": bool(s.get("mailbot_archivieren")) and not self.backfilled,
                    "folders": list(einordnen.BOT_FOLDERS)}

    def command(self, text):
        """Called by the chat: the answer if the sentence is meant for this bot, else None."""
        s = self.settings()
        kind = voice_command(text, s.get("name"))
        if not kind or not any(p["id"] == NAME for p in self.app.plugins.aktive()):
            return None
        return self.open(kind)

    def open(self, kind="scan"):
        if kind == "show":
            return "Das Fenster „Mail“ ist offen."
        with self.lock:
            pending = self.plan is not None
        if pending:
            return "Es wartet schon eine Vorschau im Fenster „Mail“. Entscheide dort mit „Ja, machen“ oder „Nein“."
        why = self.start_preview()
        return why or STARTED


def plural(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


def clock_text(t, now):
    return time.strftime("%H:%M" if now - t < 20 * 3600 else "%d.%m. %H:%M", time.localtime(t))


def kind_of(m):
    """What happened to a mail in a run: "trash", "archived" (only out of the inbox), "kept" (label „Prüfen“ off) or
    "sorted"."""
    if m["trash"]:
        return "trash"
    if m.get("kept"):
        return "kept"
    if m.get("archived"):
        return "archived"
    return "sorted"


def target_of(m):
    return {"trash": "Papierkorb", "archived": "aus dem Posteingang (%s)" % m.get("folder", ""),
            "kept": "behalten, raus aus „Prüfen“"}.get(kind_of(m)) or m["label"]


def review_view(review, now):
    """What the window shows of the folder „Prüfen“: no message ids, nothing the user cannot already see."""
    senders = review["senders"]
    return {"time": clock_text(review["time"], now), "total": sum(g["count"] for g in senders),
            "unknown": review["unknown"], "count": len(senders),
            "senders": [{"address": g["address"], "name": g["name"], "count": g["count"], "subjects": g["subjects"],
                         "reason": g["reason"], "guarded": g["guarded"]} for g in senders[:SHOW_SENDERS]],
            "more": max(0, len(senders) - SHOW_SENDERS)}


def summary(run):
    kinds = [kind_of(m) for m in run["mails"]]
    text = "Erledigt: %s einsortiert, %s in den Papierkorb, %s angelegt." % (
        plural(kinds.count("sorted"), "Mail", "Mails"), plural(kinds.count("trash"), "Werbemail", "Werbemails"),
        plural(len(run["rules"]), "Regel", "Regeln"))
    if kinds.count("archived"):
        text += " Schon sortiert und jetzt aus dem Posteingang genommen: %s." % plural(
            kinds.count("archived"), "Mail", "Mails")
    if run.get("missing"):
        text += " Unangetastet, weil inzwischen geändert: %s." % plural(run["missing"], "Mail", "Mails")
    return text


def plan_view(plan, now):
    """What the window shows of a waiting plan."""
    mails = plan["mails"]
    labels, senders = {}, {}
    for e in mails:
        if e["action"] == "label":
            labels[e["label"]] = labels.get(e["label"], 0) + 1
        if e["action"] == "trash":
            x = senders.setdefault(e["address"], {"address": e["address"], "name": e["name"], "count": 0,
                                                  "subjects": [], "new_rule": e["address"] in plan["new_rules"],
                                                  "old_rule": e["rule"], "repeat": False})
            x["count"] += 1
            x["repeat"] = x["repeat"] or bool(e.get("repeat"))
            if len(x["subjects"]) < 3:
                x["subjects"].append(e["subject"])
    acting = [e for e in mails if e["action"] != "none"]
    return {"id": plan["id"], "kind": plan["kind"], "time": clock_text(plan["time"], now), "checked": plan["checked"],
            "remaining": plan.get("remaining") or 0,
            "sort": sum(e["action"] == "label" for e in mails), "trash": sum(e["action"] == "trash" for e in mails),
            "rules": len(plan["new_rules"]), "labels": [{"name": k, "count": v} for k, v in sorted(labels.items())],
            "senders": sorted(senders.values(), key=lambda x: (-x["count"], x["address"])),
            "mails": [{"from": e["from"], "subject": e["subject"], "target": e["label"] or "Papierkorb",
                       "address": e["address"], "trash": e["action"] == "trash", "reason": e["reason"]}
                      for e in acting[:SHOW_MAILS]], "more": max(0, len(acting) - SHOW_MAILS)}


def _tool(ktx, args):
    bot = ktx.app.dienste.get(NAME)
    if not bot:
        return "NICHT AUSGEFÜHRT: Der Mail-Bot ist aus."
    answer = bot.open("scan")
    ktx.senden({"t": "aktion", "typ": "mailbot_zeigen"})
    return answer


def einrichten(app):
    bot = MailBot(app)
    app.dienste[NAME] = bot

    def route(fn):
        """Mail is private: every route works on this PC only. fn(a) returns the answer."""
        def handler(a):
            if a.geraet:
                return 403, {"ok": False, "fehler": "Den Mail-Bot bedienst du nur am PC."}
            try:
                return fn(a)
            except BotError as e:
                return 409, {"ok": False, "fehler": str(e)}
        return handler

    def text_field(a, key):
        value = a.daten.get(key)
        if not isinstance(value, str) or not value:
            raise BotError("Angabe fehlt: %s" % key)
        return value

    def check(a):
        why = bot.start_preview()
        if why:
            raise BotError(why)
        return {"ok": True}

    def cancel(a):
        bot.stop.set()
        return {"ok": True}

    def apply(a):
        without = a.daten.get("ohne") or []
        if not isinstance(without, list):
            raise BotError("„ohne“ muss eine Liste sein.")
        return {"ok": True, "text": bot.apply(text_field(a, "id"), without)}

    def export(a):
        xml, n = bot.filter_file()
        return {"ok": True, "xml": xml, "anzahl": n}

    base = "/api/plugin/mailbot/"
    app.route("GET", base + "status", route(lambda a: bot.status()))
    app.route("POST", base + "pruefen", route(check))
    app.route("POST", base + "abbrechen", route(cancel))
    app.route("POST", base + "anwenden", route(apply))
    app.route("POST", base + "verwerfen", route(lambda a: {"ok": True, "text": bot.discard(text_field(a, "id"))}))
    app.route("POST", base + "rueckgaengig", route(lambda a: {"ok": True, "text": bot.undo(text_field(a, "id"))}))
    app.route("POST", base + "regel", route(lambda a: {"ok": True, "text": bot.remove_rule(text_field(a, "adresse"))}))
    app.route("POST", base + "behalten", route(
        lambda a: {"ok": True, "text": bot.forget_kept(text_field(a, "adresse"))}))
    app.route("POST", base + "filterdatei", route(export))

    def review(a):
        why = bot.start_review()
        if why:
            raise BotError(why)
        return {"ok": True}

    def decide(a):
        folder = a.daten.get("ordner") or ""
        return {"ok": True, "text": bot.review_act(text_field(a, "adresse"), text_field(a, "wahl"),
                                                   folder if isinstance(folder, str) else "")}
    app.route("POST", base + "pruefliste", route(review))
    app.route("POST", base + "pruefliste/entscheiden", route(decide))
    app.route("POST", base + "aus_posteingang", route(lambda a: {"ok": True, "text": bot.backfill()}))
    if "postfach_aufraeumen" not in REGISTER:
        registrieren(Werkzeug(
            "postfach_aufraeumen", "Räumt das Gmail-Postfach des Nutzers auf, wenn er das verlangt (z. B. „Räum mein "
            "Postfach auf“): Der Mail-Bot sortiert und zeigt im Fenster „Mail“ eine Vorschau. Geändert wird erst, wenn "
            "der Nutzer dort selbst klickt. Du bekommst keine Mail-Inhalte und kannst nichts bestätigen.", {}, _tool,
            "lesen", verfuegbar=lambda k: bool(k.app.dienste.get(NAME) and k.s.get("mailbot_an") and k.s.get("mail_an")
                                               and getattr(k, "nutzer_am_pc", True))))
    app.hintergrund.append(bot.run)
