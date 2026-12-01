# Kalender plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""Plugin „Kalender“, the iCal reader (plugins/kalender/ical.py): lines, values, time zones (from the file, the EU
rule, UTC, floating), all-day events, and repeating events (RRULE, EXDATE, RDATE, RECURRENCE-ID). Everything comes
out in German time."""
import datetime as dt
import importlib.util
import os
import unittest
import unittest.mock

from helfer import WURZEL

_spec = importlib.util.spec_from_file_location("jarvis_test_kalender_ical",
                                               os.path.join(WURZEL, "plugins", "kalender", "ical.py"))
ical = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ical)

BERLIN_TZ = """BEGIN:VTIMEZONE
TZID:Europe/Berlin
BEGIN:DAYLIGHT
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
TZNAME:CEST
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
TZNAME:CET
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE
"""
NEW_YORK_TZ = """BEGIN:VTIMEZONE
TZID:America/New_York
BEGIN:DAYLIGHT
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
DTSTART:20070311T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
DTSTART:20071104T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE
"""


def cal(*events, zones=""):
    body = "".join("BEGIN:VEVENT\n%s\nEND:VEVENT\n" % e.strip() for e in events)
    return ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Test//DE\nX-WR-CALNAME:Test\n" + zones + body
            + "END:VCALENDAR\n").replace("\n", "\r\n")


def occ(text, start, end):
    """[(start, end, title)] in German time."""
    events = ical.parse(text)["events"]
    return [(o["start"], o["end"], o["event"].title) for o in ical.occurrences(events, start, end)]


def starts(text, start, end):
    return [s for s, e, t in occ(text, start, end)]


D = dt.datetime
DEC = (D(2026, 12, 1), D(2027, 1, 1))


class Zeilen(unittest.TestCase):
    def test_entfalten_und_escapes(self):
        text = cal("UID:1\nSUMMARY:Lieferung\\, Uferbar\\; Tor 2\n  hinten\nDESCRIPTION:Zeile 1\\nZeile 2 \\\\ Ende\n"
                   "LOCATION:Weinstr. 13\nDTSTART:20261202T090000Z")
        e = ical.parse(text)["events"][0]
        self.assertEqual(e.title, "Lieferung, Uferbar; Tor 2 hinten")
        self.assertEqual(e.text, "Zeile 1\nZeile 2 \\ Ende")
        self.assertEqual(e.place, "Weinstr. 13")

    def test_parameter_mit_anfuehrungszeichen(self):
        self.assertEqual(ical.split_line('DTSTART;TZID="Europe/Berlin";X-A="a:b;c":20261201T100000'),
                         ("DTSTART", {"TZID": "Europe/Berlin", "X-A": "a:b;c"}, "20261201T100000"))
        self.assertEqual(ical.split_line("SUMMARY:Treffen: 10 Uhr"), ("SUMMARY", {}, "Treffen: 10 Uhr"))

    def test_kategorien_als_liste(self):
        e = ical.parse(cal("UID:1\nSUMMARY:x\nDTSTART:20261202T090000Z\nCATEGORIES:RBE,Uferbar\\, Bar"))["events"][0]
        self.assertEqual(e.categories, ["RBE", "Uferbar, Bar"])

    def test_keine_kalenderdatei(self):
        with self.assertRaises(ical.IcalFehler):
            ical.parse("<html>Bitte anmelden</html>")

    def test_kaputte_termine_werden_uebersprungen(self):
        text = cal("UID:1\nSUMMARY:ohne Zeit", "UID:2\nSUMMARY:kaputt\nDTSTART:2026-12-02",
                   "UID:3\nSUMMARY:gut\nDTSTART:20261202T090000Z")
        r = ical.parse(text)
        self.assertEqual([e.title for e in r["events"]], ["gut"])
        self.assertEqual(r["skipped"], 2)
        self.assertEqual(r["name"], "Test")

    def test_abgesagt_fehlt(self):
        text = cal("UID:1\nSUMMARY:fällt aus\nSTATUS:CANCELLED\nDTSTART:20261202T090000Z",
                   "UID:2\nSUMMARY:bleibt\nSTATUS:CONFIRMED\nDTSTART:20261202T100000Z")
        self.assertEqual([t for s, e, t in occ(text, *DEC)], ["bleibt"])

    def test_dauer(self):
        self.assertEqual(ical.parse_duration("PT1H30M"), dt.timedelta(minutes=90))
        self.assertEqual(ical.parse_duration("P1W"), dt.timedelta(days=7))
        self.assertEqual(ical.parse_duration("-P1DT2H"), -dt.timedelta(days=1, hours=2))
        with self.assertRaises(ical.IcalFehler):
            ical.parse_duration("PT")


class Zeitzonen(unittest.TestCase):
    def test_utc_winter_und_sommer(self):
        text = cal("UID:1\nSUMMARY:w\nDTSTART:20261202T090000Z\nDTEND:20261202T100000Z",
                   "UID:2\nSUMMARY:s\nDTSTART:20260702T090000Z\nDURATION:PT30M")
        self.assertEqual(occ(text, D(2026, 1, 1), D(2027, 1, 1)),
                         [(D(2026, 7, 2, 11), D(2026, 7, 2, 11, 30), "s"), (D(2026, 12, 2, 10), D(2026, 12, 2, 11), "w")])

    def test_tzid_aus_der_datei(self):
        text = cal("UID:1\nSUMMARY:x\nDTSTART;TZID=Europe/Berlin:20260702T100000\nDTEND;TZID=Europe/Berlin:20260702T1100"
                   "00", zones=BERLIN_TZ)
        self.assertEqual(occ(text, D(2026, 7, 1), D(2026, 7, 3)), [(D(2026, 7, 2, 10), D(2026, 7, 2, 11), "x")])

    def test_fremde_zone_aus_der_datei(self):
        text = cal("UID:1\nSUMMARY:Call\nDTSTART;TZID=America/New_York:20261202T090000\nDURATION:PT1H",
                   "UID:2\nSUMMARY:Sommer\nDTSTART;TZID=America/New_York:20260702T090000", zones=NEW_YORK_TZ)
        self.assertEqual(starts(text, D(2026, 1, 1), D(2027, 1, 1)), [D(2026, 7, 2, 15), D(2026, 12, 2, 15)])

    def test_umstellung_in_den_usa_vor_europa(self):
        # 2026: USA switch on 8 March, Europe on 29 March: for three weeks the gap is 5 hours, not 6
        text = cal("UID:1\nSUMMARY:x\nDTSTART;TZID=America/New_York:20260316T090000", zones=NEW_YORK_TZ)
        self.assertEqual(starts(text, D(2026, 3, 1), D(2026, 4, 1)), [D(2026, 3, 16, 14)])

    def test_eu_regel_ohne_vtimezone(self):
        with unittest.mock.patch.dict("sys.modules", {"zoneinfo": None}):      # like Windows without zone data
            text = cal("UID:1\nSUMMARY:x\nDTSTART;TZID=Europe/Berlin:20260329T120000",
                       "UID:2\nSUMMARY:y\nDTSTART;TZID=Europe/London:20261202T120000",
                       "UID:3\nSUMMARY:z\nDTSTART;TZID=W. Europe Standard Time:20261202T120000")
            self.assertEqual(starts(text, D(2026, 1, 1), D(2027, 1, 1)),
                             [D(2026, 3, 29, 12), D(2026, 12, 2, 12), D(2026, 12, 2, 13)])

    def test_unbekannte_zone_gilt_als_deutsche_zeit(self):
        with unittest.mock.patch.dict("sys.modules", {"zoneinfo": None}):
            text = cal("UID:1\nSUMMARY:x\nDTSTART;TZID=Mars/Olympus:20261202T120000")
            self.assertEqual(starts(text, *DEC), [D(2026, 12, 2, 12)])

    def test_schwebende_zeit_bleibt(self):
        text = cal("UID:1\nSUMMARY:x\nDTSTART:20260702T120000")
        self.assertEqual(starts(text, D(2026, 7, 1), D(2026, 8, 1)), [D(2026, 7, 2, 12)])

    def test_berlin_umstellung(self):
        self.assertEqual(ical.berlin(D(2026, 3, 29, 0, 59)), D(2026, 3, 29, 1, 59))
        self.assertEqual(ical.berlin(D(2026, 3, 29, 1, 0)), D(2026, 3, 29, 3, 0))
        self.assertEqual(ical.berlin(D(2026, 10, 25, 0, 59)), D(2026, 10, 25, 2, 59))
        self.assertEqual(ical.berlin(D(2026, 10, 25, 1, 0)), D(2026, 10, 25, 2, 0))
        z = ical.BERLIN
        self.assertEqual(z.to_utc(D(2026, 7, 1, 12)), D(2026, 7, 1, 10))
        self.assertEqual(z.to_utc(D(2026, 12, 1, 12)), D(2026, 12, 1, 11))
        self.assertEqual(z.to_utc(D(2026, 3, 29, 2, 30)), D(2026, 3, 29, 1, 30))   # the gap: read as before

    def test_wiederholung_bleibt_bei_der_wanduhr(self):
        # weekly at 10:00 Berlin across the change of time: always 10:00, not 9:00 or 11:00
        text = cal("UID:1\nSUMMARY:x\nDTSTART;TZID=Europe/Berlin:20261015T100000\nRRULE:FREQ=WEEKLY;COUNT=4",
                   zones=BERLIN_TZ)
        self.assertEqual(starts(text, D(2026, 10, 1), D(2026, 12, 1)),
                         [D(2026, 10, 15, 10), D(2026, 10, 22, 10), D(2026, 10, 29, 10), D(2026, 11, 5, 10)])


class Ganztag(unittest.TestCase):
    def test_ein_und_mehrere_tage(self):
        text = cal("UID:1\nSUMMARY:Urlaub\nDTSTART;VALUE=DATE:20261204\nDTEND;VALUE=DATE:20261207",
                   "UID:2\nSUMMARY:Geburtstag\nDTSTART;VALUE=DATE:20261210")
        self.assertEqual(occ(text, *DEC), [(dt.date(2026, 12, 4), dt.date(2026, 12, 7), "Urlaub"),
                                           (dt.date(2026, 12, 10), dt.date(2026, 12, 11), "Geburtstag")])

    def test_mehrtaegig_ueberlappt_fenster(self):
        text = cal("UID:1\nSUMMARY:Urlaub\nDTSTART;VALUE=DATE:20261204\nDTEND;VALUE=DATE:20261207")
        self.assertEqual(len(occ(text, D(2026, 12, 6), D(2026, 12, 7))), 1)
        self.assertEqual(occ(text, D(2026, 12, 7), D(2026, 12, 8)), [])

    def test_jaehrlicher_geburtstag(self):
        text = cal("UID:1\nSUMMARY:Geburtstag\nDTSTART;VALUE=DATE:19800224\nRRULE:FREQ=YEARLY")
        self.assertEqual(starts(text, D(2027, 1, 1), D(2028, 1, 1)), [dt.date(2027, 2, 24)])

    def test_29_februar_nur_in_schaltjahren(self):
        text = cal("UID:1\nSUMMARY:x\nDTSTART;VALUE=DATE:20240229\nRRULE:FREQ=YEARLY")
        self.assertEqual(starts(text, D(2025, 1, 1), D(2029, 1, 1)), [dt.date(2028, 2, 29)])


class Wiederholungen(unittest.TestCase):
    def series(self, rule, start="20261201T100000", extra=""):
        return cal("UID:s\nSUMMARY:Serie\nDTSTART:%s\nRRULE:%s%s" % (start, rule, ("\n" + extra) if extra else ""))

    def test_taeglich_mit_count(self):
        self.assertEqual(starts(self.series("FREQ=DAILY;COUNT=3"), *DEC),
                         [D(2026, 12, 1, 10), D(2026, 12, 2, 10), D(2026, 12, 3, 10)])

    def test_taeglich_intervall_und_until(self):
        self.assertEqual(starts(self.series("FREQ=DAILY;INTERVAL=3;UNTIL=20261210T100000"), *DEC),
                         [D(2026, 12, 1, 10), D(2026, 12, 4, 10), D(2026, 12, 7, 10), D(2026, 12, 10, 10)])

    def test_until_in_utc(self):
        # 10:00 German time = 09:00 UTC; UNTIL 09:00 UTC on the 3rd still includes the 3rd
        text = cal("UID:s\nSUMMARY:x\nDTSTART;TZID=Europe/Berlin:20261201T100000\nRRULE:FREQ=DAILY;UNTIL=20261203T090000Z",
                   zones=BERLIN_TZ)
        self.assertEqual(len(starts(text, *DEC)), 3)

    def test_until_als_datum(self):
        self.assertEqual(len(starts(self.series("FREQ=DAILY;UNTIL=20261203"), *DEC)), 3)

    def test_woechentlich_mehrere_tage(self):
        self.assertEqual(starts(self.series("FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4"), *DEC),
                         [D(2026, 12, 1, 10), D(2026, 12, 3, 10), D(2026, 12, 8, 10), D(2026, 12, 10, 10)])

    def test_alle_zwei_wochen(self):
        self.assertEqual(starts(self.series("FREQ=WEEKLY;INTERVAL=2"), *DEC),
                         [D(2026, 12, 1, 10), D(2026, 12, 15, 10), D(2026, 12, 29, 10)])

    def test_alle_zwei_wochen_mit_wkst(self):
        # RFC 5545 example: WKST changes which days belong to one week
        mo = starts(self.series("FREQ=WEEKLY;INTERVAL=2;COUNT=4;BYDAY=TU,SU;WKST=MO", "19970805T090000"),
                    D(1997, 8, 1), D(1997, 9, 1))
        su = starts(self.series("FREQ=WEEKLY;INTERVAL=2;COUNT=4;BYDAY=TU,SU;WKST=SU", "19970805T090000"),
                    D(1997, 8, 1), D(1997, 9, 1))
        self.assertEqual([d.day for d in mo], [5, 10, 19, 24])
        self.assertEqual([d.day for d in su], [5, 17, 19, 31])

    def test_monatlich_am_tag(self):
        self.assertEqual(starts(self.series("FREQ=MONTHLY;COUNT=3", "20260131T100000"), D(2026, 1, 1), D(2027, 1, 1)),
                         [D(2026, 1, 31, 10), D(2026, 3, 31, 10), D(2026, 5, 31, 10)])       # months without a 31st: skipped

    def test_monatlich_letzter_tag(self):
        self.assertEqual([d.day for d in starts(self.series("FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3", "20260131T100000"),
                                                D(2026, 1, 1), D(2027, 1, 1))], [31, 28, 31])

    def test_monatlich_erster_montag_und_letzter_freitag(self):
        self.assertEqual(starts(self.series("FREQ=MONTHLY;BYDAY=1MO;COUNT=2", "20261207T180000"), D(2026, 12, 1), D(2027, 3, 1)),
                         [D(2026, 12, 7, 18), D(2027, 1, 4, 18)])
        self.assertEqual(starts(self.series("FREQ=MONTHLY;BYDAY=-1FR;COUNT=2", "20261225T180000"), D(2026, 12, 1), D(2027, 3, 1)),
                         [D(2026, 12, 25, 18), D(2027, 1, 29, 18)])

    def test_monatlich_letzter_werktag_mit_bysetpos(self):
        self.assertEqual([d.date() for d in starts(self.series("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3",
                                                                "20261231T100000"), D(2026, 12, 1), D(2027, 6, 1))],
                         [dt.date(2026, 12, 31), dt.date(2027, 1, 29), dt.date(2027, 2, 26)])

    def test_jaehrlich_mit_monat_und_tag(self):
        # Muttertag: second Sunday in May
        self.assertEqual(starts(self.series("FREQ=YEARLY;BYMONTH=5;BYDAY=2SU", "20260510T090000"), D(2027, 1, 1), D(2029, 1, 1)),
                         [D(2027, 5, 9, 9), D(2028, 5, 14, 9)])

    def test_exdate_und_rdate(self):
        text = self.series("FREQ=DAILY;COUNT=4", extra="EXDATE:20261202T100000,20261203T100000\nRDATE:20261220T150000")
        self.assertEqual(starts(text, *DEC), [D(2026, 12, 1, 10), D(2026, 12, 4, 10), D(2026, 12, 20, 15)])

    def test_exdate_mit_tzid_bei_utc_serie(self):
        text = cal("UID:s\nSUMMARY:x\nDTSTART:20261201T090000Z\nRRULE:FREQ=DAILY;COUNT=3\n"
                   "EXDATE;TZID=Europe/Berlin:20261202T100000", zones=BERLIN_TZ)
        self.assertEqual(starts(text, *DEC), [D(2026, 12, 1, 10), D(2026, 12, 3, 10)])

    def test_geaenderter_einzeltermin(self):
        text = cal("UID:s\nSUMMARY:Jour fixe\nDTSTART:20261201T090000Z\nDURATION:PT1H\nRRULE:FREQ=WEEKLY;COUNT=3",
                   "UID:s\nRECURRENCE-ID:20261208T090000Z\nSUMMARY:Jour fixe (verschoben)\nDTSTART:20261209T130000Z\n"
                   "DURATION:PT1H")
        self.assertEqual(occ(text, *DEC), [(D(2026, 12, 1, 10), D(2026, 12, 1, 11), "Jour fixe"),
                                           (D(2026, 12, 9, 14), D(2026, 12, 9, 15), "Jour fixe (verschoben)"),
                                           (D(2026, 12, 15, 10), D(2026, 12, 15, 11), "Jour fixe")])

    def test_verschoben_aus_dem_fenster_heraus_und_hinein(self):
        text = cal("UID:s\nSUMMARY:a\nDTSTART:20261201T090000Z\nRRULE:FREQ=WEEKLY;COUNT=3",
                   "UID:s\nRECURRENCE-ID:20261215T090000Z\nSUMMARY:b\nDTSTART:20261202T090000Z")
        self.assertEqual(occ(text, D(2026, 12, 2), D(2026, 12, 3)), [(D(2026, 12, 2, 10), D(2026, 12, 2, 10), "b")])
        self.assertEqual(occ(text, D(2026, 12, 15), D(2026, 12, 16)), [])

    def test_abgesagter_einzeltermin_einer_serie(self):
        text = cal("UID:s\nSUMMARY:a\nDTSTART:20261201T090000Z\nRRULE:FREQ=DAILY;COUNT=3",
                   "UID:s\nRECURRENCE-ID:20261202T090000Z\nSTATUS:CANCELLED\nSUMMARY:a\nDTSTART:20261202T090000Z")
        self.assertEqual(starts(text, *DEC), [D(2026, 12, 1, 10), D(2026, 12, 3, 10)])

    def test_endlose_serie_seit_langem(self):
        text = self.series("FREQ=DAILY", "20000101T080000")
        self.assertEqual(starts(text, D(2026, 12, 2), D(2026, 12, 3)), [D(2026, 12, 2, 8)])

    def test_count_zaehlt_auch_vor_dem_fenster(self):
        self.assertEqual(starts(self.series("FREQ=DAILY;COUNT=5", "20261120T100000"), *DEC), [])
        self.assertEqual(len(starts(self.series("FREQ=DAILY;COUNT=15", "20261120T100000"), *DEC)), 4)

    def test_seltene_regel_erscheint_einmal(self):
        text = self.series("FREQ=HOURLY;INTERVAL=2")
        o = ical.occurrences(ical.parse(text)["events"], *DEC)
        self.assertEqual([(x["start"], x["repeats"]) for x in o], [(D(2026, 12, 1, 10), True)])
        self.assertTrue(o[0]["event"].repeats_unexpanded)
        for rule in ("FREQ=YEARLY;BYWEEKNO=20", "FREQ=MONTHLY;BYDAY=9MO", "FREQ=WEEKLY;BYDAY=1MO", "FREQ=DAILY;BYHOUR=9"):
            self.assertTrue(ical.parse(self.series(rule))["events"][0].repeats_unexpanded, rule)

    def test_ueber_mitternacht(self):
        text = cal("UID:1\nSUMMARY:Party\nDTSTART:20261205T200000Z\nDTEND:20261206T020000Z")
        self.assertEqual(len(occ(text, D(2026, 12, 6), D(2026, 12, 7))), 1)       # still running on the 6th
        self.assertEqual(occ(text, D(2026, 12, 6, 4), D(2026, 12, 7)), [])


if __name__ == "__main__":
    unittest.main()
