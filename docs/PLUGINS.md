# Updates und Plugins

*Project FreeJarvis · © Max Kröner*

Project FreeJarvis 3 ist die feste Grundlage. Neue Funktionen, Oberflächen und Grafiken kommen als **Plugins** dazu,
Fehlerbehebungen als **Update**. Beides lässt deine Daten und deine Plugins in Ruhe.

## Was bleibt bei einem Update erhalten?

| Ordner | Inhalt | Bei einem Update |
| --- | --- | --- |
| `daten/` | Einstellungen, Schlüssel, Gedächtnis, Gespräche, Bots, Geräte, Zertifikate, Arbeitsordner der Missionen | bleibt unverändert |
| `plugins/` | deine Plugins | bleibt unverändert |
| `sicherung/` | Sicherungen des alten Programmstands (eine .zip je Update) | kommt eine Sicherung dazu |
| alles andere | das Programm selbst | wird ersetzt |

## Update einspielen

1. Neues Paket herunterladen (`FreeJarvis-x.y.z.zip`), **nicht** entpacken.
2. **Einstellungen → Updates & Plugins → Update einspielen**, Paket wählen.
3. Jarvis prüft jede Datei gegen die Prüfsummen im Paket und zeigt die SHA-256 des Pakets. Vergleiche sie mit der
   veröffentlichten (Datei `.sha256` neben dem Paket).
4. **Update installieren**, dann **Jetzt neu starten**.

Ohne Oberfläche: `python -m jarvis --update FreeJarvis-x.y.z.zip`.
Zurück zum alten Stand: Die Sicherung aus `sicherung/` entpacken und ihre Dateien über die Programmdateien kopieren.
Docker: neues Paket entpacken, dann `docker compose build && docker compose up -d` (Daten und Plugins liegen in Volumes).

## Plugin installieren

- **Mit der Oberfläche:** Einstellungen → Updates & Plugins → Plugin-.zip wählen.
- **Von Hand:** den Plugin-Ordner nach `plugins/` kopieren, z. B. `plugins/polarlicht/`.

Danach ist das Plugin **aus**. Prüfe Herkunft und Beschreibung, dann **Einschalten** und **Jetzt neu starten**.

### Sicherheit

Ein Plugin ist ein Programm. Ein Plugin mit `modul.py` hat dieselben Rechte wie Jarvis. Jarvis schützt dich so:

- Neue Plugins sind aus, Einschalten nur am PC (nie vom Handy) und nur mit Bestätigung.
- Beim Einschalten wird eine Prüfsumme über alle Dateien gespeichert. Ändert sich danach eine Datei, ist das Plugin
  wieder aus, bis du erneut bestätigst.
- Beim Installieren aus einer .zip werden Pfade, Größe (25 MB gepackt, 100 MB entpackt), Anzahl (500) und Dateiarten
  geprüft. Programme und Systemskripte (.exe, .dll, .bat, .ps1, .sh …) werden abgelehnt. Erlaubt sind auch Modelle,
  die im Browser laufen (.wasm, .onnx; Beispiel: das Weckwort von `geminilive`).
- Ein fehlerhaftes Plugin wird beim Start übersprungen und unter Updates & Plugins gemeldet. Jarvis läuft weiter.

**Installiere nur Plugins aus einer Quelle, der du vertraust.**

## Eigenes Plugin bauen

Vollständiges Beispiel: `docs/plugin-beispiel/polarlicht/`. Zum Ausprobieren den Ordner nach `plugins/` kopieren.

```
plugins/<id>/
  plugin.json        Pflicht
  modul.py           optional: Server-Funktionen (Routen, Einstellungen)
  oberflaeche.js     optional: neue Oberfläche für die Zentrale
  vorschau.jpg       optional: Vorschaubild für die Galerie (480 × 270)
  web/               optional: eigene Seiten, Skripte, Bilder (unter /plugins/<id>/web/…)
```

### plugin.json

```json
{
  "id": "polarlicht",
  "name": "Polarlicht",
  "version": "1.0.0",
  "autor": "Dein Name",
  "beschreibung": "Was das Plugin tut, in einem Satz.",
  "mindest_version": "3.0.0",
  "oberflaeche": {"name": "Polarlicht", "beschreibung": "…", "farben": ["#020712", "#3dffb0", "#c9fff0"]},
  "seite": "index.html",
  "zentrale": ["zentrale.js"]
}
```

- `zentrale` (optional): Skripte aus `web/`, die die Zentrale nachlädt, solange das Plugin aktiv ist (höchstens 10,
  in dieser Reihenfolge; Namen aus Buchstaben, Ziffern, `_` und `-`). Sie laufen nach dem Laden der Seite, also nicht
  auf `DOMContentLoaded` warten.
- `id`: Kleinbuchstaben, Ziffern und `_`, 2 bis 31 Zeichen. **Der Ordner muss genauso heißen.**
- `mindest_version`: Ältere Jarvis-Versionen lehnen das Plugin dann mit klarer Meldung ab.
- `oberflaeche`: nur, wenn `oberflaeche.js` dabei ist. In der Galerie heißt sie dann `p_<id>`.
- `seite`: Startseite in `web/`. Unter Updates & Plugins erscheint dann „Öffnen“.

### Gekoppelte Geräte (Handy)

Ohne Angabe braucht jede POST-Route eines Plugins auf dem Handy das Recht „Einstellungen ändern“. Mit diesen
optionalen Feldern meldet ein Plugin an, was weniger oder etwas anderes verlangt:

```json
{
  "geraet_nutzung": ["/api/plugin/meins/start"],
  "geraet_pc": ["/api/plugin/meins/programm_starten"],
  "geraet_ohne_pc": {"meins_programm": ""}
}
```

- `geraet_nutzung`: normale Nutzung, jedes gekoppelte Gerät darf diese POST-Routen aufrufen. Gilt nur, solange das
  Plugin aktiv ist.
- `geraet_pc`: braucht das Geräte-Recht „PC-Steuerung“ (alles, was am PC etwas startet, beendet oder ändert).
- `geraet_ohne_pc`: eigene Einstellungen, die während Anfragen eines Geräts ohne PC-Recht ausgeschaltet sind
  (`false` oder `""`), z. B. damit ein Werkzeug des Plugins dann nicht verfügbar ist. Die Einstellungsseite sieht
  weiter die echten Werte. Hintergrund-Aufgaben sind nicht betroffen.
- Routen müssen unter `/api/plugin/<id>/` liegen, Einstellungen mit `<id>_` beginnen. Sonst wird das Plugin abgelehnt.
- Streamt eine Route Werkzeug-Aufrufe und merkt sich Einstellungen über mehrere Anfragen, gelten die Rechte des
  Geräts zum Zeitpunkt des Merkens. Das Plugin muss eine solche Sitzung an `a.geraet` binden.

### modul.py

Wie die eingebauten Module (`jarvis/module/_vorlage.py`):

```python
from jarvis.kern.einstellungen import Option

NAME = "polarlicht"
TITEL = "Polarlicht"
OPTIONEN = [Option("polarlicht_gruss", "text", "Hallo!", "polarlicht", "Gruß", max_laenge=120)]

def einrichten(app):
    app.route("GET", "/api/plugin/polarlicht/gruss", lambda a: {"ok": True, "gruss": app.einstellungen.wert("polarlicht_gruss")})
```

Regeln:
- Routen beginnen mit `/api/plugin/<id>/`.
- Einstellungen bekommen einen eigenen Namensanfang (`<id>_…`). Gibt es einen Namen schon, wird die Einstellung
  übersprungen.
- Ins Internet nur über `jarvis.kern.netz`. Dann gelten der Schutz vor Umleitungen und „Strikt lokal“ auch für dein
  Plugin.
- Persönliches gehört nach `app.daten` (Ordner `daten/`), nie in den Plugin-Ordner.
- Dienste anderer Module stehen in `app.dienste`, z. B. `app.dienste["kosten"]` oder `app.dienste["bots"]`.

### oberflaeche.js

Eine Oberfläche ist nur ein Zeichenskript und spricht ausschließlich mit dem Adapter `window.JarvisBuehne`. Vorlagen:
`web/themen/*.js`, z. B. `galaxie.js`, oder das Beispiel-Plugin.

```js
const J = window.JarvisBuehne;
J.registerTheme({
  maus: "abstossen",                    // oder "anziehen", "wirbel", "aus"
  resize(w, h) { J.orbit = { x: w / 2, y: h * 0.47, r: 160 }; },   // Mitte für die kreisenden Bots
  draw(ctx, w, h, S) { /* S.level, S.think, S.listen, S.speak, S.mic, S.pulse, S.t, S.dt */ }
});
```

`J.glowAt(ctx, J.sprite(r, g, b), x, y, groesse, alpha)` zeichnet ein Leuchtteilchen, das auf Maus und Klick-Wellen
reagiert.

### Seiten in web/

Es gelten dieselben Regeln wie für Jarvis: keine Inline-Skripte (die Sicherheitsrichtlinie der Seite verbietet sie),
Text nur per `textContent`. `window.Jarvis.api(pfad, daten)` spricht mit dem Server.

### Als .zip weitergeben

Den Plugin-Ordner packen, sodass `plugin.json` oben in der .zip oder in genau einem Ordner liegt. Gib die SHA-256 der
.zip mit an, damit andere prüfen können, dass sie unverändert ist. Lizenz: Plugins für Project FreeJarvis dürfen nicht
kommerziell vertrieben werden (siehe LICENSE).
