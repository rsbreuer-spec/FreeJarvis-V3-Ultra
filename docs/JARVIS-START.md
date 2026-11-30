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

## Live sprechen und Jarvis-Monitor

Das Monitor-Fenster (`-Monitor 3` oder `dienst\jarvis-monitor.ps1 -Monitor 3`) zeigt die **Zentrale**. Mit dem
Plugin „Gemini Live“ startet ein **Klick auf den Orb** das Gespräch, ein zweiter legt auf (die Orb-Farbe zeigt den
Zustand). **Stumm** erscheint während des Gesprächs über dem Dock.

- Der Mikrofon-Knopf unter dem Chat macht dasselbe, solange unter Einstellungen → Stimme & Mikrofon
  „Gemini Live“ gewählt ist. „Klassisch“ nutzt die Ersatz-Stimme (Whisper und Piper auf diesem PC, siehe
  [ERSATZSTIMME.md](ERSATZSTIMME.md); ausgeschaltet: die Spracheingabe des Browsers) und das gewählte Modell. Ohne
  Gemini-Schlüssel oder mit „Strikt lokal“ gilt immer „Klassisch“.
- Im Modus „Gemini Live“ hört die klassische Spracheingabe nicht mit (auch nicht „immer zuhören“ und ihr Weckwort):
  ein Gespräch beginnt mit **„Hey Jarvis“** oder einem Klick.
- **Weckwort „Hey Jarvis“** (Hinweis über dem Dock nur bei einer Störung): Solange kein Gespräch läuft, prüft der Browser den Ton lokal
  (openWakeWord, nur Prozessor, nichts verlässt den PC). Beim Aufwachen leuchtet der Rand kurz auf; zwei leise Töne
  heißen „jetzt reden“. Nur am PC, nicht auf gekoppelten Geräten. Im Klassisch-Modus ist es aus.
- Aufgelegt wird von selbst: nach 30 Sekunden Stille auf beiden Seiten oder wenn dein Satz mit einem Abschiedssatz
  endet („Danke, das war's“, „Tschüss Jarvis“). Das gilt auch für per Knopf gestartete Gespräche. Danach hört das
  Weckwort wieder.
- Einstellen unter Einstellungen → Gemini Live: Weckwort an/aus, Empfindlichkeit (reagiert nicht: höher; wacht
  allein auf: niedriger; die Browser-Konsole zeigt den Wert des letzten ähnlichen Klangs), nur wenn jemand
  im Raum ist (Raumwächter), Sekunden Stille, Abschiedssätze (mit Semikolon getrennt).
- Live ist die Hauptstimme, Klassisch der Ersatz: Meldet Google ein erschöpftes Kontingent (Tempolimit) oder
  einen ungültigen Schlüssel, sagt Jarvis das in einer Zeile im Chat, der Mikrofon-Knopf arbeitet für den Rest der
  Browser-Sitzung klassisch, und **Live erneut versuchen** (oder ein Klick auf den Orb) probiert es wieder. Der bezahlte
  Tarif von Gemini hebt das Limit an. Bei Netz- oder Google-Fehlern bleibt der Knopf mit der Ersatz-Stimme 5 Minuten
  lokal; ein blockiertes Mikrofon schaltet nicht um.
- Während eines Gesprächs: Mitschrift und Freigaben stehen im Chat, die Leinwand liegt über der Mitte, die Kamera-
  und Bildschirm-Knöpfe (Einstellungen → Sehen) senden Live-Bilder. Mitschriften werden nicht gespeichert.
- Der Raumwächter läuft auch in der Zentrale, dort nur am PC, nicht auf gekoppelten Geräten.
- Die eigene Live-Seite gibt es weiterhin: `/plugins/geminilive/web/index.html`.
- Nach Änderungen an Plugin-Dateien (Update) muss das Plugin unter Einstellungen → Updates & Plugins neu bestätigt
  werden, danach Jarvis neu starten.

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
- Bilder: Mit Bild-Modul (siehe „Bonsai sieht“) versteht der Server sie; im Harness nicht eigens getestet.
- Die angezeigten Kosten sind erfunden: Claude Code rechnet mit Anthropic-Preisen, lokal kostet nichts.
- Bonsai ist ein deutlich kleineres Modell als die Claude-Modelle: Ergebnisse prüfen.
- Kontext 98304 Token. Davon belegen die Anweisungen schon beim ersten Satz rund 7600.

Gemessen (RTX 5060 Ti): erste Antwort nach rund 10 Sekunden (Server schlief), Folgefragen unter 1 bis 5 Sekunden, eine
Aufgabe mit mehreren Werkzeug-Schritten rund 40 Sekunden.

Kommt nach einem Claude-Code-Update der Fehler „System message must be at the beginning“, hat sich die nicht
dokumentierte Variable `CLAUDE_CODE_MODEL_CAPABILITIES` geändert (siehe `Set-BonsaiUmgebung` im Skript).

## Bonsai sieht (Bild-Modul)

Bonsai ist von sich aus ein Textmodell. Mit der passenden mmproj-Datei von PrismML
(`Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf`, Repo `prism-ml/Ternary-Bonsai-2.5-27B-GGUF`, 629 MB) versteht es Bilder.
Nichts verlässt den PC.

- Start über `jarvis-start.ps1`: Pfad in `dienst\jarvis-config.ps1` (`BonsaiBildModul`).
- Start über den KI-Schalter: Einstellungen → KI-Schalter → „Bild-Modul (mmproj)“.
- Angehängt wird `--mmproj <Datei> --no-mmproj-offload --image-max-tokens 1024`: Das Modul läuft auf dem Prozessor und
  braucht keinen Grafikspeicher. Für die Grafikkarte `--mmproj-offload` in die übrigen Startoptionen schreiben.
- Prüfen: `http://127.0.0.1:8080/props` muss unter `modalities` `"vision": true` zeigen.

Fragst du dann im Chat am PC „Siehst du mich?“, holt die lokale KI ein einzelnes Bild aus der laufenden
Raumwächter-Kamera. Voraussetzungen: „Fotos ansehen“ und Raumwächter an, Chat-KI und Bild-KI lokal. Gespeichert wird
nur die Antwort, nicht das Bild.

## Kontext und Grafikspeicher

Bonsai startet mit 98304 Token Kontext (8 Bit). Das belegt rund 10,2 GB Grafikspeicher (gemessen, RTX 5060 Ti 16 GB).
Nach 10 Minuten ohne Frage gibt der Server die Grafikkarte von selbst frei.

Wird der Grafikspeicher knapp (unter 1,5 GB frei), meldet der Status des KI-Schalters `gpu_knapp`. Der Kontext
verkleinert sich dabei nicht von selbst: Die Option `--fit` von llama.cpp ändert einen mit `-c` festgelegten Kontext
nie und erkennt unter Windows den Verbrauch anderer Programme nicht zuverlässig. Windows lagert dann in den
Arbeitsspeicher aus; im Test lud der Server trotzdem. Mit anderen grafikintensiven Programmen kann er langsamer werden.
Wer dauerhaft Platz braucht, trägt einen kleineren Wert bei `-c` ein.

Der KI-Schalter zeigt „Kontext x / y Token“. Dafür muss der Server mit `--metrics` laufen (in den Startoptionen
enthalten). `/slots` wird nur nach neuer Aktivität abgefragt, weil jede Abfrage den Leerlauf-Timer zurücksetzt.
