# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Fragerunde und Quiz: Fragen über die KI, Sammeln, eine Bestätigung am Ende, „gilt bis“, Ersetzen, Angebote."""
import datetime
import json
import os
import threading
import time
import unittest

from test_chat import ChatBasis                 # first: helfer puts the project on the path
from jarvis.module import gedaechtnis
from jarvis.module.fragerunde import START_RE, _zahlen

IN_DREI_TAGEN = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
GESTERN = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()


class Bausteine(unittest.TestCase):
    def test_zusatz_trennen(self):
        self.assertEqual(gedaechtnis.zusatz_trennen("Er hat Messe | bis 2026-12-05 | ersetzt: „Er hat frei“"),
                         ("Er hat Messe", "2026-12-05", "Er hat frei"))
        self.assertEqual(gedaechtnis.zusatz_trennen("A | B"), ("A | B", "", ""))
        self.assertEqual(gedaechtnis.zusatz_trennen("Er hat Messe | bis 2026-02-30"),
                         ("Er hat Messe | bis 2026-02-30", "", ""), "kein echtes Datum: bleibt Text")

    def test_gueltig(self):
        self.assertTrue(gedaechtnis.gueltig({"text": "x"}))
        self.assertTrue(gedaechtnis.gueltig({"text": "x", "bis": "2026-12-05"}, "2026-12-05"))
        self.assertFalse(gedaechtnis.gueltig({"text": "x", "bis": "2026-12-04"}, "2026-12-05"))

    def test_start_saetze(self):
        for satz in ("Fragerunde", "Jarvis, Fragerunde!", "Frag mich was", "Lern mich kennen", "Lass uns ein Quiz machen",
                     "Kennst du mich?", "Starte eine Fragerunde bitte"):
            self.assertTrue(START_RE.match(satz), satz)
        for satz in ("Wie war die Fragerunde gestern im Team?", "Was ist ein Quiz-Duell?"):
            self.assertFalse(START_RE.match(satz), satz)

    def test_zahlen(self):
        self.assertEqual(_zahlen("ohne 2 und drei"), [2, 3])
        self.assertEqual(_zahlen("die erste weg"), [1])


class FragerundeTest(ChatBasis):
    def setUp(self):
        super(FragerundeTest, self).setUp()
        self.ged = self.app.dienste["gedaechtnis"]
        self.fr = self.app.dienste["fragerunde"]
        with open(self.ged.pfad, "w", encoding="utf-8") as f:
            json.dump([], f)
        if os.path.exists(self.fr.pfad):
            os.remove(self.fr.pfad)
        self.fr.runde, self.fr.angebot_seit = None, 0.0
        # vorwaermen off, and wait for background requests of earlier tests: they would take an answer meant for the round
        self.einstellen(fragerunde="wunsch", fragerunde_fragen=2, fragerunde_von=0, fragerunde_bis=24, vorwaermen=False)
        for t in threading.enumerate():
            if t.name in ("jarvis-vorwaermen", "jarvis-zusammenfassung"):
                t.join(10)
        self.ki.leeren()

    def text(self, ev):
        return "".join(e["text"] for e in self.typ(ev, "delta"))

    def system_der_letzten_anfrage(self):
        body = self.ki.an("/api/chat")[-1]["body"]
        return "\n".join(m["content"] for m in body["messages"] if m["role"] == "system")

    def test_ganze_runde_mit_teilweiser_bestaetigung(self):
        self.ki.folge = {"/api/chat": [
            "Zwei schnelle Fragen. Woran sitzt du diese Woche?",
            "Viel Arbeit. Und was machst du in der Freizeit?\n[merken: Jetzt | Ralph baut diese Woche am Leitstand | bis %s]"
            % IN_DREI_TAGEN,
            "Lecker!\n[merken: Hobbys | Ralph kocht gern]\n[merken: Vorlieben | Ralph mag scharfes Essen]"]}
        ev = self.chat("Fragerunde")
        gid = self.gid(ev)
        self.assertIn("FRAGERUNDE", self.system_der_letzten_anfrage())
        self.assertIn("Frage 1", self.system_der_letzten_anfrage())
        self.chat("Am Leitstand", gespraech=gid)
        self.assertIn("Frage 2", self.system_der_letzten_anfrage())
        ev = self.chat("Kochen, am liebsten scharf", gespraech=gid)
        text = self.text(ev)
        self.assertNotIn("merken", text)
        self.assertIn("Ich merke mir: 1. Ralph baut diese Woche am Leitstand (gilt bis", text)
        self.assertIn("3. Ralph mag scharfes Essen", text)
        self.assertIn("Passt das?", self.typ(ev, "fertig")[0]["text"])
        self.assertEqual(self.ged.alle(), [], "vor dem Ja wird nichts gespeichert, auch nicht im Modus automatisch")
        anfragen = len(self.ki.an("/api/chat"))
        ev = self.chat("ohne 3", gespraech=gid)
        self.assertEqual(len(self.ki.an("/api/chat")), anfragen, "die Bestätigung braucht keine KI")
        self.assertIn("2 Notizen", self.text(ev))
        notizen = {i["text"]: i for i in self.ged.alle()}
        self.assertEqual(set(notizen), {"Ralph baut diese Woche am Leitstand", "Ralph kocht gern"})
        self.assertEqual(notizen["Ralph baut diese Woche am Leitstand"]["bis"], IN_DREI_TAGEN)
        self.assertEqual(notizen["Ralph kocht gern"]["quelle"], "fragerunde")
        self.assertIsNone(self.fr.aktiv())

    def test_stopp_ohne_gesammeltes(self):
        self.ki.antwort = "Erste Frage: Was machst du gern?"
        gid = self.gid(self.chat("Frag mich was"))
        anfragen = len(self.ki.an("/api/chat"))
        ev = self.chat("Stopp", gespraech=gid)
        self.assertEqual(self.text(ev), "Alles klar, Runde beendet.")
        self.assertEqual(len(self.ki.an("/api/chat")), anfragen)
        self.assertIsNone(self.fr.aktiv())

    def test_nein_verwirft_alles(self):
        self.ki.folge = {"/api/chat": ["Frage eins?", "Okay. Frage zwei?\n[merken: Hobbys | Ralph angelt]", "Danke."]}
        gid = self.gid(self.chat("Fragerunde"))
        self.chat("Angeln", gespraech=gid)
        self.chat("Weiß nicht", gespraech=gid)
        ev = self.chat("Nein, lieber nicht", gespraech=gid)
        self.assertIn("nichts gespeichert", self.text(ev))
        self.assertEqual(self.ged.alle(), [])

    def test_unklare_antwort_zweimal_geht_normal_weiter(self):
        self.ki.folge = {"/api/chat": ["Frage eins?", "Gut. Frage zwei?", "Ok.\n[merken: Hobbys | Ralph wandert]",
                                       "Normale Antwort"]}
        gid = self.gid(self.chat("Fragerunde"))
        self.chat("Alles mögliche", gespraech=gid)
        self.chat("Wandern", gespraech=gid)
        ev = self.chat("Hm, wie meinst du?", gespraech=gid)
        self.assertIn("„ohne 2“", self.text(ev))
        ev = self.chat("Erzähl mir lieber einen Witz über Programmierer", gespraech=gid)
        self.assertEqual(self.text(ev), "Normale Antwort")
        self.assertIsNone(self.fr.aktiv())
        self.assertEqual(self.ged.alle(), [])

    def test_ja_mit_zusatz_ergaenzt_und_fragt_erneut(self):
        # Ralph, 01.12. 22:45: "Ja, passt so, aber ..." was saved as a plain yes and MPS was lost
        self.ki.folge = {"/api/chat": [
            "Frage eins?", "Lumora also. Frage zwei?\n[merken: Jetzt | Ralph arbeitet diese Woche an Lumora | bis %s]"
            % IN_DREI_TAGEN, "Cool.\n[merken: Hobbys | Ralph ist DJ in Clubs in Stuttgart]",
            "MPS auch, klar.\n[merken: Jetzt | Ralph arbeitet diese Woche an Lumora und MPS | bis %s]\n"
            "[merken: Hobbys | Ralph ist DJ in Clubs in Stuttgart]" % IN_DREI_TAGEN]}
        gid = self.gid(self.chat("Fragerunde"))
        self.chat("Claude Code in unserem Projekt Lumora", gespraech=gid)
        ev = self.chat("Ich bin DJ in Clubs in Stuttgart", gespraech=gid)
        self.assertIn("Passt das?", self.text(ev))
        anfragen = len(self.ki.an("/api/chat"))
        ev = self.chat("Ja, passt so, aber ich arbeite natürlich auch an dem MPS Projekt.", gespraech=gid)
        self.assertEqual(len(self.ki.an("/api/chat")), anfragen + 1, "der Zusatz geht an die KI")
        system = self.system_der_letzten_anfrage()
        self.assertIn("auch an dem MPS Projekt", system)
        self.assertIn("[merken: Jetzt | Ralph arbeitet diese Woche an Lumora | bis %s]" % IN_DREI_TAGEN, system)
        text = self.text(ev)
        self.assertIn("1. Ralph arbeitet diese Woche an Lumora und MPS (gilt bis", text)
        self.assertIn("Passt das?", text)
        self.assertNotIn("merken", text)
        self.assertEqual(self.ged.alle(), [], "erst nach dem nächsten Ja wird gespeichert")
        ev = self.chat("Ja", gespraech=gid)
        letzte = [a["body"]["messages"][-1]["content"] for a in self.ki.an("/api/chat")]
        self.assertNotIn("Ja", letzte, "das reine Ja braucht keine KI (eine Zusammenfassung im Hintergrund zählt nicht)")
        self.assertIn("2 Notizen", self.text(ev))
        self.assertEqual({i["text"] for i in self.ged.alle()},
                         {"Ralph arbeitet diese Woche an Lumora und MPS", "Ralph ist DJ in Clubs in Stuttgart"})
        self.assertIsNone(self.fr.aktiv())

    def test_nur_ja(self):
        from jarvis.module.fragerunde import nur_ja
        for satz in ("Ja", "Ja, passt so.", "Passt, danke dir!", "Jo, speicher das", "Genau so ist es", "ok, gerne"):
            self.assertTrue(nur_ja(satz), satz)
        for satz in ("Ja, passt so, aber ich arbeite auch an MPS", "Ja, und ich bin auch Vater", "Ja, nur dass es Mittwoch ist"):
            self.assertFalse(nur_ja(satz), satz)

    def test_widerspruch_ersetzt_die_alte_notiz(self):
        alt = self.ged.merken("Ralph trinkt am liebsten Tee", thema="Vorlieben")
        self.ki.folge = {"/api/chat": ["Frage eins?", "Kaffee also! Frage zwei?\n[merken: Vorlieben | Ralph trinkt am "
                                       "liebsten Kaffee | ersetzt: Ralph trinkt am liebsten Tee]", "Gut."]}
        gid = self.gid(self.chat("Fragerunde"))
        ev = self.chat("Kaffee, eindeutig", gespraech=gid)
        ev = self.chat("Nichts weiter", gespraech=gid)
        self.assertIn("(statt bisher: Ralph trinkt am liebsten Tee)", self.text(ev))
        self.chat("Ja, passt", gespraech=gid)
        alle = self.ged.alle()
        self.assertEqual(len(alle), 1)
        self.assertEqual((alle[0]["id"], alle[0]["text"]), (alt["id"], "Ralph trinkt am liebsten Kaffee"))

    def test_quiz_zaehlt_und_korrigiert(self):
        a = self.ged.merken("Ralph wohnt in Vaihingen an der Enz", thema="Wohnort")
        b = self.ged.merken("Ralph trinkt keinen Kaffee am Morgen", thema="Vorlieben")
        self.ki.folge = {"/api/chat": ["Quiz! Du wohnst in Vaihingen, stimmt's?", "Punkt für mich. Du trinkst morgens "
                                       "keinen Kaffee?", "Oh, falsch.\n[merken: Vorlieben | Ralph trinkt morgens zwei Kaffee]"]}
        gid = self.gid(self.chat("Kennst du mich?"))
        system = self.system_der_letzten_anfrage()
        self.assertIn("Kennst-du-mich-Quiz", system)
        self.assertIn("Ralph wohnt in Vaihingen an der Enz", system, "älteste Notiz zuerst")
        self.chat("Stimmt", gespraech=gid)
        ev = self.chat("Quatsch, ich trinke zwei", gespraech=gid)
        text = self.text(ev)
        self.assertIn("Ergebnis: 1 von 2 richtig.", text)
        self.assertIn("(statt bisher: Ralph trinkt keinen Kaffee am Morgen)", text)
        self.chat("ja", gespraech=gid)
        texte = {i["id"]: i["text"] for i in self.ged.alle()}
        self.assertEqual(texte, {a["id"]: "Ralph wohnt in Vaihingen an der Enz", b["id"]: "Ralph trinkt morgens zwei Kaffee"})

    def test_quiz_braucht_notizen(self):
        ev = self.chat("Quiz")
        self.assertIn("zu wenig", self.text(ev))
        self.assertEqual(self.ki.an("/api/chat"), [])

    def test_aus_heisst_aus(self):
        self.einstellen(fragerunde="aus")
        ev = self.chat("Fragerunde")
        self.assertIn("ausgeschaltet", self.text(ev))
        self.assertIsNone(self.fr.aktiv())

    def test_angebot_selten_einmal_am_tag_und_ja_startet(self):
        self.einstellen(fragerunde="selten")
        gid = self.gid(self.chat("Hallo"))
        self.assertNotIn("zwei Minuten", self.text(self.chat("Wie geht's?", gespraech=gid)), "erst nach ein paar Worten")
        ev = self.chat("Und sonst?", gespraech=gid)
        self.assertIn("Hast du zwei Minuten für zwei schnelle Fragen?", self.text(ev))
        self.ki.antwort = "Super. Erste Frage: Woran sitzt du gerade?"
        self.chat("Ja klar", gespraech=gid)
        self.assertIn("FRAGERUNDE", self.system_der_letzten_anfrage())
        self.fr.runde = None
        self.ki.antwort = "Hallo Welt"
        self.assertNotIn("zwei Minuten", self.text(self.chat("Noch was", gespraech=gid)), "höchstens einmal am Tag")

    def test_nein_zum_angebot_macht_pause(self):
        self.einstellen(fragerunde="selten")
        self.fr.angebot_seit = time.time()
        ev = self.chat("Nein, jetzt nicht")
        self.assertIn("drei Tagen", self.text(ev))
        self.assertGreater(self.fr._stand()["pause_bis"], time.time() + 2 * 86400)
        self.fr._stand_aendern(lambda d: d.update(angebote=[]))
        self.assertEqual(self.fr.angebot(self.app.einstellungen.alle(), 10), "", "Pause nach dem Nein")

    def test_angebot_nicht_ausserhalb_der_uhrzeit(self):
        s = dict(self.app.einstellungen.alle(), fragerunde="selten", fragerunde_von=9, fragerunde_bis=21)
        nachts = time.mktime(datetime.datetime.now().replace(hour=23, minute=0).timetuple())
        self.assertEqual(self.fr.angebot(s, 10, jetzt=nachts), "")
        mittags = time.mktime(datetime.datetime.now().replace(hour=12, minute=0).timetuple())
        self.assertIn("zwei Minuten", self.fr.angebot(s, 10, jetzt=mittags))

    def test_abgelaufene_notiz_geht_an_keine_ki(self):
        self.ged.merken("Ralph hat Messe in Stuttgart", thema="Jetzt", bis=GESTERN)
        self.ged.merken("Ralph kocht gern", thema="Hobbys")
        self.chat("Was weißt du über mich?")
        system = self.system_der_letzten_anfrage()
        self.assertIn("Ralph kocht gern", system)
        self.assertNotIn("Messe in Stuttgart", system)
        self.assertEqual(len(self.ged.alle()), 2, "in der Liste bleibt sie")

    def test_bis_ueber_die_route(self):
        it = self.ged.merken("Ralph hat Urlaub", thema="Jetzt")
        s, _, t = self.roh("POST", "/api/gedaechtnis/bearbeiten", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps({"id": it["id"], "bis": IN_DREI_TAGEN}).encode())
        self.assertEqual(s, 200, t)
        self.assertEqual(self.ged.alle()[0]["bis"], IN_DREI_TAGEN)
        s, _, _ = self.roh("POST", "/api/gedaechtnis/bearbeiten", kopf={"Content-Type": "application/json", "X-Jarvis": "1"},
                           koerper=json.dumps({"id": it["id"], "bis": "morgen"}).encode())
        self.assertEqual(s, 400)
        self.ged.bearbeiten(it["id"], bis="")
        self.assertNotIn("bis", self.ged.alle()[0])

    def test_normales_lernen_kennt_bis(self):
        self.ki.antwort = "Viel Erfolg!\n[merken: Jetzt | Ralph hat Freitag einen Termin | bis %s]" % IN_DREI_TAGEN
        self.chat("Ich habe Freitag einen Termin")
        it = self.ged.alle()[0]
        self.assertEqual((it["text"], it["bis"]), ("Ralph hat Freitag einen Termin", IN_DREI_TAGEN))


if __name__ == "__main__":
    unittest.main()
