# Mail-Bot plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Gmail over IMAP, reduced to what the bot may do.

Reading: list folders, open a folder, search, fetch with BODY.PEEK (nothing is marked as read).
Changing: create a folder (Gmail: a label), add or remove a label, move messages.

There is deliberately no way to send, to append, to delete a folder, to set the flag "deleted", to expunge or to close a
folder (CLOSE expunges). "Throwing away" means moving into Gmail's trash, which Gmail empties after 30 days.
"""
import base64
import email
import re

JARVIS_PREFIX = "Jarvis/"
CHUNK = 100                       # messages per command, so that no command line grows too long


class MailboxError(Exception):
    pass


def utf7(text):
    """Modified UTF-7 (RFC 3501), the way IMAP and Gmail spell folder and label names."""
    out, buf = [], []

    def flush():
        if buf:
            raw = base64.b64encode("".join(buf).encode("utf-16-be")).decode("ascii")
            out.append("&" + raw.rstrip("=").replace("/", ",") + "-")
            buf.clear()
    for ch in text:
        if 0x20 <= ord(ch) <= 0x7e:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def quote(text):
    if re.search(r"[\r\n\x00]", text) or not text.isascii():
        raise MailboxError("Ungültiger Ordnername.")
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def _chunks(items):
    items = list(items)
    for i in range(0, len(items), CHUNK):
        yield items[i:i + CHUNK]


_TOKEN = re.compile(rb'\s*(?:"((?:[^"\\]|\\.)*)"|([^\s()"]+)|(\)))')


def _labels(blob):
    """(labels as Gmail spells them, the line without that part)."""
    start = blob.find(b"X-GM-LABELS (")
    if start < 0:
        return [], blob
    pos, out = start + len(b"X-GM-LABELS ("), []
    while True:
        m = _TOKEN.match(blob, pos)
        if not m:
            break
        pos = m.end()
        if m.group(3):
            break
        raw = re.sub(rb"\\(.)", rb"\1", m.group(1)) if m.group(1) is not None else m.group(2)
        out.append(raw.decode("ascii", "replace"))
    return out, blob[:start] + blob[pos:]


def parse_meta(data):
    """The answer of FETCH (UID FLAGS X-GM-MSGID X-GM-LABELS) as {uid: {"uid", "msgid", "flags", "labels"}}."""
    lines = []
    for item in data or []:
        if isinstance(item, tuple):                    # a label sent as a literal: put it back as a quoted string
            literal = item[1].replace(b"\\", b"\\\\").replace(b'"', b'\\"')
            part = re.sub(rb"\{\d+\}\s*$", b"", item[0]) + b'"' + literal + b'"'
        elif isinstance(item, bytes):
            part = item
        else:
            continue
        if re.match(rb"^\d+ \(", part) or not lines:
            lines.append(part)
        else:
            lines[-1] += part
    out = {}
    for line in lines:
        labels, rest = _labels(line)
        uid = re.search(rb"\bUID (\d+)", rest)
        msgid = re.search(rb"\bX-GM-MSGID (\d+)", rest)
        flags = re.search(rb"\bFLAGS \(([^)]*)\)", rest)
        if uid and msgid:
            out[int(uid.group(1))] = {"uid": int(uid.group(1)), "msgid": msgid.group(1).decode(),
                                      "flags": flags.group(1).decode("ascii", "replace").split() if flags else [],
                                      "labels": labels}
    return out


class Gmail(object):
    """c: a logged-in imaplib connection. The caller logs out."""

    def __init__(self, c):
        self.c = c
        typ, data = c.capability()
        caps = b" ".join(x for x in data if isinstance(x, bytes)).upper().split()
        if b"X-GM-EXT-1" not in caps:
            raise MailboxError("Der Mail-Bot arbeitet nur mit Gmail (Server imap.gmail.com).")
        if b"MOVE" not in caps:
            raise MailboxError("Der Mailserver kann keine Mails verschieben (MOVE fehlt). Ich ändere nichts.")
        self.special = self._special_folders()

    def _special_folders(self):
        """{"trash" | "all" | "sent": folder name as the server spells it}; Gmail translates the names."""
        typ, data = self.c.list()
        out = {}
        for item in data or []:
            if isinstance(item, tuple):
                head, name = item[0], item[1].decode("ascii", "replace")
            elif isinstance(item, bytes):
                head = item
                m = re.search(rb'"((?:[^"\\]|\\.)*)"\s*$', item) or re.search(rb"(\S+)\s*$", item)
                name = re.sub(r"\\(.)", r"\1", m.group(1).decode("ascii", "replace")) if m else ""
            else:
                continue
            flags = head.split(b")")[0].lower()
            for key in ("trash", "all", "sent"):
                if b"\\" + key.encode() in flags.split(b"(")[-1].split() and name:
                    out[key] = name
        return out

    def trash(self):
        if "trash" not in self.special:
            raise MailboxError("Gmail zeigt mir den Papierkorb nicht (Gmail-Einstellungen → Labels → „In IMAP anzeigen“).")
        return self.special["trash"]

    # ------------------------------------------------------------------ reading
    def select(self, folder, write=False):
        """Opens a folder (read only unless write) and returns its UIDVALIDITY."""
        typ, _ = self.c.select(quote(folder), readonly=not write)
        if typ != "OK":
            raise MailboxError("Ordner %s lässt sich nicht öffnen." % folder)
        value = self.c.response("UIDVALIDITY")[1]
        return value[0].decode() if value and value[0] else ""

    def search(self, *criteria):
        typ, data = self.c.uid("SEARCH", *criteria)
        if typ != "OK":
            raise MailboxError("Die Suche im Postfach hat nicht geklappt.")
        return [int(x) for x in (data[0] or b"").split() if x.isdigit()]

    def meta(self, uids):
        out = {}
        for part in _chunks(uids):
            typ, data = self.c.uid("FETCH", ",".join(map(str, part)), "(UID FLAGS X-GM-MSGID X-GM-LABELS)")
            if typ != "OK":
                raise MailboxError("Die Mails lassen sich nicht lesen.")
            out.update(parse_meta(data))
        return out

    def _literal(self, uid, what):
        typ, data = self.c.uid("FETCH", str(uid), "(%s)" % what)
        return next((x[1] for x in data or [] if isinstance(x, tuple)), b"") if typ == "OK" else b""

    def headers(self, uid):
        return email.message_from_bytes(self._literal(
            uid, "BODY.PEEK[HEADER.FIELDS (FROM TO CC DELIVERED-TO SUBJECT LIST-UNSUBSCRIBE)]"))

    def start_of_message(self, uid, size=120000):
        """The first bytes of the whole message: enough for a short excerpt, never the attachments."""
        return email.message_from_bytes(self._literal(uid, "BODY.PEEK[]<0.%d>" % size))

    def history(self, address):
        """(opened a mail from this address, wrote to it); None where Gmail does not show the folder."""
        opened = wrote = None
        if "all" in self.special:
            self.select(self.special["all"])
            opened = bool(self.search("X-GM-RAW", quote("from:%s is:read" % address)))
        if "sent" in self.special:
            self.select(self.special["sent"])
            wrote = bool(self.search("X-GM-RAW", quote("to:%s" % address)))
        return opened, wrote

    def find(self, msgids):
        """{msgid: uid} for the messages that are in the open folder."""
        out = {}
        for msgid in msgids:
            if str(msgid).isdigit():
                hit = self.search("X-GM-MSGID", str(msgid))
                if hit:
                    out[msgid] = hit[0]
        return out

    # ------------------------------------------------------------------ changing (the open folder must be writable)
    def create_label(self, label):
        if not label.startswith(JARVIS_PREFIX):
            raise MailboxError("Ich lege nur Ordner unter „Jarvis“ an.")
        for name in (JARVIS_PREFIX.rstrip("/"), label):
            self.c.create(quote(utf7(name)))                    # "already exists" is fine

    def _uid(self, command, uids, *args):
        for part in _chunks(uids):
            typ, data = self.c.uid(command, ",".join(map(str, part)), *args)
            if typ != "OK":
                raise MailboxError("Gmail hat die Änderung abgelehnt.")

    def add_labels(self, uids, raw_labels):
        """raw_labels: names as Gmail spells them (utf7)."""
        self._uid("STORE", uids, "+X-GM-LABELS", "(%s)" % " ".join(quote(x) for x in raw_labels))

    def remove_label(self, uids, label):
        if not label.startswith(JARVIS_PREFIX):
            raise MailboxError("Ich entferne nur meine eigenen Ordner-Zuordnungen.")
        self._uid("STORE", uids, "-X-GM-LABELS", "(%s)" % quote(utf7(label)))

    def move(self, uids, folder):
        """folder: name as the server spells it."""
        self._uid("MOVE", uids, quote(folder))
