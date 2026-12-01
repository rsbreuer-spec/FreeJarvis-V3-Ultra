# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""A pretend Gmail IMAP server for tests: real imaplib talks to it over a socket, so the commands are checked exactly
as they would go to Google. It records every command. Nothing here reaches the internet."""
import re
import socketserver
import threading

TRASH, ALL, SENT = "[Gmail]/Papierkorb", "[Gmail]/Alle Nachrichten", "[Gmail]/Gesendet"
_PART = re.compile(r'"((?:[^"\\]|\\.)*)"|\(([^)]*)\)|(\S+)')


def _words(text):
    """The arguments of a command: quoted strings, (lists) and atoms."""
    out = []
    for m in _PART.finditer(text):
        if m.group(1) is not None:
            out.append(re.sub(r"\\(.)", r"\1", m.group(1)))
        elif m.group(2) is not None:
            out.append(_words(m.group(2)))
        else:
            out.append(m.group(3))
    return out


def _q(text):
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


class ScheinGmail(object):
    def __init__(self):
        self.mails = {}              # msgid -> {"raw", "flags", "labels", "trash"}
        self.labels = set()
        self.befehle = []            # every command line after the tag, in order
        self.uids = {}               # folder -> {msgid: uid}
        self.naechste_uid, self.naechste_id = 1, 1000
        self.uidvalidity = "7"
        self.faehigkeiten = "IMAP4rev1 UIDPLUS MOVE X-GM-EXT-1"
        self.passwort_ok = True
        self.ablehnen = ""           # a command containing this is answered with NO
        self.sperre = threading.RLock()
        schein = self

        class H(socketserver.StreamRequestHandler):
            def send(self, data):
                self.wfile.write(data if isinstance(data, bytes) else data.encode("utf-8"))

            def handle(self):
                folder = None
                self.send("* OK Gimap ready\r\n")
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    tag, _, rest = line.decode("utf-8", "replace").rstrip("\r\n").partition(" ")
                    command, _, args = rest.partition(" ")
                    command = command.upper()
                    with schein.sperre:
                        schein.befehle.append("LOGIN" if command == "LOGIN" else rest)
                        if schein.ablehnen and schein.ablehnen in rest:
                            self.send("%s NO nein\r\n" % tag)
                            continue
                        if command == "CAPABILITY":
                            self.send("* CAPABILITY %s\r\n" % schein.faehigkeiten)
                        elif command == "LOGIN":
                            if not schein.passwort_ok:
                                self.send("%s NO [AUTHENTICATIONFAILED] Invalid credentials\r\n" % tag)
                                continue
                        elif command == "LOGOUT":
                            self.send("* BYE\r\n%s OK bye\r\n" % tag)
                            return
                        elif command == "LIST":
                            for flags, name in (("\\HasNoChildren", "INBOX"), ("\\All \\HasNoChildren", ALL),
                                                ("\\HasNoChildren \\Sent", SENT), ("\\HasNoChildren \\Trash", TRASH)):
                                self.send('* LIST (%s) "/" %s\r\n' % (flags, _q(name)))
                        elif command in ("SELECT", "EXAMINE"):
                            folder = (_words(args)[0], command == "SELECT")
                            self.send("* %d EXISTS\r\n* OK [UIDVALIDITY %s]\r\n" %
                                      (len(schein.in_ordner(folder[0])), schein.uidvalidity))
                            self.send("%s OK [%s] done\r\n" % (tag, "READ-WRITE" if folder[1] else "READ-ONLY"))
                            continue
                        elif command == "CREATE":
                            name = _words(args)[0]
                            if name in schein.labels:
                                self.send("%s NO [ALREADYEXISTS] there\r\n" % tag)
                                continue
                            schein.labels.add(name)
                        elif command == "UID" and folder:
                            sub, _, args = args.partition(" ")
                            sub = sub.upper()
                            if sub in ("STORE", "MOVE") and not folder[1]:
                                self.send("%s NO folder is read only\r\n" % tag)
                                continue
                            schein.uid(self, sub, args, folder[0])
                        else:
                            self.send("%s BAD unknown command\r\n" % tag)
                            continue
                    self.send("%s OK done\r\n" % tag)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.srv = Server(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stopp(self):
        self.srv.shutdown()
        self.srv.server_close()

    def leeren(self):
        with self.sperre:
            self.mails, self.labels, self.befehle, self.uids = {}, set(), [], {}
            self.uidvalidity, self.passwort_ok, self.ablehnen = "7", True, ""
            self.faehigkeiten = "IMAP4rev1 UIDPLUS MOVE X-GM-EXT-1"

    # ------------------------------------------------------------------ the mailbox
    def neu(self, von, betreff, text="Hallo", an="ich@gmail.com", abmelden=False, flags=(), labels=("\\Inbox",),
            kopf=""):
        with self.sperre:
            self.naechste_id += 1
            raw = "From: %s\r\nTo: %s\r\nSubject: %s\r\n" % (von, an, betreff)
            if abmelden:
                raw += "List-Unsubscribe: <mailto:weg@example.com>\r\n"
            raw += kopf + "Content-Type: text/plain; charset=utf-8\r\n\r\n" + text + "\r\n"
            msgid = str(self.naechste_id)
            self.mails[msgid] = {"raw": raw.encode("utf-8"), "flags": set(flags), "labels": set(labels), "trash": False}
            return msgid

    def in_ordner(self, folder):
        """{uid: msgid} of a folder."""
        def drin(m):
            if folder == TRASH:
                return m["trash"]
            if m["trash"]:
                return False
            if folder == ALL:
                return True
            return {"INBOX": "\\Inbox", SENT: "\\Sent"}.get(folder, folder) in m["labels"]
        known = self.uids.setdefault(folder, {})
        for msgid, m in self.mails.items():
            if drin(m) and msgid not in known:
                known[msgid] = self.naechste_uid
                self.naechste_uid += 1
            elif not drin(m):
                known.pop(msgid, None)
        return {uid: msgid for msgid, uid in known.items()}

    def uid(self, h, sub, args, folder):
        here = self.in_ordner(folder)
        if sub == "SEARCH":
            w = _words(args)
            hits = sorted(here)
            if w[0] == "X-GM-MSGID":
                hits = [u for u in hits if here[u] == w[1]]
            elif w[0] == "X-GM-RAW":
                query = dict(re.findall(r"(\w+):(\S+)", w[1]))
                hits = [u for u in hits if self._passt(self.mails[here[u]], query)]
            elif w[0] != "ALL":
                hits = []
            h.send("* SEARCH %s\r\n" % " ".join(map(str, hits)))
            return
        which, _, rest = args.partition(" ")
        uids = [int(x) for x in which.split(",") if int(x) in here]
        for n, u in enumerate(uids, 1):
            msgid = here[u]
            m = self.mails[msgid]
            if sub == "FETCH" and "X-GM-MSGID" in rest:
                own = {"INBOX": "\\Inbox"}.get(folder, folder)
                h.send("* %d FETCH (X-GM-MSGID %s X-GM-LABELS (%s) UID %d FLAGS (%s))\r\n" % (
                    n, msgid, " ".join(_q(x) for x in sorted(m["labels"]) if x != own), u, " ".join(sorted(m["flags"]))))
            elif sub == "FETCH":
                head, _, body = m["raw"].partition(b"\r\n\r\n")
                if "HEADER.FIELDS" in rest:
                    wanted = re.search(r"HEADER\.FIELDS \(([^)]*)\)", rest).group(1).lower().split()
                    data = b"".join(z + b"\r\n" for z in head.split(b"\r\n")
                                    if z.split(b":")[0].decode().lower() in wanted) + b"\r\n"
                    name = "BODY[HEADER.FIELDS (X)]"
                else:
                    size = int(re.search(r"<0\.(\d+)>", rest).group(1))
                    data, name = m["raw"][:size], "BODY[]<0>"
                if ".PEEK" not in rest:
                    m["flags"].add("\\Seen")
                h.send("* %d FETCH (UID %d %s {%d}\r\n" % (n, u, name, len(data)))
                h.send(data)
                h.send(")\r\n")
            elif sub == "STORE":
                w = _words(rest)
                if w[0] == "+X-GM-LABELS":
                    m["labels"].update(w[1])
                elif w[0] == "-X-GM-LABELS":
                    m["labels"].difference_update(w[1])
                else:
                    raise AssertionError("unexpected STORE " + rest)
            elif sub == "MOVE":
                target = _words(rest)[0]
                if folder not in ("INBOX", TRASH, ALL, SENT):
                    m["labels"].discard(folder)
                if target == TRASH:
                    m["trash"] = True
                    m["labels"] = {x for x in m["labels"] if x.startswith("\\") and x != "\\Inbox"}
                else:
                    m["trash"] = False
                    if folder == "INBOX":
                        m["labels"].discard("\\Inbox")
                    m["labels"].add("\\Inbox" if target == "INBOX" else target)

    @staticmethod
    def _passt(m, query):
        head = m["raw"].partition(b"\r\n\r\n")[0].decode("utf-8", "replace").lower()
        for key, value in query.items():
            if key in ("from", "to"):
                line = next((z for z in head.split("\r\n") if z.startswith(key + ":")), "")
                if value.lower() not in line:
                    return False
            if key == "is" and value == "read" and "\\Seen" not in m["flags"]:
                return False
        return True
