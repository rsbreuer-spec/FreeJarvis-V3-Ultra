# Jarvis starten, beenden, Autostart (Windows)

Jarvis (Port 5050) und die lokale KI Bonsai (Port 8080) laufen unsichtbar im Hintergrund, unabhängig von anderen
Programmen. Was schon auf seinem Port läuft, wird nicht ein zweites Mal gestartet.

## Mit einem Klick

Doppelklick auf `dienst\jarvis-start.vbs`. Gestartet wird erst Bonsai, dann Jarvis; danach öffnet sich die
Jarvis-Seite im Browser. Das Laden des Modells dauert etwas.

Für ein Desktop-Symbol: Rechtsklick auf die Datei → Weitere Optionen → Senden an → Desktop.

## Beenden

```powershell
powershell -ExecutionPolicy Bypass -File "E:\Claude Code\Eigene Projekte\FreeJarvisV3Ultra\dienst\jarvis-stopp.ps1"
```

Beendet wird nur Jarvis, der mit diesen Skripten gestartet wurde, und `llama-server.exe` am eingetragenen Pfad.
Mit `-NurAnzeigen` wird nichts beendet, nur aufgelistet.

## Autostart bei der Windows-Anmeldung

| Aktion | Befehl (im Projektordner) |
|---|---|
| Einrichten | `powershell -ExecutionPolicy Bypass -File dienst\jarvis-start.ps1 -AutostartEinrichten` |
| Mit Monitor-Fenster | zusätzlich `-Monitor 3` (Nummer des Bildschirms) |
| Entfernen | `powershell -ExecutionPolicy Bypass -File dienst\jarvis-start.ps1 -AutostartEntfernen` |

Es entsteht genau eine Verknüpfung `Jarvis-Autostart.lnk` im Autostart-Ordner (Win+R, `shell:startup`). Löschen der
Datei entfernt den Autostart ebenfalls. Kein Registry-Eintrag, keine geplante Aufgabe, keine Admin-Rechte.

Das ältere `windows-autostart.ps1` (nur Jarvis, ohne Bonsai) nicht zusätzlich einrichten.

## Einstellungen und Protokolle

- Pfade, Ports und Startoptionen: `dienst\jarvis-config.ps1`
- Protokolle: `daten\jarvis-start.log`, `daten\jarvis.log`, `daten\bonsai.log`

## Bonsai-Harness: mit dem lokalen Modell arbeiten

Der Bonsai-Harness ist Claude Code (das Kommandozeilen-Programm), das statt mit Anthropic mit Bonsai auf diesem PC
spricht: chatten, an Dateien arbeiten, Befehle ausführen, Skills nutzen.

| Weg | So geht es |
|---|---|
| Doppelklick | `dienst\bonsai-harness.vbs` (Verknüpfung auf den Desktop wie oben) |
| Jarvis, Knopf | Kachel „KI-Schalter“ → „Bonsai-Harness öffnen“ |
| Jarvis, Sprache | „Jarvis, öffne den Bonsai-Harness“ (Gemini Live oder Mission), auch „… den Bonsai-Chat“ |
| Anderer Ordner | `powershell -ExecutionPolicy Bypass -File dienst\bonsai-harness.ps1 -Ordner "D:\Mein\Projekt"` |
| Nur Chat im Browser | `dienst\bonsai-harness.vbs -Chat` (Weboberfläche von llama-server, `http://127.0.0.1:8080/`) |

Läuft Bonsai noch nicht, wird er mit den Einstellungen aus `jarvis-config.ps1` gestartet (Jarvis selbst nicht). Dann
öffnet sich ein neues Fenster (Windows Terminal, sonst PowerShell) im Ordner `%USERPROFILE%\Bonsai-Werkstatt`.

Voraussetzungen für Knopf und Sprache: Plugin „KI-Schalter“ eingeschaltet, Jarvis neu gestartet. Für die Sprache
zusätzlich „PC-Steuerung“ an; es gelten deren Freigaben (Klick, wenn „Vor jeder Aktion fragen“ an ist, und immer nach
fremdem Text). Gekoppelte Geräte brauchen das Recht „PC-Steuerung“, das Fenster geht immer am PC auf.

### Beim ersten Start

Einmalig fragt Claude Code nach dem Farbschema und ob dem Ordner vertraut wird („Yes, I trust this folder“). Eine
Anmeldung ist nicht nötig.

### Getrennt vom normalen Claude Code

Alle Umgebungsvariablen gelten nur in diesem Fenster. Der Harness hat eine eigene Konfiguration in
`%USERPROFILE%\.claude-bonsai`; Anmeldung, Einstellungen, MCP-Server, Skills und Gedächtnis des normalen Claude Code
werden nicht benutzt und nicht verändert. Eigene Skills für Bonsai gehören nach `%USERPROFILE%\.claude-bonsai\skills`
oder in den Arbeitsordner unter `.claude\skills`.

### Was geht, was nicht

- Geht (getestet): Antworten, Dateien anlegen und lesen, Shell-Befehle, Skills, Webseiten abrufen (WebFetch).
- Geht nicht: Websuche (läuft sonst auf den Servern von Anthropic), MCP-Server, Unteragenten, Zeitpläne. Diese
  Werkzeuge sind abgeschaltet, auch damit die Anweisungen kurz bleiben (`Get-ClaudeArgumente` im Skript).
- Bilder versteht der Server so nicht.
- Die angezeigten Kosten sind erfunden: Claude Code rechnet mit Anthropic-Preisen, lokal kostet nichts.
- Bonsai ist ein deutlich kleineres Modell als die Claude-Modelle: Ergebnisse prüfen.
- Kontext 65536 Token. Davon belegen die Anweisungen schon beim ersten Satz rund 7600.

Gemessen (RTX 5060 Ti): erste Antwort nach rund 10 Sekunden (Server schlief), Folgefragen unter 1 bis 5 Sekunden, eine
Aufgabe mit mehreren Werkzeug-Schritten rund 40 Sekunden.

Kommt nach einem Claude-Code-Update der Fehler „System message must be at the beginning“, hat sich die nicht
dokumentierte Variable `CLAUDE_CODE_MODEL_CAPABILITIES` geändert (siehe `Set-BonsaiUmgebung` im Skript).

## Kontext und Grafikspeicher

Bonsai startet mit 65536 Token Kontext (8 Bit). Das belegt geschätzt rund 1 GB mehr Grafikspeicher als mit 32768.
Nach 10 Minuten ohne Frage gibt der Server die Grafikkarte von selbst frei.

Der KI-Schalter zeigt „Kontext x / y Token“. Dafür muss der Server mit `--metrics` laufen (in den Startoptionen
enthalten). `/slots` wird nur nach neuer Aktivität abgefragt, weil jede Abfrage den Leerlauf-Timer zurücksetzt.
