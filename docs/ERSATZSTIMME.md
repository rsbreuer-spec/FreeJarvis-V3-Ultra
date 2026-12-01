# Ersatz-Stimme (offline)

Gemini Live bleibt die Hauptstimme. Die Ersatz-Stimme übernimmt den klassischen Weg, wenn Live nicht geht, und liest
auch getippte Antworten vor. Sie läuft ganz auf diesem PC und nur auf dem Prozessor; die Grafikkarte bleibt beim
lokalen Sprachmodell.

## Wann sie übernimmt

| Fall | Was passiert |
|---|---|
| Gemini-Kontingent erschöpft oder Schlüssel ungültig | Das Plugin `geminilive` schaltet für die Browser-Sitzung um ("Live erneut versuchen"). |
| Kein Internet, Fehler bei Google, Verbindung weg | Der Mikrofon-Knopf bleibt 5 Minuten lokal, Jarvis sagt es und hört zu. Ein Klick auf den Orb versucht es sofort wieder. |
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
4. Jeder fertige Satz geht sofort an `POST /api/stimme`; die lokale Stimme erzeugt ihn. Datum, Uhrzeit, Einheiten und
   einige Namen werden vorher sprechbar geschrieben (`jarvis/kern/sprechtext.py`).

## Gesprächsmodus (Folgefragen ohne Weckwort)

Gilt für den klassischen Weg, wenn das Mikrofon auf „nur auf Knopfdruck“ steht (`web/app/stimme.js`). Hat „Hey Jarvis“
oder ein Klick eine Frage geöffnet, bleibt das Mikrofon zu, solange Jarvis denkt oder spricht. Danach wartet er 0,35 s
(Echo), gibt einen leisen Ton und hört 8 Sekunden lang auf die nächste Frage (`gespraech_folge_sekunden`, 0 = aus;
Ton: `gespraech_ton`). Der Kopf zeigt „Hört zu“. Ein begonnener Satz wird zu Ende gehört.

Das Gespräch endet durch Stille, eine Verabschiedung ohne Frage („Das war's“, „Danke, tschüss“, „Stopp“; sie geht
nicht an die KI), einen Klick auf den Orb oder nach 20 Folgefragen. Solange es läuft, ist das Weckwort aus; während
Jarvis spricht, unterbricht „Hey Jarvis“ wie bisher. Die Raumkamera bleibt bis zum Gesprächsende geliehen. Was in dem
Fenster gesagt wird, auch von anderen oder vom Fernseher, geht wie jede Frage an die gewählte KI.

Log in `daten/logs/weckwort.log`: `folge.offen`, `folge.frage` (nur die Länge), `folge.ende` mit Grund `stille`,
`abschied`, `knopf`, `live`, `mikro` oder `grenze`.

## Liste „Stimme“ im Kopf der Zentrale

Neben der Modellauswahl; schreibt nur Einstellungen und lädt die Seite neu.

| Eintrag | Wirkung |
|---|---|
| Gemini Live (Stimme aus den Einstellungen) | Mikrofon-Knopf startet Live; Begrüßung des Raumwächters in der Gemini-Stimme; übrige Ansagen und Rückfall: Phonon Anton |
| Phonon · Anton / Jette | Mikrofon-Knopf klassisch, alles Vorgelesene mit dieser Stimme; „Hey Jarvis“ öffnet die lokale Spracherkennung |
| Browser | Mikrofon-Knopf klassisch, Stimme des Browsers; „Hey Jarvis“ öffnet die Spracherkennung |

Ein Klick auf den Orb startet weiterhin ein Live-Gespräch (Gemini-Stimme).

Der Raumwächter (Plugin `anwesenheit`) begrüßt mit der gewählten Stimme. Bei Gemini Live öffnet er dafür eine kurze
eigene Verbindung ohne Mikrofon (`JarvisLive.ansage`): Der Begrüßungstext (Name, Wetter, heutige Kosten) geht dann an
Google. Spricht Gemini nicht innerhalb von 8 Sekunden (Kontingent, kein Internet, „Strikt lokal“), liest die lokale
Stimme. Die Browser-Stimme ist nur der Notnagel (`stimme.notnagel` in `daten/logs/weckwort.log`). Während eines
Live-Gesprächs sagt er nichts. Ist die Stimme „aus“, bleibt es in der Zentrale beim Text im Chat.

## Gehirn und Mund

Das im Kopf gewählte **KI-Modell** antwortet immer, geschrieben wie gesprochen. Die **Stimme** liest nur vor. Der Kopf
zeigt das neben dem Status, z. B. „Bonsai 27B denkt · Charon spricht“.

- **Gemini Live als Mund** (Standard): Gemini hört zu (Unterbrechen, Weckwort, Gruß wie bisher) und ruft für jede
  Äußerung das Werkzeug `antwort_holen` auf. Die Frage geht über den Chat-Weg (`JarvisChat.fragen`, `POST /api/chat`
  mit `gesprochen: true`, dann immer 1 bis 3 Sätze) an das gewählte Modell, mit dessen Gedächtnis, Werkzeugen und
  Freigaben; Frage und Antwort stehen im Chat wie getippt. Gemini liest die Antwort vor. Google bietet für Live keinen
  Modus „Text wörtlich sprechen“ und kein erzwungenes Werkzeug (Doku Stand 30.11.2026), das läuft also über die
  Anweisung. Spricht Gemini trotzdem selbst, hört man das nicht: `live-kern.js` verwirft diesen Ton, fragt das
  gewählte Modell mit dem, was Gemini verstanden hat, und lässt die Antwort vorlesen. An Google gehen in diesem Modus
  keine Persönlichkeit, keine Notizen und keine Projektliste, aber der Ton und der Antworttext (zum Vorlesen).
- **Phonon als Mund**: Spracherkennung (Whisper auf diesem PC oder die des Browsers), gewähltes Modell, Phonon.
  „Hey Jarvis“ gibt denselben Ton und öffnet die Spracherkennung für eine Frage; während Jarvis denkt oder vorliest,
  bricht „Hey Jarvis“ das zuerst ab.
- **Gemini denkt selbst** (Einstellung `geminilive_selbst_denken`, seit 01.12.2026 Standard an, in der Stimmwahl
  „Gemini Live · Gespräch“): das echte Gespräch. Gemini hört, denkt und spricht selbst, mit Persönlichkeit,
  Gesprächsanweisung (ausreden lassen, nachfragen, mitdenken), Gedächtnis (Opt-in), dem bisherigen Verlauf des
  Chat-Gesprächs und Jarvis' Werkzeugen. Kurze Befehle (Licht, Timer, Merk dir, Webseite, Videoanruf …) führt Gemini
  über das Werkzeug `befehl` aus: Das sind dieselben Befehle ohne KI wie im Chat. Was gesagt wurde, landet im
  Chat-Gespräch (`/api/plugin/geminilive/verlauf`). Nach einer Antwort bleibt das Gespräch `geminilive_nachhoeren`
  Sekunden offen (Standard 20). Der Kopf zeigt orange „Gemini Live denkt“.
- **Kosten je Gespräch**: Jedes Live-Gespräch steht mit Dauer, Token je Preisklasse und Listenpreis in
  `daten/live_gespraeche.json`; das Kosten-Widget zeigt die letzten 7 Tage (Gespräche, Minuten, € je Minute, je
  Gespräch, Monat hochgerechnet). Im kostenlosen Tarif wird nichts gebucht, die Zeile sagt dann, was es kosten würde.

Messen: `daten/logs/weckwort.log` hat je Antwort `live.mund.frage` (nach_sprache_ms), `live.mund.antwort`
(gehirn_ms), `live.mund.erster-ton` (gesamt_ms ab den letzten erkannten Worten, nach_antwort_ms) und `live.mund.treue`
(Anteil der Antwortwörter, die Gemini wirklich gesagt hat). `live.mund.eigenantwort-verworfen` zählt, wie oft Gemini
trotzdem selbst antworten wollte.

Kontingent: Live verarbeitet weiter dauernd Audio. Laut Google zählt Audio mit 32 Token je Sekunde, solange Gemini
zuhört, auch ohne Antwort; dazu kommt die vorgelesene Antwort als Ausgabe-Audio. Im Gratis-Tarif kostet
`gemini-3.8-live` nichts, Grenzen gelten je Projekt (sichtbar in AI Studio). Neu sind nur die Werkzeug-Ergebnisse als
Text-Eingabe (klein). Das gewählte Modell zählt dafür bei seinem eigenen Anbieter (Bonsai: nichts). Etwas mehr
Ausgabe-Audio entsteht, wenn Gemini eigenmächtig antwortet und der Ton verworfen wird.

## Lokale Stimme: Phonon, sonst Piper

| Einstellung "Stimme" | Chat-Antworten und Ersatz-Stimme |
|---|---|
| Browser (Ersatz-Stimme an) | Phonon, Piper wenn Phonon fehlt |
| Browser, "Ersatz-Stimme statt Browser-Stimme" aus | Stimme des Browsers (Whisper hört weiter zu) |
| Browser (Ersatz-Stimme aus) | Stimme des Browsers |
| Phonon (lokal) | Phonon, Piper wenn Phonon fehlt |
| Piper (lokal) | Piper |
| ElevenLabs | ElevenLabs; fällt es aus, Phonon bzw. Piper |
| aus | stumm |

Scheitert Phonon bei einem Satz (Absturz, Hänger, kaputte Datei), spricht Piper diesen Satz. Scheitern beide, liest
die Browser-Stimme. Phonon spricht nur Deutsch; bei anderer Sprache gilt Piper.

**Phonon** ist das Paket `ptts` (github.com/gradium-ai/xn-ptts, MIT/Apache-2.0) mit dem Modell
`gradium/phonon-40m-de` (**CC BY-NC 4.0: nur privat**), Stimmen "Anton" (männlich, Standard) und "Jette" (weiblich) aus
`gradium/phonon-voices`. `jarvis/kern/phonon.py` startet beim ersten Satz einen Prozess
(`jarvis/kern/phonon_worker.py` mit dem Python der eigenen venv), der das Modell geladen hält, und beendet ihn nach
10 Minuten ohne Satz. Er rechnet mit 4 Prozessor-Kernen, ohne Grafikkarte, öffnet keinen Port, darf nichts
nachladen (`HF_HUB_OFFLINE`) und endet mit Jarvis. Beim Start des Mikrofons wird er vorab geladen. Der Ordner ist
bewusst nicht einstellbar: Keine Einstellung bestimmt, welches Programm startet. "Tempo" wirkt, "Tonhöhe" nicht.

Für andere Teile der Oberfläche: `window.JarvisStimme.sagen(text)` (`web/kern/chat.js`) liest eine Ansage mit der
lokalen Stimme vor, sonst mit der Browser-Stimme. Mit `{ gewaehlt: true }` liest sie Gemini, solange Gemini Live die
gewählte Stimme ist; das nur für Texte, die zu Google dürfen.

### Phonon einrichten

```powershell
uv venv E:\KI-Modelle\stimme\phonon\venv --python 3.12
uv pip install --python E:\KI-Modelle\stimme\phonon\venv\Scripts\python.exe ptts==0.8.0
```

Modell (nur mit eigenem Hugging-Face-Konto, nach Zustimmung zur Lizenz) im Browser laden und nach
`E:\KI-Modelle\stimme\phonon\modell\` legen:

- https://huggingface.co/gradium/phonon-40m-de/resolve/79cfc7b47fcfc0b666657b981eb366415023a862/config.json?download=true
- https://huggingface.co/gradium/phonon-40m-de/resolve/79cfc7b47fcfc0b666657b981eb366415023a862/tokenizer.json?download=true
- https://huggingface.co/gradium/phonon-40m-de/resolve/79cfc7b47fcfc0b666657b981eb366415023a862/model.q8.gguf?download=true

`config.json` und `tokenizer.json` zeigt der Browser als Text an, statt sie zu laden. Sie müssen unverändert
gespeichert werden; die Prüfung unten erkennt Abweichungen.

Stimmen (frei zugänglich) nach `E:\KI-Modelle\stimme\phonon\stimmen\`, umbenannt:

- https://huggingface.co/gradium/phonon-voices/resolve/0ee17205f254b5abc43b266c8a0f215565c352f7/voices/3ZKKapPOvuWFcw9f.safetensors?download=true → `anton.safetensors`
- https://huggingface.co/gradium/phonon-voices/resolve/0ee17205f254b5abc43b266c8a0f215565c352f7/voices/4Mn9VfG2wsLLEzi5.safetensors?download=true → `jette.safetensors`

Prüfen (Dateien, Prüfsummen, Probesätze beider Stimmen, Tempo und Speicher; lädt nichts, läuft neben Jarvis):

```powershell
python werkzeuge\phonon_pruefen.py
```

## Dateien

Erwartet unter `E:\KI-Modelle\stimme\` (anderer Ort: Umgebungsvariable `JARVIS_STIMME_ORDNER` oder die Pfade in den
Einstellungen):

```
whisper\whisper-server.exe  (+ DLLs, whisper.cpp ohne CUDA)
models\ggml-small.bin
piper\piper.exe             (+ DLLs, espeak-ng-data)
piper\de_DE-thorsten-high.onnx  (+ .onnx.json)
phonon\venv\                    (Python mit dem Paket ptts)
phonon\modell\                  config.json, tokenizer.json, model.q8.gguf
phonon\stimmen\                 anton.safetensors, jette.safetensors
```

Leere Pfade (Whisper, Piper) in den Einstellungen werden beim Start aus diesem Ordner vorbelegt.

## Einstellungen (Stimme & Mikrofon)

- **Stimme** (Anbieter) und **Lokale Stimme (Phonon)**: Anton oder Jette.
- **Ersatz-Stimme (offline)**: an/aus. Aus: Spracherkennung und Stimme des Browsers wie früher.
- **Ersatz-Stimme jetzt testen**: danach Seite neu laden. Bei Mikrofon "immer" hört Jarvis sofort zu.
- **Spracherkennung der Ersatz-Stimme**: Whisper (lokal) oder Browser (online).
- **Whisper-Programm / -Modell**, **Piper-Programm / -Stimme**, **Eigene Wörter**, **Whisper beenden nach**.
- Knopf **Ersatz-Stimme prüfen**: die lokale Stimme spricht einen Satz, Whisper schreibt ihn mit (ohne Mikrofon).
  Die Meldung nennt, ob Phonon oder Piper gesprochen hat und warum Phonon fehlt.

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

Phonon (`phonon-40m-de`, q8, 4 Fäden, 30.11.2026, `werkzeuge\phonon_pruefen.py`):

| | Wert |
|---|---|
| Satz bis etwa 4 s Ton | fertig nach 0,23 bis 0,46 s |
| Satz mit 5,4 bis 5,8 s Ton | fertig nach 0,57 bis 0,59 s |
| Start mit erstem Wort (nach Ruhezeit) | 0,66 s |
| Arbeitsspeicher, solange der Prozess läuft | 285 MB |
| Zum Vergleich: ein neuer Prozess je Satz (englisches Modell, 4,4 s Ton) | 0,8 bis 1,0 s |

"Erster Ton unter 0,5 s" gilt also für kurze und mittlere Sätze; Jarvis spielt einen Satz erst ab, wenn er ganz
erzeugt ist. Whisper small schrieb die Probesätze beider Stimmen richtig mit (bis auf "Ralph"/"Ralf"). "Tempo" wirkt
nur begrenzt: 0,75 macht etwa 17 % langsamer, 1,5 etwa 23 % schneller, weiter außen ändert sich kaum etwas.

Vergleich: `ggml-large-v3-turbo` verstand verrauschte Sätze besser, braucht auf dem Prozessor aber 6 s je Satz und
1,7 GB. Parakeet ließ sich nicht vergleichen: Das Programm läuft auf dem Prozessor, ein Modell
(`ggml-parakeet-tdt-0.6b-v3.bin`) liegt nicht auf dem PC.
