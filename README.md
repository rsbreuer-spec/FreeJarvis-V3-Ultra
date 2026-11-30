# Project FreeJarvis 3

Dein persönlicher KI-Assistent – auf deinem eigenen PC. Schreiben oder sprechen, lokal mit Ollama oder in der Cloud,
mit Gedächtnis, Bots, Missionen, Workflow-Studio, Smart Home, Kamera, Gesten und Handy-App.

**Handbuch mit allen Funktionen und Beispielen (Bots, Missionen, Fähigkeiten, Studio, Zeitpläne): [Project-FreeJarvis-Handbuch.pdf](Project-FreeJarvis-Handbuch.pdf)**  
Kurzanleitung zum Einstieg: [docs/FreeJarvis-Anleitung.pdf](docs/FreeJarvis-Anleitung.pdf)

- **Zentrale** mit lebendigem Kern, Widgets und Chat. Frei wählbare Grundfarbe, Hell/Dunkel und 32 Oberflächen
  (darunter das Gehirn aus dem Max-Klon), die alle auf die Maus reagieren.
- **Schnell:** erstes Wort nach 0,2 s, die Stimme beginnt nach dem ersten Satz. Der Hardware-Assistent empfiehlt das
  passende Modell.
- **KI nach Wahl:** Ollama (lokal), ChatGPT, Gemini oder Claude. Alle Kosten in Euro, mit Monatslimit.
- **Agenten:** Bots mit eigener KI (Text, Bild, Sprache, Sehen, Suche, Code), Missionen in mehreren Schritten,
  Workflow-Studio, Zeitpläne. Die Bots kreisen um Jarvis.
- **Sinne:** Mikrofon mit Weckwort, Stimmen (Browser, Piper lokal, ElevenLabs), Kamera, Gesichter, Gesten.
- **Wissen:** Gedächtnis als „Gehirn“-Netz, Websuche, Weltkarte mit Nachrichten, Mail lesen und Entwürfe.
- **Zuhause:** Home Assistant, PC-Steuerung mit Freigabe per Klick, Handy im Heimnetz (HTTPS, Kopplung per QR-Code).
- **Sicher und privat:**
  - Nur dein PC und gekoppelte Geräte kommen herein.
  - „Strikt lokal“, Privat-Weiche und Kostenlimit; unter Datenschutz zeigt eine Grafik, was den PC verlässt.
  - 308 Tests, die meisten davon Angriffe auf den eigenen Server.
  - Eigener [Prüfbericht](docs/PRUEFBERICHT.md).

Von FreeJarvis 2.1 umziehen: `python -m jarvis --uebernehmen "Pfad\zu\FreeJarvis_2.1"` (Einstellungen, Schlüssel,
Routinen, Bots, Gedächtnis).

Project FreeJarvis 3 vereint FreeJarvis 2.1 und den Max-Klon zu einem Assistenten: lokal oder Cloud, mit Stimme, Agenten,
Gedächtnis, Kamera, Gesten und neuen Oberflächen. Der Kern braucht weiterhin **nur Python**, nichts zu installieren.

## Starten

1. Python 3.8 oder neuer installieren (Windows: Haken bei „Add python.exe to PATH“)
2. `start.bat` doppelklicken (Mac/Linux: `sh start.sh`), oder im Ordner: `python -m jarvis`
3. Der Browser öffnet `http://localhost:5050`

Optionen: `--port 5050`, `--daten ORDNER`, `--kein-browser` (siehe `python -m jarvis --help`).

Handy, Tablet oder ein zweiter PC: [docs/HANDY.md](docs/HANDY.md).
Dauerbetrieb (Autostart, systemd, Docker): Ordner `dienst/` und `docker-compose.yml`.

## Tests

```
python -m unittest discover -s tests
```

308 Tests, davon die meisten Angriffe auf den eigenen Server: fremde Webseiten (CSRF), DNS-Rebinding, Pfad-Tricks,
SSRF, Umleitungen, Proxys, Schlüssel-Lecks in Antworten und Logs, Prompt-Injection über Suchtreffer und Dateien.
Dazu Datenschutz-Tests gegen einen
Schein-KI-Server (`tests/schein_ki.py`), der mitschreibt, was Jarvis wohin schickt. Details:
[docs/SICHERHEIT.md](docs/SICHERHEIT.md).

## Aufbau

| Ort | Inhalt |
| --- | --- |
| `jarvis/kern/` | Server, Sicherheit, Einstellungen, ausgehende Verbindungen, Protokoll |
| `jarvis/agenten/` | Werkzeuge mit Risikostufen und Agenten-Schleife (Missionen) |
| `jarvis/ki/` | KI-Anbieter (Ollama, Claude, OpenAI-kompatibel), Privat-Weiche, Prompt, Antwort-Filter |
| `jarvis/module/` | Module: `system`, `ki`, `kosten`, `gedaechtnis`, `wetter`, `homeassistant`, `befehle`, `welt`, `websuche`, `mail`, `pc`, `stimme`, `sehen`, `gesicht`, `gesten`, `fenster`, `bilder`, `bots`, `missionen`, `faehigkeiten`, `twitch`, `workflows`, `chat`, `zeitplaene`, `geraete`. Vorlage für eigene: `_vorlage.py` |
| `jarvis/app.py` | lädt Module, verbindet alles |
| `web/` | alles, was der Browser bekommt (und nur das): `index.html` (Zentrale), `einstellungen.html`, `kern/` (Design, Chat, Sinne), `app/` (Kern, Widgets, Mikrofon), `vendor/` (fremde Bibliotheken mit Prüfsummen) |
| `daten/` | entsteht beim ersten Start: Einstellungen, Schlüssel, Logs. **Persönlich, nie weitergeben.** |
| `tests/` | Tests |
| `docs/` | Anleitung (PDF), Architektur, Sicherheit, Prüfbericht, Handy |
| `werkzeuge/` | Release-Skript (prüft auf persönliche Daten und Geheimnisse, baut das Paket) |
| `dienst/` | Autostart (Windows), systemd-Dienst (Linux) |

Mehr: [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md).

## Was gegenüber 2.1 schon besser ist

- Alles Persönliche liegt in `daten/`. Update heißt künftig: neuen Ordner entpacken, `daten/` übernehmen.
- Schlüssel liegen getrennt in `daten/schluessel.json`. `einstellungen.json` kann man zur Fehlersuche herzeigen.
- Strengere Schutzregeln: keine Inline-Skripte mehr erlaubt, Sec-Fetch-Site-Prüfung, Proxys aus der Umgebung werden
  ignoriert, SSRF-Prüfung nach DNS-Auflösung, Logs werden geschwärzt.
- Einstellungen mit Schema: jede Option mit Typ und Grenzen, Änderungen ganz oder gar nicht.
- Der Gesprächsverlauf liegt auf dem Server. Jede Nachricht weiß, ob sie lokal blieb oder in der Cloud war. Eine
  Cloud-KI bekommt nur Cloud-Verlauf. Das ist zugleich die Grundlage dafür, dass später Handy und PC dasselbe
  Gespräch sehen.
- **Schneller:** Unter Windows wartete jede Verbindung zu Ollama über `localhost` 2 Sekunden (IPv6-Versuch). Jetzt
  kommt das erste Wort nach rund 0,2 statt 4,3 Sekunden (gemessen mit llama3.2).
- Ollama hält das Modell geladen (einstellbar), damit nicht jede Pause einen Kaltstart kostet.
- Ausgehende Verbindungen gehen nur an die vorher geprüften IP-Adressen. DNS-Tricks laufen ins Leere.
- **Schutz vor Prompt-Injection:** Hat Jarvis in einer Runde Suchtreffer oder einen Dateiinhalt gelesen, braucht jede
  PC-Aktion deinen Klick, auch wenn „Vor jeder Aktion fragen“ aus ist. Eine präparierte Webseite kann Jarvis so
  nicht unbemerkt Dateien schreiben lassen.
- PC-Pfade gehärtet (Skript-Erkennung am endgültigen Pfad, keine NTFS-Datenströme, keine Makro-Dateien öffnen).
- Antworten aus lokalen oder privaten Gesprächen gehen nicht zum Vorlesen an ElevenLabs, außer du erlaubst es.
- Bots: Schlüssel in eigener Datei, im Protokoll geschwärzt. Neuer Einstellungstyp für Listen wie Routinen.
- Sparmodus: Reine Befehle beantwortet Jarvis auch mit lokaler KI selbst, schneller und verlässlicher.

## Missionen (neu)

Im Chat zum Beispiel: `Mission: Schreib eine Einkaufsliste für Spaghetti Bolognese in die Datei einkauf.md`

Jarvis plant und arbeitet Schritt für Schritt mit Werkzeugen (Arbeitsordner, Wetter, Systemwerte, Gedächtnis,
Websuche, Bots, PC-Steuerung – nur was eingeschaltet ist). Jeder Schritt ist im Chat sichtbar, „Stopp“ beendet
sofort. Ergebnisse landen in `daten/arbeit/Datum_Titel/`. Grenzen für Schritte, Minuten und Kosten sind einstellbar
(Einstellungen, Agenten & Missionen). Funktioniert auch mit kleinen lokalen Modellen; große Modelle (z. B. Claude)
arbeiten deutlich zuverlässiger.

Weitere Möglichkeiten:
- **Bots als Agenten:** `@Name Mission: …` – der Bot arbeitet mit seiner eigenen KI und nur den Werkzeugen, die du
  ihm erlaubst (Einstellungen der Bots, Feld „Erlaubte Werkzeuge“).
- **Bild-Bot:** Bot mit Art „bild“, KI „openai“ und eigenem Schlüssel, dann `@Grafik ein Fuchs im Herbstwald`.
- **Fähigkeiten:** Nach einer gelungenen Mission „Als Fähigkeit speichern“, später `Fähigkeit: Name`.
- **Mail:** Einstellungen, Mail (IMAP und App-Passwort). Dann z. B. `Mission: Fasse meine ungelesenen Mails zusammen`
  oder `Mission: Antworte dem Chef, dass der Termin passt` – der Entwurf braucht deinen Klick, gesendet wird nie.
- **Nachrichten und Live-Daten:** `Zeig mir die Nachrichten`, `Nachrichten zu Raumfahrt`, `Videos über den Mars`,
  `Gab es heute Erdbeben?`, `Flugzeuge über Frankfurt`.
- **Persönlichkeit:** Profile anlegen, dann `Persönlichkeit: Name`.
- **Kamera und Bildschirm:** Einstellungen, Sehen. Dann die Kamera- oder Bildschirm-Taste oben im Chat; Frage vorher ins Eingabefeld
  schreiben, „Objekte“ ankreuzen für Markierungen. Für lokal ein Bildmodell laden, z. B. `ollama pull gemma3`.
- **Gesicht und Gesten:** Einstellungen, Sehen. Angelernt wird in der Einrichtung, Schritt „Kamera“ (frontal, halb
  links, halb rechts; nur Merkmalswerte, kein Foto). Die Gesicht-Taste erkennt nur, die Hand-Taste schaltet die
  Gesten an (Faust = Stopp).
- **Twitch:** Einstellungen, Twitch: Kanal eintragen. Jarvis antwortet, wenn ihn jemand im Chat anspricht.
- **Zeitpläne:** Einstellungen, Zeitpläne. Zum Beispiel werktags 07:00 „Guten Morgen“ (Briefing). Läuft ohne Mensch,
  deshalb werden alle Freigaben automatisch abgelehnt.

## Lizenz

© Max Kröner. **PolyForm Noncommercial 1.0.0**: Nutzen, anpassen, ändern und tüfteln ist erlaubt, solange es nicht
kommerziell ist. Verkauf und kommerzielle Nutzung sind nicht erlaubt (auch nicht umbenannt oder „mit Einrichtung“).
Verständlich erklärt in der Oberfläche unter „Lizenz“ (`web/lizenz.html`) und in [Rechtshinweis.txt](Rechtshinweis.txt);
verbindlich ist [LICENSE](LICENSE). Sicherheitslücken bitte direkt melden: [SECURITY.md](SECURITY.md).

## Updates und Plugins

Project FreeJarvis 3 ist die finale Grundlage. Neue Funktionen, Oberflächen und Grafiken kommen als **Plugins**,
Fehlerbehebungen als **Update**. Beides geht unter **Einstellungen → Updates & Plugins** mit einem Klick. Deine
Daten (`daten/`) und Plugins (`plugins/`) bleiben dabei immer erhalten; der alte Programmstand wird vorher in
`sicherung/` gesichert. Ohne Oberfläche: `python -m jarvis --update FreeJarvis-x.y.z.zip`.

Plugins installierst du als .zip oder kopierst den Ordner nach `plugins/`. Neue Plugins sind aus, bis du sie am PC
bestätigst. Eigene Plugins bauen: [docs/PLUGINS.md](docs/PLUGINS.md) mit dem Beispiel `docs/plugin-beispiel/polarlicht/`.

## Projekt unterstützen

Project FreeJarvis ist für private Nutzung kostenlos. Wer das Projekt unterstützen möchte: Spendenlink über PayPal
folgt in Kürze (auch in der Oberfläche unter Einstellungen → Über & Lizenz).
