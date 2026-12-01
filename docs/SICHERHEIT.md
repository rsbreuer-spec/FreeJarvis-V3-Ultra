# Sicherheit · Prüfbericht und Bedrohungsmodell

Dieses Dokument wächst mit jeder Phase. Jeder Befund bekommt eine Nummer (S-xx), Schwere, Wahrscheinlichkeit und
den Stand der Behebung. Vor dem Release von 3.0 wird es vollständig geprüft.

## Grundsätze

1. **Nur dieser PC** ist Standard. Zugriff aus dem Heimnetz kommt erst mit Gerätekopplung und HTTPS (Phase 5).
2. Jede Eingabe von außen (Webseite, Mail, Datei, Feed, Chat, Bild) ist **fremder Text, nie Anweisung**.
3. Kritische Aktionen brauchen eine **Freigabe durch den Menschen**, die eine KI nicht selbst erteilen kann.
4. Schlüssel verlassen den Server nie in Richtung Browser und landen nie im Klartext im Log.
5. Ehrlich bleiben: Ein Programm unter deinem eigenen Benutzerkonto kann Jarvis bedienen und `daten/` lesen.

## Schutz in Phase 0 (getestet)

| Angriff | Schutz | Test |
| --- | --- | --- |
| Fremde Webseite schickt Befehle (CSRF) | X-Jarvis + Content-Type JSON + Origin exakt + keine CORS-Freigabe | `test_sicherheit_http.Herkunft` |
| DNS-Rebinding (evil.example → 127.0.0.1) | Host muss exakt localhost/127.0.0.1/[::1]:Port sein, auch für Dateien | `test_dns_rebinding_fremder_host` |
| Anderer Dienst auf localhost:3000 | Origin mit Port, Sec-Fetch-Site same-site abgelehnt | `test_fremder_origin…`, `test_sec_fetch_site` |
| Formular einer fremden Seite | nur `application/json` | `test_formular_einer_fremden_seite` |
| Pfad-Tricks (`..`, `%2e`, `\`, `::$DATA`, NUL, versteckte Dateien) | nur `web/`, Auflösen dann prüfen, Endungs-Liste | `Dateien.test_pfad_tricks` |
| Riesige oder verschachtelte Anfragen | 1 MB, Tiefe 32, Content-Length Pflicht, kein chunked | `Koerper` |
| Einbetten in fremde Seite (Clickjacking) | `frame-ancestors 'none'`, X-Frame-Options DENY | `Kopfzeilen` |
| Eingeschleustes Skript (XSS) | CSP ohne `unsafe-inline` für Skripte, Text nur per textContent | `Kopfzeilen` |
| Schlüssel im Browser | maskiert, Schema ohne Standardwerte für Geheimes, getrennte Datei | `Geheimnisse` |
| Schlüssel im Log oder in Fehlermeldungen | Schwärzung (bekannte Werte + Muster), kein Stacktrace an Browser | `test_absturz_ohne_stacktrace…`, `Protokoll` |
| SSRF (Jarvis soll interne Adressen abrufen) | Einstufung nach DNS-Auflösung, 0.0.0.0/Multicast gesperrt | `test_netz.Ziele` |
| Umleitung mit API-Schlüssel an fremdes Ziel | Umleitungen werden nie verfolgt | `test_umleitung_wird_nicht_verfolgt` |
| „Strikt lokal“ über Proxy umgangen | Proxys aus Umgebungsvariablen werden ignoriert | `test_proxy_aus_umgebung…` |
| DNS wird zwischen Prüfung und Verbindung umgeschaltet | Verbindung nur zu den geprüften IPs (festgenagelt), TLS prüft weiter den Namen | `test_dns_umschalten_nach_pruefung…` |
| Name zeigt teils auf Internet, teils lokal | jede aufgelöste Adresse muss erlaubt sein | `test_netz.Ziele` |
| Kaputte oder manipulierte Einstellungsdatei | Typprüfung beim Laden, kaputte Datei wird gesichert | `test_kern.SpeicherTest` |

## Schutz in Phase 1a: Chat und Datenschutz (getestet gegen Schein-KI-Server)

| Regel | Test (`test_chat.py`) |
| --- | --- |
| Lokaler Verlauf und lokale Antworten gehen nie an eine Cloud-KI, auch nicht nach dem Wechsel zu Claude | `test_lokaler_verlauf_geht_nicht_in_die_cloud` |
| Private Daten (IBAN, Passwort …) gehen an die lokale KI, ohne lokale KI wird nichts gesendet | `test_privat_weiche…`, `test_privat_ohne_lokale_ki…` |
| Eine als privat erkannte Nachricht taucht später auch nicht im Cloud-Verlauf auf | `test_privat_weiche_leitet_um` |
| Strikt lokal: keine einzige Anfrage an Claude, nicht einmal die Modellliste | `test_strikt_lokal…` |
| Gedächtnis bleibt lokal, solange es nicht freigegeben ist | `test_gedaechtnis_bleibt_lokal` |
| Eine Cloud-KI kann ohne Freigabe nichts ins Gedächtnis schreiben ([merken: …] wird ignoriert) | `test_cloud_darf_ohne_freigabe…` |
| Kostenlimit: ohne bekannten Preis oder bei erreichtem Limit wird nichts gesendet | `test_limit_…` |
| Schlüssel erscheint nie im Antwort-Strom | jeder Chat-Test |
| Gesprächs-Kennung kann keine Pfade enthalten | `test_ungueltige_gespraeche` |

Der Verlauf liegt jetzt auf dem Server, jede Nachricht trägt `ort: lokal|cloud`. Der Browser kann der KI keinen
Verlauf unterschieben.

## Schutz in Phase 1b: Befehle und Bots

| Regel | Test (`test_chat.py`, Klasse `BefehleUndBots`) |
| --- | --- |
| Verneinte Sätze und Fragen lösen keine Routine aus (F-09 aus 2.1) | `test_routine_und_verneinung` |
| Webseiten nur mit http(s), ohne Zugangsdaten in der Adresse | `test_webseite_ohne_tricks` |
| Wetter: bei Strikt lokal keine Anfrage, nur Internet-Ziele (kein Umweg ins Heimnetz) | `test_wetter_und_strikt_lokal` |
| Routinen: nur bekannte Felder und Aktionen | `test_routinen_werden_geprueft` |
| Bot-Schlüssel maskiert, getrennt gespeichert, im Protokoll geschwärzt | `test_bot_schluessel_maskiert_und_getrennt` |
| Jarvis' Schlüssel geht nie an die eigene Adresse eines Bots | `test_eigene_adresse_bekommt_nicht_jarvis_schluessel` |
| Lokal gibt Jarvis nie selbst an einen Cloud-Bot ab (F-07 aus 2.1), Cloud-Bots stehen lokal nicht im Team-Hinweis | `test_lokal_gibt_nicht_an_cloud_bot_ab` |
| Privates an einen Cloud-Bot bleibt lokal und landet nicht in der Bot-Statistik | `test_privates_an_cloud_bot_bleibt_lokal` |
| Bot-Verlauf aus: auch die letzte Aufgabe wird nicht gespeichert (F-05 aus 2.1) | `test_bot_verlauf_aus` |

## Schutz in Phase 1c: PC, Home Assistant, Websuche, Stimme

Neue Grundregel: **Fremder Text macht die Runde „fremd“.** Hat Jarvis in dieser Runde Suchtreffer oder einen
Dateiinhalt gelesen, braucht jede PC-Aktion eine Freigabe per Klick, auch wenn „Vor jeder Aktion fragen“ aus ist.
Fremder Text wird der KI außerdem zwischen `<<<` und `>>>` als „keine Anweisung“ markiert.

| Regel | Test (`test_phase1c.py`) |
| --- | --- |
| Prompt-Injection über ein Suchergebnis: ohne Klick wird nichts geschrieben | `test_prompt_injection_aus_suchtreffer` |
| Prompt-Injection über einen gelesenen Dateiinhalt: ohne Klick wird nichts geschrieben | `test_nach_datei_lesen_braucht_schreiben_freigabe` |
| Gegenprobe: Ohne die Regel schlagen beide Tests fehl (geprüft) | – |
| Pfade: kein Ausbruch aus freigegebenen Ordnern (`..`, absolut, `~`) | `PfadHaertung.test_ausbruch_nach_draussen` |
| Pfade: keine NTFS-Datenströme, kein Punkt/Leerzeichen am Ende, keine reservierten Namen | `PfadHaertung.test_windows_tricks` |
| Skripte werden am endgültigen Pfad erkannt und immer erst gezeigt | `test_skript_erkennung…`, `test_skript_immer_mit_freigabe` |
| Öffnen nie für Programme, Skripte, Verknüpfungen, Office-Dateien mit möglichen Makros | `test_kein_oeffnen_von_programmen_und_makros` |
| Programme nur aus der Freigabe-Liste, ohne Parameter | `test_programm_nur_aus_liste` |
| Ordnerlisten und Dateiinhalte nicht an Cloud-KI (ohne Freigabe) | `test_pc_liste_und_cloud_sperre` |
| Freigabe-Karte zeigt genau den Inhalt, der geschrieben wird. Dieselbe Aktion nur einmal je Runde | `test_pc_schreiben_mit_freigabe` |
| Home Assistant: verneint/Fragen schalten nicht, Szenen brauchen Startwort, Schlösser nicht freigegeben | `test_ha_…` |
| Home Assistant: Token nie im Browser. Die KI kann nichts schalten (nur dein Satz oder eine Routine) | `test_ha_token_nie_im_browser` |
| Websuche: nicht mit privaten Daten im Begriff, nicht bei Strikt lokal | `test_keine_suche_mit_privaten_daten_oder_strikt` |
| ElevenLabs: Antworten aus lokalen/privaten Gesprächen gehen nicht dorthin, Strikt lokal sperrt | `test_elevenlabs_nur_fuer_cloud_antworten` |

## Schutz in Phase 2a: Agenten und Missionen

| Regel | Test (`test_missionen.py`) |
| --- | --- |
| Der Agent schreibt nur in seinen eigenen Arbeitsordner (kein `..`, kein absoluter Pfad, kein Datenstrom, keine .exe) | `test_arbeitsordner_ist_ein_kaefig` |
| Höchstens N Schritte, dieselbe Anfrage nie zweimal | `test_schrittgrenze_und_keine_wiederholung` |
| Not-Aus: danach keine einzige KI-Anfrage mehr | `test_not_aus` |
| Kostengrenze je Mission (Cloud) | `test_kostengrenze_cloud` |
| Kritische Werkzeuge nur mit Klick | `test_kritisches_werkzeug_braucht_klick` |
| Prompt-Injection über Suchtreffer in einer Mission: PC-Aktion danach nur mit Klick | `test_prompt_injection_ueber_suche_in_mission` |
| Cloud-Mission: Gedächtnis-Werkzeug wird gar nicht angeboten, Gedächtnis geht nicht in die Cloud | `test_cloud_mission_ohne_gedaechtnis` |
| Privater Auftrag läuft lokal, lokale Mission gibt nicht an Cloud-Bots ab | `test_privater_auftrag…`, `test_lokale_mission…` |
| Strikt lokal: keine Websuche, kein Wetter | `test_strikt_lokal_ohne_websuche_und_wetter` |
| Ausgeschaltete Werkzeuge sind auch mit „nachsichtigem“ Format nicht aufrufbar | `test_nachsicht_nur_fuer_bekannte_werkzeuge`, `test_werkzeuge_ausserhalb_der_liste_unbekannt` |
| Erfundene Fortsetzungen kleiner Modelle werden abgeschnitten und gehen nicht in den Verlauf | `test_erfundene_fortsetzung_wird_abgeschnitten` |

## Schutz in Phase 2b

| Regel | Test |
| --- | --- |
| Natives Tool-Calling geht durch dieselbe Prüfung wie Steuerzeilen (unbekannte Werkzeuge, falsche Parameter) | `test_nativ.test_unbekanntes_werkzeug…` |
| Prompt-Injection auch beim nativen Weg: nach fremdem Text PC nur mit Klick | `test_nativ.test_injection_nativ` |
| Abgeschaltete Werkzeuge stehen gar nicht im Schema | `test_nativ.test_ollama_nativ` |
| Bot-Missionen nur mit den Werkzeugen des Bots; kein Bot ruft Bots | `test_phase2b.test_bot_mission_nur…`, `test_bot_rechte_filtern` |
| Bot-Mission nutzt die KI des Bots, nicht Jarvis' KI | `test_bot_mission_mit_eigener_ki` |
| Zeitplan ohne Mensch: Freigaben werden abgelehnt, PC-Aktion passiert nicht | `test_zeitplan_ohne_mensch_lehnt_freigaben_ab` |
| Bild-Bot: Privat-Weiche, Strikt lokal, Monatslimit, nur echte Bilddateien, strenge Bildnamen | `test_bild_…`, `test_bildnamen_sind_streng`, `test_kein_bild_kein_speichern` |

## Schutz in Phase 3a (`test_phase3a.py`)

| Regel | Test |
| --- | --- |
| Gelerntes wird erst nach Zustimmung gespeichert, nur einmal bestätigbar | `test_lernvorschlag_braucht_zustimmung` |
| Passwörter, Schlüssel, Kontodaten werden nie vorgeschlagen | `test_lernvorschlag_abgelehnt_und_verboten` |
| Mail: nur lesend, nichts wird als gelesen markiert | `test_mail_liste_und_lesen_ohne_markieren` |
| Mail-Entwurf nur mit Klick, es gibt keine Sende-Funktion | `test_mail_entwurf_braucht_klick…`, `test_mail_entwurf_abgelehnt` |
| Prompt-Injection über eine Mail: danach PC nur mit Klick (Gegenprobe: ohne Schutz schlägt der Test fehl) | `test_mail_injection_dann_pc` |
| Mail-Inhalte nicht an Cloud-KI, Mail-Werkzeuge in Cloud-Missionen nicht angeboten | `test_mail_nicht_in_die_cloud` |
| Mail ins Internet nur mit SSL, Strikt lokal sperrt, IMAP-Suche/Kennung/Empfänger geprüft | `test_mail_regeln` |
| Feeds mit DOCTYPE/ENTITY abgelehnt, javascript:-Links verworfen, Schlagzeilen sind fremder Text | `test_feed_mit_entities…`, `test_nachrichten_befehl`, `test_schlagzeilen_sind_fremder_text` |
| Welt bei Strikt lokal: keine einzige Anfrage | `test_welt_bei_strikt_lokal_aus` |
| Eigene Links nur http(s) | `test_eigene_links` |

## Schutz in Phase 3b (`test_phase3b.py`)

| Regel | Test |
| --- | --- |
| Mitgelieferte Bibliotheken unverändert (SHA-256), Lizenzen vorhanden | `Bibliotheken.test_pruefsummen` |
| CSP: nur WebAssembly erlaubt, kein eval, keine Inline-Skripte | `Bibliotheken.test_csp_nur_wasm` |
| Fotos nicht an Cloud-KI ohne eigene Freigabe, Strikt lokal nur lokal | `test_bilder_nicht_in_die_cloud` |
| Nur echte Bilder (Format an den Bytes), höchstens 6 MB; andere Schnittstellen bleiben bei 1 MB | `test_ungueltige_bilder`, `test_andere_routen_bleiben_bei_1mb` |
| Objekt-Kästen streng auf 0..1 begrenzt, kaputte Einträge verworfen | `test_objekte_streng_gelesen` |
| Gesicht: aus = nichts; nur gültige Merkmalswerte; fremdes Gesicht = unbekannt; Werte nie zurück an den Browser | `test_gesicht` |
| Diagramme nur mit Quelle und endlichen Zahlen | `test_fakten_und_diagramm` |
| Twitch: strenger Kanalname, IRC-Zeilen streng gelesen, Pausen, Sperrwörter | `test_irc_zeilen`, `test_twitch_annehmen_und_pausen` |
| Twitch: kein Gedächtnis, kein Nutzername, keine Werkzeuge, kein Home Assistant; Strikt lokal aus | `test_stream_bot_ohne_gedaechtnis_und_befehle` |
| Im Browser getestet: eingeschleustes HTML in Fakten wird als Text gezeigt, nicht ausgeführt | Live-Check |

## Schutz in Phase 4b (`test_workflows.py`, `test_oberflaeche.py`)

| Regel | Test |
| --- | --- |
| Workflows: nur bekannte Knotenarten, Kennungen `k1`…, ein Start, keine Kreise, höchstens 40 Knoten/80 Kanten | `Pruefung.test_regeln`, `test_kreis_verboten` |
| Werkzeug-Knoten nur mit Werkzeugen und Parametern aus dem Register | `Pruefung.test_regeln` |
| Texte bereinigt (Steuerzeichen), Längen und Koordinaten begrenzt | `test_bereinigt` |
| Workflow-Kennung beim Laden streng geprüft (kein `../`) | `test_speichern_laden_liste` |
| Nach einem KI-Schritt gilt der Ablauf als fremd: PC-Aktion nur mit Klick | `test_pc_nach_ki_schritt_nur_mit_klick` |
| Zeitplan startet Workflow ohne Mensch: Freigabe-Aktionen werden abgelehnt | `test_zeitplan_startet_workflow_ohne_mensch` |
| Werkzeug-Knoten schreiben in einen eigenen Arbeitsordner | `test_werkzeug_knoten_im_eigenen_ordner` |
| Weltkarte: Ebenen und Koordinaten streng geprüft, Strikt lokal = keine Abrufe | `test_welt_ebene_eingaben` |
| Kartenpopups nur als DOM-Elemente, Kacheln mit sparsamem Referrer | `test_karte_popups_ohne_html` |
| Oberfläche übersteht Serverausfall ohne unbehandelte Fehler | `test_robust_auf_allen_seiten` |
| Im Browser getestet: Workflow Start → Jarvis → Ende mit llama3.2, Gehirn, Weltkarte mit echten Daten | Live-Check |

## Schutz in Phase 4c (`test_themen.py`)

| Regel | Test |
| --- | --- |
| Oberfläche nur aus fester Liste (Server), Liste = Dateien = Einstellung | `test_einstellung_oberflaeche`, `test_liste_einstellung_und_dateien_passen` |
| Szenen ohne innerHTML, eval, fetch, Speicher, Cookies, location, postMessage, window.open | `test_szenen_ohne_gefaehrliche_aufrufe` |
| Szenen nur über den Adapter, nie direkt über window.Jarvis (Gegenprobe: eingeschleuster Zugriff schlägt an) | `test_szenen_ohne_gefaehrliche_aufrufe` |
| Adapter prüft die Kennung vor dem Laden; Szenen dürfen nur `/api/system` lesen | `test_adapter_laedt_nur_bekannte_szenen_und_liest_wenig` |
| Im Browser getestet: alle 24 Szenen durch alle Zustände, 3D-Szenen, Farbwechsel, Handybreite. Jarvis lässt sich nicht in fremde Rahmen (iframe) laden | Live-Check |

## Schutz in Phase 5a: Heimnetz (`test_heimnetz.py`)

Standard bleibt „Nur dieser PC“. Der Heimnetz-Modus öffnet einen **zweiten** Zugang (HTTPS, Port 5443). Der PC selbst
bleibt auf `http://localhost` und braucht keine Kopplung.

| Regel | Test |
| --- | --- |
| HTTPS-Zugang nur ohne gekoppeltes Gerät: nichts außer der Kopplungsseite (Seiten → Umleitung, API → 401) | `test_ohne_geraet_nur_kopplungsseite` |
| Nur Heimnetz-Adressen (privat, Tailscale 100.64/10, Link-local); Internet-Adressen abgewiesen, auch IPv4 in IPv6 | `test_internet_adressen_abgewiesen` |
| Host nur Adressen dieses PCs oder eingetragene Namen; Origin genau `https://<host>`; Sec-Fetch-Site cross-site abgewiesen | `test_fremde_adressen_und_seiten` |
| Kein Klartext auf dem HTTPS-Port | `test_kein_klartext` |
| Einmal-Code: 10 Zeichen, 5 Minuten, nur einmal; Code nur am PC erzeugbar | `test_kopplung_einmal_und_cookie_sicher`, `test_code_laeuft_ab` |
| 5 falsche Codes: Code ungültig und Kopplung 5 Minuten gesperrt | `test_codes_raten_sperrt` |
| Geräteschlüssel als Cookie `__Host-jarvis`: Secure, HttpOnly, SameSite=Strict, ohne Domain; gespeichert nur der SHA-256-Hash | `test_kopplung_einmal_und_cookie_sicher` |
| Gefälschte, verkürzte, doppelte oder fremd benannte Cookies abgewiesen; nach 10 Fehlversuchen 10 Minuten Sperre je IP | `test_gefaelschte_schluessel`, `test_viele_falsche_schluessel_sperren` |
| Entfernte Geräte kommen sofort nicht mehr herein | `test_widerruf` |
| Rechte je Gerät: ohne „pc“ keine Freigaben und kein PC-Werkzeug, ohne „haus“ kein Home Assistant, ohne „einstellungen“ nur Nutzung | `test_rechte_und_einschraenkung` |
| Geräte verwalten nur am PC (doppelt geprüft: im Zugang und im Modul) | `test_koppeln_nur_ueber_https_und_verwaltung_nur_am_pc` |
| Ein Gerät, das sich verbindet und schweigt, blockiert den Server nicht (Handschlag im eigenen Thread, 10 s) | `test_stille_verbindung_blockiert_nicht` |
| Zertifikate: gültige Kette (mit openssl geprüft), Adressen im Zertifikat, neue Adresse → neues Server-Zertifikat, CA bleibt | `Zertifikate` |
| QR-Code: Reed-Solomon und Formatbits nach den Beispielen der Norm | `QR` |
| Gegenproben: Rechte-Prüfung, Geräte-Prüfung und Heimnetz-Prüfung einzeln abgeschaltet → Tests schlagen an | von Hand |

Wichtig für dich:
- **„Einstellungen ändern“ ist fast Vollzugriff.** Wer Einstellungen, Zeitpläne und Workflows ändern darf, kann sich auf
  Umwegen auch PC-Aktionen einrichten. Gib dieses Recht nur deinem eigenen Gerät.
- **Ein Handy mit Geräteschlüssel ist wie ein Schlüssel zur Haustür.** Geht es verloren: am PC unter Geräte entfernen.
- **Nie eine Portfreigabe im Router einrichten.** Jarvis lehnt Internet-Adressen zwar ab, aber für unterwegs ist
  Tailscale der richtige Weg (siehe docs/HANDY.md).

## Schutz in Phase 6: Tempo (`test_tempo.py`)

| Regel | Test |
| --- | --- |
| Piper: nur Programm `piper`/`piper.exe`, Stimme `*.onnx` mit `.json`; feste Argumente, keine Shell, Zeitlimit; Zwischendatei gelöscht; nichts in die Cloud | `test_piper_spricht_lokal`, `test_piper_nur_echtes_programm` |
| Teile beim satzweisen Vorlesen streng geprüft (Ganzzahl 0–199) | `test_satzweise_teile_einer_antwort` |
| Messen nur für installierte Ollama-Modelle, strenger Name | `test_messen` |
| Vorwärmen höchstens einmal pro Minute je Modell, nicht bei Cloud, nicht wenn aus | `test_vorwaermen_laedt_modell_einmal`, `test_kein_vorwaermen_wenn_aus_oder_cloud` |
| Strikt lokal: Vorwärmen erreicht kein Ollama im Internet | `test_strikt_lokal_blockiert_internet_ollama` |
| Gegenproben: Piper-Namensprüfung und Doppel-Sperre einzeln abgeschaltet → Tests schlagen an | von Hand |

Hinweis zu Piper: Wer das Recht „Einstellungen ändern“ hat, bestimmt den Pfad. Das ist ein weiterer Grund, dieses
Recht nur dem eigenen Gerät zu geben. Jarvis startet trotzdem nur Dateien mit dem Namen piper bzw. piper.exe.

## Befunde

| Nr. | Befund | Schwere | Stand |
| --- | --- | --- | --- |
| S-01 | **Max-Klon:** Server prüft weder Host noch Origin noch eine eigene Kopfzeile. Jede geöffnete Webseite kann `/api/chat` aufrufen (einfacher POST ohne Vorabfrage) und damit Werkzeuge auslösen: Mails lesen, Kamera, Dateien im Arbeitsordner, Gedächtnis. Über DNS-Rebinding sind auch die Antworten lesbar. Mit `--open` ist er zudem ohne Anmeldung im ganzen Netz erreichbar. | hoch | Max-Code wird nicht übernommen, alle Funktionen werden hinter der Schutzschicht von 3.0 neu gebaut. **Empfehlung für den laufenden Max-Klon:** nur starten, wenn gebraucht, und nicht mit `--open`. |
| S-02 | 2.1: Anzeige-Einstufung `fritz.box` (ohne Vorsilbe) galt als Internet. | niedrig | in 3.0 behoben, Test vorhanden |
| S-03 | 2.1: Origin-Vergleich ignorierte das Schema (`https://localhost:5050` wurde akzeptiert). Praktisch kaum ausnutzbar. | niedrig | in 3.0 behoben, Test vorhanden |
| S-04 | 2.1: urllib übernimmt Proxys aus Umgebungsvariablen. „Strikt lokal“ hätte über einen Proxy ins Internet gehen können. | mittel | in 3.0 behoben, Test vorhanden. Kandidat für ein 2.1.1 |
| S-06 | 2.1 (und 3.0 vor dem Fix): `localhost` zeigt unter Windows zuerst auf `::1`. Ollama lauscht nur auf IPv4, jede Verbindung wartet 2 s. Pro Nachricht 2 Verbindungen = **4 s Verzögerung** vor dem ersten Wort. Kein Sicherheitsproblem, aber spürbar. | Tempo | in 3.0 behoben (IPv4 zuerst, gemessen: 4,3 s → 0,18 s bis zum ersten Wort). **Für 2.1.1:** Standardadresse `http://127.0.0.1:11434` statt `localhost` |
| S-07 | 2.1: Ob ein Skript geschrieben wird (Pflicht-Nachfrage), wurde am noch nicht bereinigten Namen entschieden. `Ordner/start.py ` (Leerzeichen am Ende) entging der Pflicht-Nachfrage, geschrieben wurde trotzdem `start.py`. Wirkt nur, wenn „Nachfragen“ aus ist. | mittel | in 3.0 behoben (Entscheidung am endgültigen Pfad), Test vorhanden |
| S-08 | 2.1: Suchtreffer und Dateiinhalte gingen ohne Kennzeichnung an die KI. Eine präparierte Webseite hätte bei ausgeschaltetem Nachfragen eine Dateiaktion auslösen können. | mittel | in 3.0: Kennzeichnung als fremder Text + Pflicht-Freigabe nach fremdem Inhalt, Angriffstests vorhanden |
| S-09 | 2.1: Antworten aus lokalen oder privaten Gesprächen gingen zum Vorlesen an ElevenLabs (Cloud). | mittel (Datenschutz) | in 3.0 nur mit ausdrücklicher Erlaubnis, sonst Browser-Stimme. Test vorhanden |
| S-10 | 2.1: Pfade mit NTFS-Datenstrom (`datei.txt:x`) und reservierte Windows-Namen wurden nicht abgefangen. | niedrig | in 3.0 abgelehnt, Test vorhanden |
| S-11 | 2.1: `.doc`, `.xls`, `.ppt` (können Makros enthalten) durften per „Datei öffnen“ gestartet werden. | niedrig | in 3.0 nicht mehr öffnbar |
| S-12 | Erster V3-Versuch (`FreeJarvis_V3/welt.py`): Abrufe über urllib direkt. Umleitungen werden verfolgt (ein Feed könnte auf eine Adresse im Heimnetz umleiten), Proxys aus der Umgebung übernommen. DOCTYPE wurde per Regex entfernt statt abgelehnt. | mittel | in 3.0 über kern.netz, DOCTYPE/ENTITY wird abgelehnt |
| S-13 | Max-Klon: Das automatische Lernen speichert ohne Rückfrage. Über fremden Text (Webseite, Mail) ließe sich so etwas ins Gedächtnis schmuggeln. | mittel | in 3.0 Standard „vorschlag“: erst nach Zustimmung |
| S-14 | Max-Klon: Die Gesichtserkennung ist Teil der Erschaffer-Prüfung. Ein Foto des Gesichts kann sie täuschen. | mittel | in 3.0 nur Komfort, schaltet nichts frei |
| S-05 | 2.1: Für die Oberflächen ist `script-src 'unsafe-inline'` nötig. Eine HTML-Einschleusung würde dort Skripte ausführen. | mittel (nur zusammen mit einer zweiten Lücke) | 3.0 verbietet Inline-Skripte. Die Oberflächen werden beim Umzug umgestellt |

## Restrisiken (bekannt, bewusst)

- **Weltkarte:** Beim Anzeigen sehen OpenFreeMap (Karte, Schriften), NASA GIBS (Nachtlichter) und RainViewer
  (Regenradar) deine IP-Adresse und den Kartenausschnitt. Genau diese drei Ziele stehen im `connect-src` – nur für
  `/welt.html` und den Karten-Worker, nie für andere Seiten. Wer das nicht möchte, lässt die Weltkarte aus oder nutzt
  „Strikt lokal“ (dann fällt die Freigabe weg und nichts davon wird geladen).
- **Workflows mit KI-Schritten** sind so verlässlich wie das Modell. Kleine Modelle erfinden manchmal Dinge (im Test:
  „Google Docs“). Die harten Regeln gelten trotzdem: PC-Aktionen nach einem KI-Schritt nur mit Klick.

- **Programme unter dem eigenen Benutzerkonto** können die Prüfungen am lokalen Zugang erfüllen. Ein Geräteschlüssel
  auch für localhost bringt dagegen nichts: Solche Programme könnten ihn ebenso aus daten/ lesen. Hier hilft nur ein
  sauberer PC.
- **Eigene Zertifizierungsstelle (Heimnetz):** Wer die Datei `daten/tls/ca.key` stiehlt, kann Zertifikate ausstellen,
  denen dein Handy vertraut (wenn du die CA dort installiert hast). Die Datei liegt bei deinen anderen privaten Daten.
  Wer das nicht möchte, installiert die CA nicht und klickt die Warnung im Browser weg – dann geht aber die App
  (PWA) nicht.
- **Rebinding gegen den HTTPS-Zugang** scheitert dreifach: falscher Host, falsches Zertifikat, kein Cookie (gilt nur für
  die Adresse, auf der gekoppelt wurde).
- **Privat-Weiche ist Mustererkennung**, keine Garantie. Wer sicher gehen will, nutzt „Strikt lokal“. Das steht so
  auch in der Oberfläche.
- `style-src 'unsafe-inline'` bleibt vorerst erlaubt (für Stilangaben aus JavaScript). Stile können keine Skripte
  ausführen. Das Risiko ist gering.
- ~~DNS zwischen Prüfung und Verbindung~~: behoben in Phase 1a (IPs werden festgenagelt).
- **Prompt-Injection ist nicht vollständig lösbar.** Eine KI kann fremden Text immer falsch verstehen. Deshalb hängt
  die Sicherheit nicht an der KI, sondern an harten Regeln: Freigabe per Klick, keine Lösch- oder Befehlsaktionen,
  Home Assistant nur über deinen eigenen Satz. Die KI kann Antworten verfälschen, aber nichts unbemerkt am PC tun.
- **Home-Assistant-Skripte** können alles, was du dort erlaubst, auch Schlösser. Jarvis startet ein Skript nur auf
  deinen Satz mit Startwort oder per Routine.
- **Browser-Stimmen** können Online-Stimmen sein (z. B. „Google Deutsch“). Bei Strikt lokal nimmt Jarvis nur
  Stimmen, die der Browser als lokal meldet.
- **Zeitpläne laufen ohne Mensch.** Alles, was eine Freigabe bräuchte, passiert nicht. Was ohne Freigabe geht
  (Arbeitsordner, Websuche, Bots, Home-Assistant-Routinen über eine Nachricht), kann ein Zeitplan auslösen – das legst
  du beim Anlegen fest.
- **Bildschirmfotos** zeigen alles, was gerade offen ist (auch Passwörter in anderen Fenstern). Der Browser fragt
  jedes Mal, welcher Bildschirm geteilt wird; Jarvis macht genau ein Foto. Standard: nur an die lokale Bild-KI.
- **Twitch-Antworten** kommen von einer KI und können trotz aller Regeln daneben liegen. Sperrwörter und Pausen
  helfen, eine Garantie gibt es nicht; die Antworten werden nur bei dir eingeblendet, nicht im Chat gepostet.
- **Webhooks** dürfen absichtlich auch ins Heimnetz (Node-RED). Die Adresse legst nur du in einer Routine fest.

## Ordner-Isolation der PC-Steuerung (Nachtrag 25.11.2026)

Gemeldet von ElronMacBong (Issue #5 zu 2.1). Freigegebene Ordner werden nicht mehr nur über Pfade geprüft. Jede
Lese- und Schreibaktion prüft die geöffnete Datei selbst: echter Ort, normale Datei, kein Hardlink. Geschrieben wird
nie in eine bestehende Datei hinein. Neue Fassung und Sicherung entstehen als frische Dateien und ersetzen das Ziel
per Umbenennen. Details und Restrisiko: docs/PRUEFBERICHT.md (F-04, F-05, R-8). Für 2.1.1 vorgemerkt.
