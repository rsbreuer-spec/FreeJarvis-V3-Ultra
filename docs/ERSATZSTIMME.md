# Ersatz-Stimme (offline)

Gemini Live bleibt die Hauptstimme. Die Ersatz-Stimme übernimmt den klassischen Weg, wenn Live nicht geht, und liest
auch getippte Antworten vor. Sie läuft ganz auf diesem PC und nur auf dem Prozessor; die Grafikkarte bleibt beim
lokalen Sprachmodell.

## Wann sie übernimmt

| Fall | Was passiert |
|---|---|
| Gemini-Kontingent erschöpft oder Schlüssel ungültig | Das Plugin `geminilive` schaltet für die Browser-Sitzung um ("Live erneut versuchen"). |
| Kein Internet, Fehler bei Google, Verbindung weg | Der Mikrofon-Knopf bleibt 5 Minuten lokal, Jarvis sagt es und hört zu. "Live starten" oben versucht es sofort wieder. |
| Einstellung "Sprachmodus: Klassisch" oder Plugin aus | Immer lokal. |
| Schalter "Ersatz-Stimme jetzt testen" | Immer lokal, auch wenn Live ginge. |

Solange die Ersatz-Stimme den Mikrofon-Knopf hat, pausiert auch das Weckwort „Hey Jarvis“ des Plugins. Steht das
Mikrofon auf „immer“, hört sie ohne Klick zu, sobald Live nicht die Hauptstimme ist.

Antworten kommen in diesem Weg von der KI, die gerade eingestellt ist. Ohne Internet muss das die lokale KI sein
(KI-Schalter bzw. Anbieter mit Adresse `127.0.0.1`).

## Ablauf

1. Der Browser nimmt auf (`web/app/hoeren-lokal.js`) und schneidet eine Äußerung nach Lautstärke aus: Sprache beginnt
   über dem Grundrauschen und endet nach 0,8 s Pause (höchstens 20 s).
2. `POST /api/hoeren` schickt sie an Jarvis. `jarvis/module/hoeren.py` startet bei Bedarf `whisper-server.exe`
   (nur 127.0.0.1, freier Port, `-ng` = ohne Grafikkarte) und beendet ihn nach 5 Minuten ohne Sprache. Unter Windows
   endet er immer mit Jarvis. Aufnahmen werden nicht gespeichert.
3. Der Text geht in den normalen Chat. Mit "Nur auf Weckwort reagieren" zählen auch knapp verhörte Formen ("Javis").
4. Jeder fertige Satz geht sofort an `POST /api/stimme`; Piper erzeugt ihn (ein Prozess je Satz). Datum, Uhrzeit,
   Einheiten und einige Namen werden vorher sprechbar geschrieben (`jarvis/kern/sprechtext.py`).

## Dateien

Erwartet unter `E:\KI-Modelle\stimme\` (anderer Ort: Umgebungsvariable `JARVIS_STIMME_ORDNER` oder die Pfade in den
Einstellungen):

```
whisper\whisper-server.exe  (+ DLLs, whisper.cpp ohne CUDA)
models\ggml-small.bin
piper\piper.exe             (+ DLLs, espeak-ng-data)
piper\de_DE-thorsten-high.onnx  (+ .onnx.json)
```

Leere Pfade in den Einstellungen werden beim Start aus diesem Ordner vorbelegt.

## Einstellungen (Stimme & Mikrofon)

- **Ersatz-Stimme (offline)**: an/aus. Aus: Spracherkennung und Stimme des Browsers wie früher.
- **Ersatz-Stimme jetzt testen**: danach Seite neu laden. Bei Mikrofon "immer" hört Jarvis sofort zu.
- **Spracherkennung der Ersatz-Stimme**: Whisper (lokal) oder Browser (online).
- **Whisper-Programm / -Modell**, **Piper-Programm / -Stimme**, **Eigene Wörter**, **Whisper beenden nach**.
- Knopf **Ersatz-Stimme prüfen**: Piper spricht einen Satz, Whisper schreibt ihn mit (ohne Mikrofon).

Änderungen an den Schaltern wirken nach dem Neuladen der Seite. Die Stimme "aus" bleibt stumm; "ElevenLabs" bleibt
ElevenLabs und weicht nur aus, wenn es nicht antwortet.

## Gemessen (Ryzen 5 7500F, 30.11.2026, Testsätze aus Sprachsynthese, kein echtes Mikrofon)

| | Wert |
|---|---|
| Whisper small, warm | 1,05 s je Satz (höchstens 1,2 s), erster Satz mit Start 1,6 s |
| Whisper-Speicher | 630 MB Arbeitsspeicher belegt, 1,1 GB reserviert; 0 nach der Ruhezeit |
| Piper thorsten-high | 0,6 bis 1,8 s je Satz, kurzzeitig 290 MB |
| Ende der Äußerung bis erster Ton | rund 3,6 s (0,8 Pause, 1,0 Whisper, 0,5 Bonsai, 1,3 Piper) |
| dasselbe, wenn Bonsai erst aufwachen muss | rund 9 s |

Vergleich: `ggml-large-v3-turbo` verstand verrauschte Sätze besser, braucht auf dem Prozessor aber 6 s je Satz und
1,7 GB. Parakeet ließ sich nicht vergleichen: Das Programm läuft auf dem Prozessor, ein Modell
(`ggml-parakeet-tdt-0.6b-v3.bin`) liegt nicht auf dem PC.
