# Videoanruf plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Everything that touches the WhatsApp desktop app (Store app, WinUI shell around a WebView2) through native UI
Automation. Only this file needs comtypes, and only when a call is really made: importing it without comtypes works.

What it does, and nothing more:
- opens the chat of a number with the documented link whatsapp://send?phone=<digits> (no text=, so nothing is sent),
- reads the names in the head of the opened chat and goes on only if one of them is exactly the expected name,
- presses the one call button (or the call menu and its one entry), found by its accessibility name,
- looks whether a hang-up button is there (the call runs).
It never types, never reads or returns the chat list or messages: every walk over the window skips the chat list and,
in the open chat, everything below the head (a "Videoanruf" note in a message is never pressed). Names it reads are compared, never logged.

Maintenance after a WhatsApp update: `python plugins/videoanruf/whatsapp_uia.py` prints the names of buttons, fields
and menu entries (and the texts in the head of an open chat), nothing of the chat list. Run it with your own chat
"Du" open. The button names are settings of the plugin.
"""
import importlib.util
import os
import re
import sys
import time

APP = "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
FENSTER_KLASSE = "WinUIDesktopWin32WindowClass"
NUMMER_RE = re.compile(r"^\+[1-9][0-9]{6,14}$")
KOPF_HOEHE = 64             # px (at 100 % display scaling) below the top of the chat pane that count as its head
GRENZE = 4000               # elements at most per walk
CHAT_WARTEN = 10.0          # s until the head of the chat must show the expected name
MENUE_WARTEN = 3.0          # s until the entry of the call menu must be there
LINK_WARTEN = 10.0          # s until a call link must have started a call
TAKT = 0.25
TYPEN = {50000: "Button", 50004: "Edit", 50005: "Hyperlink", 50007: "ListItem", 50008: "List", 50009: "Menu",
         50011: "MenuItem", 50020: "Text", 50025: "Custom", 50026: "Group", 50029: "DataItem", 50030: "Document",
         50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header"}
KNOPF_TYPEN = ("Button", "SplitButton", "MenuItem", "Hyperlink", "ListItem")
KOPF_TYPEN = ("Text", "Button", "Hyperlink", "Header", "Group", "Custom")
NIE_HINEIN = ("pane-side",)           # automation ids whose subtree is never walked (the chat list)


class UiaFehler(Exception):
    """A clear reason for the user. Raised before anything was pressed, unless the text says otherwise."""


def hindernis():
    """Why no call can be made on this PC, or ""."""
    if sys.platform != "win32":
        return "WhatsApp-Anrufe gehen nur unter Windows."
    if importlib.util.find_spec("comtypes") is None:
        return "comtypes fehlt (Python-Paket für die Fenstersteuerung). Ohne comtypes rufe ich nicht an."
    return ""


def normal(text):
    u = str(text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        u = u.replace(a, b)
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", u).split())


def ziffern(nummer):
    """+49 171 ... -> 49171... for the links. Raises UiaFehler for anything but + and digits."""
    if not isinstance(nummer, str) or not NUMMER_RE.match(nummer):
        raise UiaFehler("Die Nummer ist ungültig. Nichts gewählt.")
    return nummer[1:]


# ------------------------------------------------------------------ pure logic on elements
# An element (Knoten) has: name, typ, aid, oben, unten, kinder() and ausloesen(). The real one wraps a COM element,
# the tests use simple stand-ins.
def gehen(start, weiter=None, grenze=GRENZE):
    """All elements below start (depth first), at most grenze. weiter(k) False: k is yielded, its subtree skipped."""
    stapel, n = [iter(start.kinder())], 0
    while stapel and n < grenze:
        try:
            k = next(stapel[-1])
        except StopIteration:
            stapel.pop()
            continue
        n += 1
        yield k
        if k.aid not in NIE_HINEIN and (weiter is None or weiter(k)):
            stapel.append(iter(k.kinder()))


def finden(start, aid):
    return next((k for k in gehen(start) if k.aid == aid), None)


def kopf(main, skala=1.0):
    """The elements in the head of the open chat: nothing below it is walked (the messages). skala: display scaling,
    UI Automation measures in physical pixels."""
    grenze = main.oben + KOPF_HOEHE * skala
    return [k for k in gehen(main, weiter=lambda k: k.oben < grenze) if k.oben < grenze]


def ohne_nachrichten(fenster, skala=1.0):
    """A window without the chat list and without the messages of the open chat: everything else plus the head."""
    out = []
    for k in gehen(fenster, weiter=lambda k: k.aid != "main"):
        out.extend(kopf(k, skala) if k.aid == "main" else [k])
    return out


def kopf_passt(elemente, erwartet):
    """True if one name in the head is exactly the expected one. "Daniel" never matches "Daniel Klimke"."""
    soll = normal(erwartet)
    return bool(soll) and any(k.typ in KOPF_TYPEN and normal(k.name) == soll for k in elemente)


def knopf(elemente, namen):
    """The first button whose name is exactly one of namen, else None."""
    soll = {normal(n) for n in namen if normal(n)}
    return next((k for k in elemente if k.typ in KNOPF_TYPEN and normal(k.name) in soll), None)


# ------------------------------------------------------------------ the real tree (comtypes)
class Knoten(object):
    __slots__ = ("baum", "el", "name", "typ", "aid", "oben", "unten", "pid", "klasse")

    def __init__(self, baum, el):
        self.baum, self.el = baum, el
        self.name, self.typ, self.aid, self.oben, self.unten, self.pid, self.klasse = "", "", "", 0, 0, 0, ""
        try:
            self.name = el.CurrentName or ""
            self.typ = TYPEN.get(el.CurrentControlType, "")
            self.aid = el.CurrentAutomationId or ""
            r = el.CurrentBoundingRectangle
            self.oben, self.unten = r.top, r.bottom
            self.pid = el.CurrentProcessId
            self.klasse = el.CurrentClassName or ""
        except Exception:
            pass                                         # an element that vanished while we looked

    def kinder(self):
        w = self.baum.walker
        try:
            c = w.GetFirstChildElement(self.el)
            while c:
                yield Knoten(self.baum, c)
                c = w.GetNextSiblingElement(c)
        except Exception:
            return

    def ausloesen(self):
        U = self.baum.U
        p = self.el.GetCurrentPattern(10000)             # UIA_InvokePatternId
        if p:
            p.QueryInterface(U.IUIAutomationInvokePattern).Invoke()
            return
        p = self.el.GetCurrentPattern(10018)             # UIA_LegacyIAccessiblePatternId
        if not p:
            raise UiaFehler("Der Knopf lässt sich nicht auslösen.")
        p.QueryInterface(U.IUIAutomationLegacyIAccessiblePattern).DoDefaultAction()


class Baum(object):
    """The desktop as UI Automation sees it. One per thread (COM)."""

    def __init__(self):
        grund = hindernis()
        if grund:
            raise UiaFehler(grund)
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as U
            try:
                self.uia = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation)
            except Exception:
                self.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        except Exception as e:
            raise UiaFehler("UI Automation lässt sich nicht laden (%s). Nichts gewählt." % type(e).__name__)
        self.U, self.walker = U, self.uia.RawViewWalker
        self.wurzel = Knoten(self, self.uia.GetRootElement())
        try:
            import ctypes
            self.skala = ctypes.windll.user32.GetDpiForSystem() / 96.0
        except Exception:
            self.skala = 1.0

    def fenster(self):
        """All top-level windows of WhatsApp: the main window and, during a call, the call window."""
        oben = list(self.wurzel.kinder())
        pids = {k.pid for k in oben if k.klasse == FENSTER_KLASSE and k.name.startswith("WhatsApp")}
        return [k for k in oben if k.pid in pids]


def _haupt(baum):
    return next((f for f in baum.fenster() if f.name.startswith("WhatsApp") and f.klasse == FENSTER_KLASSE), None)


def _chat_kopf(baum):
    f = _haupt(baum)
    main = f and finden(f, "main")
    return kopf(main, getattr(baum, "skala", 1.0)) if main else []


def anrufen(nummer, kopfname, video, knoepfe, weg="send", baum=None, oeffnen=None, warte=time.sleep, uhr=time.monotonic):
    """Opens the chat of nummer, checks its head against kopfname, then starts the call. knoepfe: {"video": [...],
    "sprache": [...], "menue": [...], "auflegen": [...]} (accessibility names). weg "newcall": the undocumented
    whatsapp://newcall link after the head check instead of pressing a button. Raises UiaFehler."""
    z = ziffern(nummer)
    baum = baum or Baum()
    oeffnen = oeffnen or os.startfile
    art = "video" if video else "sprache"
    oeffnen("whatsapp://send?phone=" + z)
    ende = uhr() + CHAT_WARTEN
    while not kopf_passt(_chat_kopf(baum), kopfname):
        if uhr() > ende:
            raise UiaFehler("Der geöffnete Chat zeigt nicht „%s“. Nichts gewählt." % kopfname)
        warte(TAKT)
    if weg == "newcall":
        oeffnen("whatsapp://newcall?phone=" + z + ("&video=true" if video else ""))
        ende = uhr() + LINK_WARTEN
        while not laeuft(baum, knoepfe.get("auflegen") or ()):
            if uhr() > ende:
                raise UiaFehler("Der Anruf-Link hat keinen Anruf gestartet. Schau bitte in WhatsApp nach.")
            warte(TAKT)
        return
    elemente = _chat_kopf(baum)
    if not kopf_passt(elemente, kopfname):                 # changed in the meantime
        raise UiaFehler("Der Chat hat gewechselt. Nichts gewählt.")
    k = knopf(elemente, knoepfe.get(art) or ())
    if k:
        k.ausloesen()
        return
    m = knopf(elemente, knoepfe.get("menue") or ())
    if not m:
        raise UiaFehler("Den Knopf „%s“ finde ich in WhatsApp nicht. Nichts gewählt."
                        % ((knoepfe.get(art) or ["Anrufen"])[0]))
    m.ausloesen()
    ende = uhr() + MENUE_WARTEN
    while True:
        f = _haupt(baum)
        eintrag = f and knopf(ohne_nachrichten(f, getattr(baum, "skala", 1.0)), knoepfe.get(art) or ())
        if eintrag:
            eintrag.ausloesen()
            return
        if uhr() > ende:
            raise UiaFehler("Im Anruf-Menü fehlt „%s“. Nichts gewählt, das Menü ist noch offen."
                            % ((knoepfe.get(art) or ["?"])[0]))
        warte(TAKT)


def laeuft(baum, auflegen):
    """True while a WhatsApp window shows a hang-up button."""
    return any(knopf(ohne_nachrichten(f, getattr(baum, "skala", 1.0)), auflegen) for f in baum.fenster())


def diagnose(baum=None):
    """Lines for maintenance: buttons, fields, menu entries with their automation id, and the texts in the head of an
    open chat. Nothing of the chat list."""
    baum = baum or Baum()
    zeilen = []
    for f in baum.fenster():
        zeilen.append("Fenster: %s (%s)" % (f.name, f.klasse))
        for k in gehen(f, weiter=lambda k: k.aid != "main"):          # the open chat: only its head, below
            if k.typ in KNOPF_TYPEN + ("Edit", "Menu") and k.typ != "ListItem" and k.name:
                zeilen.append("  %-10s %-40s %s" % (k.typ, k.name[:40], ("aid=" + k.aid) if k.aid else ""))
        main = finden(f, "main")
        for k in kopf(main, getattr(baum, "skala", 1.0)) if main else ():
            if k.name:
                zeilen.append("  [Kopf] %-10s %-40s %s" % (k.typ, k.name[:40], ("aid=" + k.aid) if k.aid else ""))
    return zeilen or ["Kein WhatsApp-Fenster gefunden. Ist WhatsApp offen?"]


if __name__ == "__main__":
    try:
        print("\n".join(diagnose()))
    except UiaFehler as e:
        print(e)
