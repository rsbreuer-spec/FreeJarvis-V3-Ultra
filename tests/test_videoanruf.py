"""Videoanruf plugin: only the own list, only after the user's own yes, the head of the chat is checked before anything
is pressed. WhatsApp and UI Automation are always stand-ins here: no test opens a chat or calls anyone."""
import importlib.util
import json
import os
import shutil
import subprocess
import time
import unittest
from types import SimpleNamespace as Lage
from unittest import mock

from helfer import ServerTest, WURZEL

from jarvis.kern import plugins as plugins_mod

PLUGIN = os.path.join(WURZEL, "plugins", "videoanruf", "modul.py")
KONTAKTE = [{"name": "Daniel Klimke", "rufnamen": "Dani", "nummer": "+49 171 1234567"},
            {"name": "Daniel Meier", "nummer": "0049 160 7654321", "whatsapp": "Daniel M."},
            {"name": "Petra Test", "nummer": "+491511112222"}]


def _modul():
    spec = importlib.util.spec_from_file_location("jarvis_plugin_videoanruf_test", PLUGIN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def warten_bis(bedingung, zeit=3.0):
    ende = time.time() + zeit
    while time.time() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


class FalschesWhatsapp(object):
    """Stands in for whatsapp_uia: records what would have happened, never touches WhatsApp."""

    def __init__(self, echt):
        self.UiaFehler = echt.UiaFehler
        self.grund, self.fehler, self.aufrufe, self.laeuft_werte = "", None, [], []

    def hindernis(self):
        return self.grund

    def Baum(self):
        return "baum"

    def anrufen(self, nummer, kopfname, video, knoepfe, weg="send", baum=None):
        self.aufrufe.append({"nummer": nummer, "kopf": kopfname, "video": video, "weg": weg, "knoepfe": knoepfe})
        if self.fehler:
            raise self.UiaFehler(self.fehler)

    def laeuft(self, baum, auflegen):
        return self.laeuft_werte.pop(0) if self.laeuft_werte else True


class ReineFunktionen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _modul()

    def test_befehle(self):
        erwartet = {
            ("daniel", "video"): ["Ruf Daniel per Video an", "Hey Jarvis, ruf Daniel per Video an.", "ruf bitte Daniel mit Video an",
                                  "Rufe Daniel über WhatsApp Video an", "Videoanruf mit Daniel", "Starte einen Videoanruf mit Daniel",
                                  "Kannst du Daniel per Video anrufen?", "Ich möchte Daniel per Videoanruf anrufen",
                                  "Mach einen WhatsApp-Videoanruf mit Daniel", "Ähm, ruf mal den Daniel per Video an"],
            ("daniel", "sprache"): ["Ruf Daniel an", "Ruf Daniel über WhatsApp an", "Anruf an Daniel", "Kannst du Daniel anrufen",
                                    "Jarvis, ruf Daniel an"],
            ("daniel klimke", "video"): ["Ruf Daniel Klimke per Video an"],
            None: ["Ich muss Daniel anrufen", "Ruf mich an", "Hat Daniel angerufen?", "Wie ruft man Daniel an?",
                   "Daniel hat mich per Video angerufen", "Ruf ihn an", "Videoanruf", "Ruf die Mails ab", "",
                   "Ruf an", "Ja"],
        }
        for soll, saetze in erwartet.items():
            for satz in saetze:
                self.assertEqual(self.m.befehl_lesen(satz), soll, satz)

    def test_antworten(self):
        for satz in ("Ja", "ja bitte", "Ja, ruf an.", "Mach das", "Jarvis, ja", "Ja genau", "jawohl"):
            self.assertEqual(self.m.antwort_lesen(satz), "ja", satz)
        for satz in ("Nein", "Nee", "Abbrechen", "Lass es", "Nein danke", "Stopp"):
            self.assertEqual(self.m.antwort_lesen(satz), "nein", satz)
        for satz in ("Ja, aber erst morgen", "Ruf Daniel per Video an", "Was?", "Ja nein", "Ruf lieber Petra an", "",
                     "Jein", "Ja ich glaube schon nicht"):
            self.assertIsNone(self.m.antwort_lesen(satz), satz)

    def test_nummern(self):
        self.assertEqual(self.m.nummer_pruefen("+49 171 / 123-45 67"), "+491711234567")
        self.assertEqual(self.m.nummer_pruefen("0049 (160) 7654321"), "+491607654321")
        for falsch in ("0171 1234567", "+49 171 abc", "+0 1234567", "", None, "+49171;123", "+4917112345678901",
                       "whatsapp://send?phone=49"):
            self.assertRaises(ValueError, self.m.nummer_pruefen, falsch)

    def test_kontakte_und_suche(self):
        k = self.m.kontakte_pruefen(KONTAKTE)
        self.assertEqual([x["nummer"] for x in k], ["+491711234567", "+491607654321", "+491511112222"])
        self.assertEqual([x["whatsapp"] for x in k], ["Daniel Klimke", "Daniel M.", "Petra Test"])
        self.assertEqual(k[0]["rufnamen"], ["Dani"])
        self.assertEqual(len(self.m.kontakt_finden(k, "daniel")), 2, "the first name of two people: ask which one")
        self.assertEqual([x["name"] for x in self.m.kontakt_finden(k, "dani")], ["Daniel Klimke"])
        self.assertEqual([x["name"] for x in self.m.kontakt_finden(k, "den daniel meier")], ["Daniel Meier"])
        self.assertEqual(self.m.kontakt_finden(k, "danie"), [], "never a similar name")
        self.assertEqual(self.m.kontakt_finden(k, "klaus"), [])
        for falsch in ([{"name": "", "nummer": "+491711234567"}], [{"name": "A", "nummer": "123"}],
                       [{"name": "A", "nummer": "+491711234567"}, {"name": "a", "nummer": "+491711234568"}], "x",
                       [{"name": "A", "nummer": "+491711234567"}] * 51):
            self.assertRaises(ValueError, self.m.kontakte_pruefen, falsch)


# ------------------------------------------------------------------ whatsapp_uia with a stand-in tree
class K(object):
    """One element of the stand-in UI Automation tree."""

    def __init__(self, name="", typ="Group", aid="", oben=0, kinder=(), beim_ausloesen=None):
        self.name, self.typ, self.aid, self.oben, self.unten = name, typ, aid, oben, oben + 20
        self.klasse, self.pid, self._kinder, self.gedrueckt, self.beim_ausloesen = "", 1, list(kinder), 0, beim_ausloesen

    def kinder(self):
        return iter(self._kinder)

    def ausloesen(self):
        self.gedrueckt += 1
        if self.beim_ausloesen:
            self.beim_ausloesen()


class Baum(object):
    def __init__(self, *fenster):
        self.liste = list(fenster)

    def fenster(self):
        return self.liste


def whatsapp(kopf, nachrichten=(), menue=None):
    """A WhatsApp main window: chat list (private), the open chat with its head and messages."""
    liste = K(aid="pane-side", kinder=[K("Daniel Klimke 12:30 Bis morgen!", "DataItem", oben=200,
                                         kinder=[K("Videoanruf", "Button", oben=200)])])
    main = K(aid="main", oben=100, kinder=[K(typ="Header", oben=100, kinder=kopf),
                                           K(typ="Pane", oben=180, kinder=list(nachrichten))])
    app = K(aid="app", kinder=[liste, main] + ([menue] if menue else []))
    f = K("WhatsApp", "Window", kinder=[app])
    f.klasse = "WinUIDesktopWin32WindowClass"
    return f


KNOEPFE = {"video": ["Videoanruf"], "sprache": ["Sprachanruf"], "menue": ["Anrufen"], "auflegen": ["Auflegen"]}


class WhatsappUia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = _modul().uia_modul

    def lauf(self, baum, kopfname="Daniel Klimke", video=True, weg="send", nummer="+491711234567"):
        links, t = [], [0.0]

        def uhr():
            t[0] += 0.5
            return t[0]
        try:
            self.u.anrufen(nummer, kopfname, video, KNOEPFE, weg=weg, baum=baum, oeffnen=links.append,
                           warte=lambda s: None, uhr=uhr)
            return links, None
        except self.u.UiaFehler as e:
            return links, str(e)

    def test_kopf_falsch_nichts_gedrueckt(self):
        video = K("Videoanruf", "Button", oben=110)
        for kopf in ([K("Daniel Meier", "Text", oben=105), video], [K("Daniel", "Text", oben=105), video], [video]):
            links, fehler = self.lauf(Baum(whatsapp(kopf)))
            self.assertIn("Nichts gewählt", fehler)
            self.assertEqual(links, ["whatsapp://send?phone=491711234567"], "only the chat, without text=")
            self.assertEqual(video.gedrueckt, 0)

    def test_videoknopf_im_kopf(self):
        video, sprache = K("Videoanruf", "Button", oben=110), K("Sprachanruf", "Button", oben=110)
        unten = K("Videoanruf", "Button", oben=400)                       # in a message: never pressed
        f = whatsapp([K("daniel  KLIMKE", "Text", oben=105), K("online", "Text", oben=120), sprache, video], [unten])
        links, fehler = self.lauf(Baum(f))
        self.assertIsNone(fehler)
        self.assertEqual((video.gedrueckt, sprache.gedrueckt, unten.gedrueckt), (1, 0, 0))
        links, fehler = self.lauf(Baum(f), video=False)
        self.assertEqual((video.gedrueckt, sprache.gedrueckt), (1, 1))

    def test_anruf_menue(self):
        eintrag = K("Videoanruf", "MenuItem", oben=150)
        menue = K(typ="Menu", oben=150)
        anrufen = K("Anrufen", "Button", oben=110, beim_ausloesen=lambda: menue._kinder.append(eintrag))
        f = whatsapp([K("Daniel Klimke", "Text", oben=105), anrufen], menue=menue)
        links, fehler = self.lauf(Baum(f))
        self.assertIsNone(fehler)
        self.assertEqual((anrufen.gedrueckt, eintrag.gedrueckt), (1, 1))
        # an entry of that name inside a message (a call note) is never pressed
        notiz = K("Videoanruf", "Button", oben=400)
        anrufen2 = K("Anrufen", "Button", oben=110)
        links, fehler = self.lauf(Baum(whatsapp([K("Daniel Klimke", "Text", oben=105), anrufen2], [notiz])))
        self.assertEqual((anrufen2.gedrueckt, notiz.gedrueckt, "Nichts gewählt" in fehler), (1, 0, True))
        self.assertFalse(self.u.laeuft(Baum(whatsapp([], [K("Auflegen", "Button", oben=400)])), ["Auflegen"]))
        # the menu opens without the entry: nothing is dialled
        leer = K("Anrufen", "Button", oben=110)
        links, fehler = self.lauf(Baum(whatsapp([K("Daniel Klimke", "Text", oben=105), leer])))
        self.assertIn("Nichts gewählt", fehler)
        # no button at all
        links, fehler = self.lauf(Baum(whatsapp([K("Daniel Klimke", "Text", oben=105)])))
        self.assertIn("finde ich in WhatsApp nicht", fehler)

    def test_chatliste_wird_nie_betreten(self):
        f = whatsapp([K("Daniel Klimke", "Text", oben=105)])
        links, fehler = self.lauf(Baum(f))
        knopf = f._kinder[0]._kinder[0]._kinder[0]._kinder[0]
        self.assertEqual((knopf.name, knopf.gedrueckt), ("Videoanruf", 0))
        self.assertIsNotNone(fehler)
        zeilen = "\n".join(self.u.diagnose(Baum(whatsapp([K("Daniel Klimke", "Text", oben=105)],
                                                           [K("Geheime Nachricht", "Button", oben=400)]))))
        self.assertNotIn("Bis morgen", zeilen)
        self.assertNotIn("Geheime Nachricht", zeilen)
        self.assertIn("[Kopf]", zeilen)

    def test_anruf_link(self):
        auflegen = K("Auflegen", "Button", oben=300)
        f = whatsapp([K("Daniel Klimke", "Text", oben=105), K("Videoanruf", "Button", oben=110)])
        anrufe = K("WhatsApp", "Window")
        anrufe.klasse = ""

        class MitAnruf(Baum):
            def fenster(baum):
                return [f, anrufe] if len(links) > 1 else [f]
        links = []
        t = [0.0]

        def uhr():
            t[0] += 0.5
            return t[0]

        def oeffnen(link):
            links.append(link)
            if "newcall" in link:
                anrufe._kinder.append(auflegen)
        self.u.anrufen("+491711234567", "Daniel Klimke", True, KNOEPFE, weg="newcall", baum=MitAnruf(),
                       oeffnen=oeffnen, warte=lambda s: None, uhr=uhr)
        self.assertEqual(links, ["whatsapp://send?phone=491711234567", "whatsapp://newcall?phone=491711234567&video=true"])
        self.assertEqual(f._kinder[0]._kinder[1]._kinder[0]._kinder[1].gedrueckt, 0, "the link instead of the button")
        self.assertTrue(self.u.laeuft(MitAnruf(), ["Auflegen"]))
        self.assertFalse(self.u.laeuft(Baum(f), ["Auflegen"]))

    def test_kopf_mit_skalierung(self):
        f = whatsapp([K("Daniel Klimke", "Text", oben=180)])               # 150 %: the head reaches further down
        b = Baum(f)
        self.assertIsNotNone(self.lauf(b)[1])
        b.skala = 1.5
        f._kinder[0]._kinder[1]._kinder[1].oben = 300                        # the messages start lower too
        self.assertTrue(self.u.kopf_passt(self.u._chat_kopf(b), "Daniel Klimke"))

    def test_ungueltige_nummer_oeffnet_nichts(self):
        for nummer in ("491711234567", "+49171&text=hallo", "+49 171", None):
            links, fehler = self.lauf(Baum(), nummer=nummer)
            self.assertEqual((links, "ungültig" in (fehler or "")), ([], True), nummer)

    def test_ohne_comtypes(self):
        with mock.patch.object(self.u.importlib.util, "find_spec", return_value=None), \
                mock.patch.object(self.u.sys, "platform", "win32"):
            self.assertIn("comtypes fehlt", self.u.hindernis())
            with self.assertRaises(self.u.UiaFehler) as e:
                self.u.Baum()
            self.assertIn("comtypes fehlt", str(e.exception))


# ------------------------------------------------------------------ the plugin in a running Jarvis
class VideoanrufTest(ServerTest):
    module = ("system", "kosten", "chat")

    @classmethod
    def setUpClass(cls):
        cls.m = _modul()
        manifest = {"id": "videoanruf", "name": "WhatsApp-Anruf"}
        with mock.patch.object(plugins_mod.Plugins, "module_laden", return_value=[(manifest, cls.m)]):
            from jarvis import app as app_mod
            orig = app_mod.App.__init__

            def init(self, daten_ordner=None, module=None, plugins=None):
                orig(self, daten_ordner, module=module, plugins=True)
            with mock.patch.object(app_mod.App, "__init__", init):
                super(VideoanrufTest, cls).setUpClass()

    def setUp(self):
        self.app.einstellungen.aendern({"videoanruf_an": True, "videoanruf_deeplink": "send"})
        self.va = self.app.dienste["videoanruf"]
        self.wa = FalschesWhatsapp(self.m.uia_modul)
        self.va.uia = self.wa
        self.va.anfrage = self.va.anruf = self.va.letzter = None
        self.va.zuletzt, self.va.takt, self.va.kamera_warten = 0.0, 0.01, 0.05
        self.va.kontakte_setzen(KONTAKTE)

    def tearDown(self):
        self.va.beenden()
        warten_bis(lambda: not self.va.laeuft())

    def frage(self, satz="Ruf Petra per Video an"):
        antwort = self.va.befehl(satz)
        self.assertEqual(antwort, "Soll ich Petra Test per Video anrufen?")
        return self.va.anfrage["id"]

    def test_aus_heisst_nichts(self):
        self.app.einstellungen.aendern({"videoanruf_an": False})
        self.assertIsNone(self.va.befehl("Ruf Petra per Video an"))
        self.assertIsNone(self.va.anfrage)

    def test_ohne_comtypes_wird_nicht_angerufen(self):
        self.wa.grund = "comtypes fehlt (Python-Paket für die Fenstersteuerung). Ohne comtypes rufe ich nicht an."
        self.assertIn("comtypes fehlt", self.va.befehl("Ruf Petra per Video an"))
        self.assertIsNone(self.va.anfrage)
        self.assertEqual(self.wa.aufrufe, [])

    def test_nur_die_eigene_liste(self):
        self.assertIn("steht nicht in deiner Anrufliste", self.va.befehl("Ruf Klaus per Video an"))
        self.assertEqual(self.va.befehl("Ruf Daniel an"), "Meinst du Daniel Klimke oder Daniel Meier?")
        self.assertIsNone(self.va.anfrage)
        self.assertIn("steht nicht in deiner Anrufliste", self.va.befehl("Ruf plus 49 171 1234567 an"))

    def test_ja_ruft_an_und_ende_kommt_zurueck(self):
        self.frage()
        self.assertEqual(self.wa.aufrufe, [], "the question alone dials nothing")
        self.wa.laeuft_werte = [True, True, False, False]
        self.assertEqual(self.va.befehl("Ja, ruf an."), "Ich rufe Petra Test per Video an.")
        self.assertTrue(warten_bis(lambda: self.va.letzter))
        self.assertEqual(len(self.wa.aufrufe), 1)
        a = self.wa.aufrufe[0]
        self.assertEqual((a["nummer"], a["kopf"], a["video"], a["weg"]), ("+491511112222", "Petra Test", True, "send"))
        self.assertEqual(a["knoepfe"]["video"], ["Videoanruf", "Video-Anruf"])
        self.assertEqual(self.va.letzter["grund"], "aufgelegt")
        with open(self.va.protokoll_pfad, encoding="utf-8") as f:
            protokoll = f.read()
        self.assertIn("Videoanruf an Petra Test gestartet", protokoll)
        self.assertNotIn("1511112222", protokoll, "never a number in the log")

    def test_sprachanruf(self):
        self.assertEqual(self.va.befehl("Ruf Dani an"), "Soll ich Daniel Klimke anrufen?")
        self.assertEqual(self.va.befehl("ja"), "Ich rufe Daniel Klimke an.")
        self.assertTrue(warten_bis(lambda: self.wa.aufrufe))
        self.assertEqual((self.wa.aufrufe[0]["video"], self.wa.aufrufe[0]["kopf"]), (False, "Daniel Klimke"))

    def test_whatsapp_name_wird_geprueft(self):
        self.va.befehl("Ruf Daniel Meier per Video an")
        self.va.befehl("ja")
        self.assertTrue(warten_bis(lambda: self.wa.aufrufe))
        self.assertEqual(self.wa.aufrufe[0]["kopf"], "Daniel M.")

    def test_nein_anderes_und_zeit_brechen_ab(self):
        self.frage()
        self.assertEqual(self.va.befehl("Nein"), "Okay, ich rufe nicht an.")
        self.assertIsNone(self.va.anfrage)
        self.frage()
        self.assertIsNone(self.va.befehl("Wie wird das Wetter?"), "anything else goes to the AI as usual")
        self.assertIsNone(self.va.anfrage)
        self.assertIsNone(self.va.befehl("Ja"), "no question open: a yes does nothing")
        aid = self.frage()
        self.va.anfrage["zeit"] -= 31
        self.assertIsNone(self.va.befehl("Ja"))
        self.assertEqual(self.va.zusage(aid, klick=True)[0], 409)
        time.sleep(0.1)
        self.assertEqual(self.wa.aufrufe, [])

    def test_hoechstens_ein_anruf_je_zwei_minuten(self):
        self.frage()
        self.va.befehl("ja")
        self.assertTrue(warten_bis(lambda: self.wa.aufrufe))
        self.va.beenden()
        self.assertTrue(warten_bis(lambda: not self.va.laeuft()))
        self.assertIn("Gerade eben wurde schon angerufen", self.va.befehl("Ruf Petra per Video an"))
        self.va.zuletzt -= 121
        self.frage()

    def test_fehler_wird_nie_wiederholt(self):
        self.wa.fehler = "Der geöffnete Chat zeigt nicht „Petra Test“. Nichts gewählt."
        self.frage()
        self.va.befehl("ja")
        self.assertTrue(warten_bis(lambda: self.va.letzter))
        time.sleep(0.1)
        self.assertEqual((len(self.wa.aufrufe), self.va.letzter["grund"]), (1, "fehler"))
        self.assertIn("Nichts gewählt", self.va.letzter["text"])
        self.assertFalse(self.va.laeuft())

    def test_wartet_auf_die_kamera(self):
        self.va.kamera_warten = 5.0
        self.frage()
        self.va.befehl("ja")
        time.sleep(0.15)
        self.assertEqual((self.va.anruf["phase"], self.wa.aufrufe), ("beginn", []), "first the page pauses Jarvis")
        s, _, j = self.post("/api/plugin/videoanruf/kamera_frei", {"id": self.va.anruf["id"]})
        self.assertTrue(j["ok"])
        self.assertTrue(warten_bis(lambda: self.wa.aufrufe, 1.0))

    def test_anruf_vorbei_und_hoechstdauer(self):
        self.frage()
        self.va.befehl("ja")
        self.assertTrue(warten_bis(lambda: self.va.anruf and self.va.anruf["phase"] == "laeuft"))
        self.assertIsNone(self.va.befehl("Ruf Daniel Klimke an"), "no second call while one runs")
        self.assertEqual(self.post("/api/plugin/videoanruf/ende", {})[2]["ok"], True)
        self.assertTrue(warten_bis(lambda: self.va.letzter))
        self.assertEqual(self.va.letzter["grund"], "von Hand beendet")
        anruf = {"id": "x", "name": "Petra Test", "art": "video", "phase": "laeuft", "seit": 0, "hinweis": "",
                 "frei": None, "stopp": __import__("threading").Event()}
        self.va.anruf = anruf
        self.va._ueberwachen(anruf, "baum", ["Auflegen"], 0.05)
        self.assertEqual((self.va.anruf, self.va.letzter["grund"]), (None, "Höchstdauer"))

    def test_klick_und_live_worte(self):
        aid = self.frage()
        s, _, j = self.post("/api/plugin/videoanruf/zusage", {"id": "falsch", "klick": True})
        self.assertEqual(s, 409)
        # in a Live call the words of the command itself may arrive after the question: they are not an answer
        for text in ("Ruf Petra per Video an", "ähm", "Ja, aber"):
            s, _, j = self.post("/api/plugin/videoanruf/zusage", {"id": aid, "text": text})
            self.assertEqual((s, j["gestartet"]), (200, False), text)
        self.assertEqual(self.va.anfrage["id"], aid)
        s, _, j = self.post("/api/plugin/videoanruf/zusage", {"id": aid, "text": "Ja, mach das."})
        self.assertEqual((s, j["gestartet"]), (200, True))
        self.assertTrue(warten_bis(lambda: self.wa.aufrufe))
        self.va.beenden()
        self.assertTrue(warten_bis(lambda: not self.va.laeuft()))
        self.va.zuletzt = 0
        aid = self.frage()
        s, _, j = self.post("/api/plugin/videoanruf/zusage", {"id": aid, "text": "Nein"})
        self.assertEqual((j["gestartet"], self.va.anfrage), (False, None))
        aid = self.frage()
        s, _, j = self.post("/api/plugin/videoanruf/zusage", {"id": aid, "klick": True})
        self.assertTrue(j["gestartet"])

    def test_status_zeigt_die_karte_ohne_ganze_nummer(self):
        aid = self.frage()
        s, _, j = self.get("/api/plugin/videoanruf/status")
        self.assertEqual((j["anfrage"]["id"], j["anfrage"]["name"], j["anfrage"]["nummer"]), (aid, "Petra Test", "+49 … 22"))
        self.assertNotIn("1511112222", json.dumps(j))

    def test_werkzeug_kann_nur_fragen(self):
        from jarvis.agenten.werkzeuge import REGISTER, WerkzeugFehler
        w = REGISTER["videoanruf_vorbereiten"]
        self.assertNotEqual(w.risiko, "kritisch")
        am_pc = Lage(app=self.app, nutzer_am_pc=True, fremd=False, senden=lambda e: None)
        self.assertTrue(w.verfuegbar(am_pc))
        for sonst in (Lage(app=self.app, fremd=False), Lage(app=self.app, nutzer_am_pc=False, fremd=False)):
            self.assertFalse(w.verfuegbar(sonst))                     # missions, bots, workflows, paired devices
            self.assertRaises(WerkzeugFehler, w.funktion, sonst, {"kontakt": "Petra"})
        text = w.funktion(am_pc, {"kontakt": "Petra", "art": "video"})
        self.assertIn("„Soll ich Petra Test per Video anrufen?“", text)
        self.assertNotIn("1511112222", text)
        w.funktion(am_pc, {"kontakt": "Petra", "art": "video"})       # again: still only a question
        time.sleep(0.1)
        self.assertEqual((self.wa.aufrufe, self.va.laeuft()), ([], False))
        self.assertIn("NICHT AUSGEFÜHRT", w.funktion(am_pc, {"kontakt": "+491511112222"}))
        am_pc.fremd = True
        self.assertFalse(w.verfuegbar(am_pc))
        self.assertRaises(WerkzeugFehler, w.funktion, am_pc, {"kontakt": "Petra"})
        ohne = Lage(app=self.app, nutzer_am_pc=True, fremd=False, senden=Lage(ohne_mensch=True))
        self.assertRaises(WerkzeugFehler, w.funktion, ohne, {"kontakt": "Petra"})

    def test_ohne_mensch_nichts(self):
        senden = lambda e: None
        senden.ohne_mensch = True
        self.assertIsNone(self.va.befehl("Ruf Petra per Video an", senden))
        self.frage()
        self.assertIsNone(self.va.befehl("Ja", senden))
        self.assertEqual(self.wa.aufrufe, [])

    def test_chat_haken_nur_an_diesem_pc(self):
        from jarvis.module import chat
        gespraeche = chat.Gespraeche(self.app)
        for am_pc in (True, False):
            self.va.anfrage = None
            ereignisse = []
            with mock.patch.object(chat.anbieter, "modell_waehlen", side_effect=RuntimeError("no AI in this test")):
                try:
                    chat.gespraech_fuehren(self.app, gespraeche, gespraeche.neu(), "Ruf Petra per Video an", False,
                                           ereignisse.append, am_pc=am_pc)
                except RuntimeError:
                    pass
            self.assertEqual(any(e.get("text") == "Soll ich Petra Test per Video anrufen?" for e in ereignisse), am_pc)
            self.assertEqual(bool(self.va.anfrage), am_pc)

    def test_kontakte_route(self):
        s, _, j = self.post("/api/plugin/videoanruf/kontakte", {"kontakte": [{"name": "Testkontakt", "nummer": "+49 171 9999999"}]})
        self.assertEqual((s, j["kontakte"][0]["nummer"]), (200, "+491719999999"))
        self.assertTrue(self.va.pfad.startswith(os.path.join(self.app.daten, "videoanruf")))
        s, _, j = self.post("/api/plugin/videoanruf/kontakte", {"kontakte": [{"name": "X", "nummer": "123"}]})
        self.assertEqual(s, 400)
        self.assertEqual(self.get("/api/plugin/videoanruf/kontakte")[2]["kontakte"][0]["name"], "Testkontakt")

    def test_gekoppelte_geraete_duerfen_nichts(self):
        class Anfrage(object):
            geraet = {"id": "handy"}
            daten, query = {"id": "x", "klick": True}, {}
        for (methode, pfad), fn in self.app.routen.items():
            if pfad.startswith("/api/plugin/videoanruf/"):
                self.assertEqual(fn(Anfrage())[0], 403, pfad)


NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node ist nicht installiert")
class Seite(unittest.TestCase):
    def test_seite(self):
        """videoanruf.js in a stand-in Zentrale (tests/videoanruf.js)."""
        r = subprocess.run([NODE, os.path.join(WURZEL, "tests", "videoanruf.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("FEHLER", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
