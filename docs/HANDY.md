# Jarvis auf dem Handy

Jarvis läuft auf deinem PC. Das Handy ist nur eine weitere Oberfläche: Chat, Stimme und Kamera-Foto, alles über
den PC. Nichts liegt in einer fremden Cloud.

Standard ist **„Nur dieser PC“**. Für das Handy schaltest du einmal den Heimnetz-Modus ein und koppelst das Gerät.

## 1. Heimnetz-Modus einschalten (am PC)

1. Jarvis öffnen (`http://localhost:5050`) → **Einstellungen → Netz** → Erreichbarkeit: **heimnetz** → Speichern.
2. Jarvis neu starten. Im schwarzen Fenster steht jetzt zusätzlich die Heimnetz-Adresse, etwa
   `https://192.168.178.25:5443/`.
3. Windows fragt beim ersten Mal, ob Python im Netzwerk erreichbar sein darf: **nur „Private Netzwerke“** erlauben.

Beim ersten Start im Heimnetz-Modus legt Jarvis eigene Zertifikate an (eine Sekunde, im Ordner `daten/tls/`).

## 2. Handy koppeln

1. Am PC: **Einstellungen → Geräte (Handy)**.
   - Namen eingeben.
   - Rechte wählen: **PC-Steuerung**, **Home Assistant**, **Einstellungen ändern**. Alle sind standardmäßig aus.
   - **Code erzeugen** klicken.
2. Am Handy (im selben WLAN): den **QR-Code scannen**. Oder die angezeigte Adresse öffnen und den Code eintippen.
3. Der Browser warnt beim ersten Mal vor dem Zertifikat. Das ist bei einem eigenen Zertifikat normal. Mit
   „Erweitert → Trotzdem fortfahren“ kommst du weiter. Wie die Warnung dauerhaft verschwindet, steht in Schritt 3.
4. Auf **Koppeln** tippen. Fertig. Der Code gilt 5 Minuten und nur einmal.

Ein Gerät verloren? Am PC unter **Geräte → Entfernen**. Es kommt sofort nicht mehr herein.

## 3. Warnung loswerden und als App installieren

Damit dein Handy Jarvis ohne Warnung vertraut, installierst du einmal das Zertifikat der Jarvis-CA. Erst dann
lässt sich Jarvis auch als App auf den Startbildschirm legen (PWA).

1. Auf der Kopplungsseite: **„Zertifikat herunterladen“**.
2. Den **Fingerabdruck** vergleichen, den der PC unter Geräte anzeigt.
3. Installieren:
   - **Android:** Einstellungen → Sicherheit → Verschlüsselung & Anmeldedaten → Zertifikat installieren →
     CA-Zertifikat. Die Menünamen weichen je nach Hersteller etwas ab.
   - **iPhone/iPad:** Die Datei öffnen, dann Einstellungen → „Profil geladen“ → Installieren. Danach unter
     Allgemein → Info → Zertifikatsvertrauenseinstellungen die „FreeJarvis Heimnetz-CA“ einschalten.
4. Jarvis im Browser öffnen:
   - **Android (Chrome):** Menü → „App installieren“ bzw. „Zum Startbildschirm hinzufügen“.
   - **iPhone (Safari):** Teilen → „Zum Home-Bildschirm“.

Die App speichert nichts von deinen Gesprächen. Ist der PC aus, zeigt sie nur eine Hinweisseite.

## 4. Unterwegs: Tailscale (statt Portfreigabe)

**Richte nie eine Portfreigabe im Router ein.** Jarvis weist Internet-Adressen ohnehin ab. Für unterwegs ist ein
privates Netz der richtige Weg, z. B. [Tailscale](https://tailscale.com):

1. Tailscale auf PC und Handy installieren und mit demselben Konto anmelden.
2. Die Tailscale-Adresse des PCs ablesen (beginnt mit `100.`). Wenn Jarvis sie nicht selbst unter Geräte anzeigt:
   **Einstellungen → Netz → Eigene Namen**, die Adresse eintragen, speichern, Jarvis neu starten.
3. Das Handy einmal über diese Adresse koppeln (Code wie oben, Adresse im Feld „Adresse“ wählen).
4. Nutze **nicht** „Tailscale Funnel“: Das veröffentlicht Jarvis im Internet.
5. Nutze auch nicht „Tailscale Serve“: Dabei sähe Jarvis alle Anfragen als vom PC selbst kommend.

Ein Gerät ist immer an die Adresse gebunden, über die es gekoppelt wurde. Für WLAN zu Hause und Tailscale
unterwegs koppelst du das Handy also zweimal: einmal je Adresse.

## Plugins auf dem Handy (z. B. Gemini Live)

1. Am PC: **Einstellungen → Updates & Plugins** → Plugin **Einschalten** → **Jetzt neu starten**.
2. Für Gemini Live: Gemini-Schlüssel unter **Einstellungen → KI** eintragen, „Strikt lokal“ aus.
3. Am Handy (gekoppelt, Zertifikat der Jarvis-CA installiert) diese Adresse öffnen und als Lesezeichen speichern:
   `https://<Adresse des PCs>:5443/plugins/geminilive/web/index.html`. Unterwegs mit der `100.`-Adresse.
4. **Gespräch starten** und Mikrofon (bei Bedarf Kamera) erlauben.

Das Recht **Einstellungen ändern** braucht das Handy dafür nicht.

| Auf dem Handy | Ohne Rechte | Mit „PC-Steuerung“ |
| --- | --- | --- |
| Gemini Live sprechen, Werkzeuge ohne PC | ja | ja |
| PC-Aktionen im Gespräch | nein | ja, mit denselben Freigaben wie am PC |
| Freigaben anklicken | nein | ja |
| Lokale KI laden oder Grafikkarte freigeben (KI-Schalter) | nein | ja |
| Raumwächter lädt die lokale KI | nein | ja |

Die Werkzeuge von **Claude Code & Projekte** (Projektstände lesen, Claude Code fragen) gehen auch ohne PC-Recht.
Ist der **Raumwächter** eingeschaltet, startet er auf der Gemini-Live-Seite auch die Kamera des Handys.

## 5. Jarvis dauerhaft laufen lassen

| System | Wie |
| --- | --- |
| Windows | `dienst\windows-autostart.ps1` mit Rechtsklick → „Mit PowerShell ausführen“. Startet Jarvis bei jeder Anmeldung unsichtbar im Hintergrund. |
| Linux, Raspberry Pi | `dienst/freejarvis.service` (Anleitung steht in der Datei). Ohne Bildschirm koppelst du über einen SSH-Tunnel. |
| Docker (Linux) | `docker compose up -d`. Deine Daten liegen in `./daten`. |

## Häufige Fragen

- **„Unbekannte Adresse“:** Hat der PC eine neue IP-Adresse bekommen? Jarvis neu starten. Das Zertifikat wird dann
  automatisch erneuert, die CA bleibt.
- **Mikrofon geht am Handy nicht:** Browser erlauben das Mikrofon nur über HTTPS. Öffne die `https://`-Adresse, nicht
  `http://`.
- **„Zu viele falsche Codes“:** 5 Minuten warten, dann am PC einen neuen Code erzeugen.
- **Was darf ein Handy ohne Rechte?** Chatten, sprechen, Fotos zeigen, Missionen und Workflows starten. PC-Aktionen
  und Home Assistant sind für dieses Gerät dann aus.

## Kopplung nach dem Schließen weg?

Die Kopplung gilt 400 Tage. Solange das Zertifikat der Jarvis-CA nicht installiert ist, behandelt der Browser die Seite als unsicher und kann das Kopplungs-Cookie beim Schließen verwerfen. Dann einfach das Zertifikat installieren (Kopplungsseite → „Zertifikat herunterladen“) und einmal neu koppeln. Danach bleibt das Gerät gekoppelt.
