# Leitstand-MCP

Kleines, eigenständiges Paket, mit dem Coding-Werkzeuge auf deinem PC an einen **Leitstand** melden, was sie tun:
Start, Zwischenstand, Prüfungen (Tests, Review, Build …), Entscheidungen für dich, nächste Schritte, „wartet auf dich“
und Ende. Der Leitstand zeigt das nur an. **Er schickt den Werkzeugen nie etwas zurück.**

- `leitstand_mcp.py`: MCP-Server (stdio) mit sieben Werkzeugen für das Modell
- `leitstand_melden.py`: Versand, Puffer und Kommandozeile für Hooks (`hook`, `codex`, `melde`, `einrichten`, `test`)
- `beispiele/`: fertige Konfigurationen je Werkzeug zum Abschreiben

Nur Python 3.8+ mit der Standardbibliothek, keine weiteren Pakete. Lizenz: MIT (`LICENSE`), © 2026 Ralph Breuer.
Das Paket ist kein Teil von Project FreeJarvis und hängt nicht davon ab; Empfänger ist heute das Jarvis-Plugin
„Leitstand“, später z. B. auch Claude OS (siehe „Protokoll“).

## 1. Schlüssel holen und speichern (einmal je Werkzeug)

1. Jarvis → **Einstellungen → Leitstand → Werkzeuge verbinden** → Werkzeug wählen → **Schlüssel erzeugen**.
   Der Schlüssel wird nur dieses eine Mal angezeigt.
2. Im Terminal speichern (fragt nach dem Schlüssel, zeigt ihn nicht an):

   ```powershell
   python "E:\Claude Code\Eigene Projekte\FreeJarvisV3Ultra\werkzeuge\leitstand-mcp\leitstand_melden.py" einrichten claude-code
   ```

   Er landet in `%APPDATA%\leitstand-mcp\konfig.json`, **nie in einem Projekt**. Darum steht in den Beispielen kein
   Schlüssel; die Konfigurationen dürfen in Git. (Notfalls geht auch die Umgebungsvariable `LEITSTAND_TOKEN`.)
3. Prüfen: `python …\leitstand_melden.py test --werkzeug claude-code` → `ok`. Der Leitstand bestätigt die
   Testmeldung nur, angezeigt oder gespeichert wird nichts.

Namen: `claude-code`, `claude-desktop`, `codex`, `opencode`, `antigravity`, `gemini-cli` (eigene gehen auch).

## 2. Einbinden je Werkzeug

Pfade in `beispiele/` zeigen auf diesen Ordner. Hooks melden verlässlich „läuft / wartet / fertig“, auch wenn das
Modell selbst nichts meldet. Der MCP-Server liefert den Inhalt (Aufgabe, Prüfungen, Entscheidungen, nächste Schritte).
Unter Claude Code melden MCP-Server und Hooks dieselbe Session-ID (`CLAUDE_CODE_SESSION_ID`), daher wird daraus eine
Session. Der Jarvis-Leitstand findet Claude-Code-Sessions außerdem ohne Meldung in `~/.claude/projects`. Dort liest er
nur Ordner, Zeit und Titel, nie Inhalte.

| Werkzeug | MCP | Automatischer Puls (Hooks) |
|---|---|---|
| Claude Code | `.mcp.json` im Projekt (`beispiele/claude-code/.mcp.json`) | `.claude/settings.local.json` (`beispiele/claude-code/.claude/`): SessionStart, UserPromptSubmit, Notification, Stop, SessionEnd |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` (`beispiele/claude-desktop/`), App danach ganz neu starten | keine Hooks |
| Codex CLI | `~/.codex/config.toml`, Tabelle `[mcp_servers.leitstand]` (`beispiele/codex/config.toml`) | `notify` (nur „Runde fertig“) oder die neuen Codex-Hooks (SessionStart, UserPromptSubmit, PermissionRequest, Stop, SessionEnd), danach in Codex `/hooks` als vertrauenswürdig markieren |
| OpenCode | `opencode.json` → `mcp` (`beispiele/opencode/`) | Plugin `.opencode/plugins/leitstand.js`: session.created / session.idle / permission.asked / session.deleted |
| Gemini CLI | `~/.gemini/settings.json` oder `.gemini/settings.json` → `mcpServers` | `hooks` in derselben Datei: SessionStart, BeforeAgent, AfterAgent, Notification, SessionEnd |
| Antigravity | `~/.gemini/config/mcp_config.json` oder `<workspace>/.agents/mcp_config.json` | `.agents/hooks.json` oder `~/.gemini/config/hooks.json`: SessionStart, Stop (kein Ende-/Warte-Ereignis vorhanden) |

Hinweise aus den offiziellen Dokus (Stand 01.12.2026):
- **Claude Code:** Server aus `.mcp.json` musst du beim ersten interaktiven Start bestätigen. Hooks laufen unter
  Windows in Git Bash, sonst in PowerShell; `SessionEnd` hat nur ca. 1,5 s (darum `timeout: 5`).
  Der Hook liest nie den Prompt-Text oder das Transkript, er meldet nur den Zustand.
  Doku: https://code.claude.com/docs/en/mcp · https://code.claude.com/docs/en/hooks
- **Codex:** `notify` bekommt das Ereignis als JSON-Argument, nur `agent-turn-complete`. Für „wartet auf Freigabe“
  braucht es den Hook `PermissionRequest`. Projekt-Konfigurationen gelten nur in vertrauenswürdigen Projekten.
  Doku: https://learn.chatgpt.com/docs/extend/mcp · https://learn.chatgpt.com/docs/config-file/config-advanced ·
  https://learn.chatgpt.com/docs/hooks
- **OpenCode:** Es gibt eine V1- und eine V2-Doku mit verschiedenen Formaten. Das Beispiel nutzt V1
  (`"mcp": {"leitstand": …}`, Plugin `async ({ $, directory }) => …`). In V2 heißt es `"mcp": {"servers": {…}}` und
  `Plugin.define({ … })`. Erst `opencode --version` prüfen. Doku: https://opencode.ai/docs/mcp-servers ·
  https://opencode.ai/docs/plugins
- **Gemini CLI** wurde laut eigener Doku im Juni 2026 durch die Antigravity CLI abgelöst; das Beispiel ist für
  bestehende Installationen. Doku: https://geminicli.com/docs/tools/mcp-server/ · https://geminicli.com/docs/hooks/
- **Antigravity:** Doku nennt keinen Windows-Pfad; auf einem Windows-PC geprüft: `%USERPROFILE%\.gemini\config\`
  (`mcp_config.json`, `hooks.json`). In der App zeigt
  „Copy Config File Path“ (MCP Servers) den richtigen Pfad. Doku: https://antigravity.google/docs/mcp ·
  https://antigravity.google/docs/hooks

## 3. Was das Modell meldet (MCP-Werkzeuge)

| Werkzeug | Felder |
|---|---|
| `melde_start` | `aufgabe` (Pflicht), `projekt`, `werkzeug` (z. B. „Claude Code (Opus)“) |
| `melde_fortschritt` | `text` |
| `melde_pruefung` | `art` (Tests, Review, Build, Lint, Typen …), `ergebnis` (bestanden / fehlgeschlagen / hinweise), `details` |
| `melde_entscheidung` | `frage`, `optionen` (bis 6) |
| `melde_naechster_schritt` | `text` |
| `melde_wartet` | `grund` |
| `melde_ende` | `zusammenfassung`, `status` (fertig / fehler) |

Der Server sagt dem Modell beim Start (MCP `instructions`), wann es was meldet und dass **nie Code, Dateiinhalte,
Schlüssel oder persönliche Daten** in eine Meldung gehören. Wer es verlässlicher will, schreibt eine Zeile in die
CLAUDE.md / AGENTS.md des Projekts: „Melde dem Leitstand Start, Prüfungen, Entscheidungen und Ende.“
Projekt ist ohne Angabe der Ordnername (`LEITSTAND_PROJEKT` überschreibt das).

## 4. Wenn der Leitstand aus ist

Kommt keine Verbindung zustande (oder antwortet der Leitstand mit 429/5xx), wird die Meldung in
`%APPDATA%\leitstand-mcp\puffer.jsonl` gepuffert (ohne Schlüssel, höchstens 1000 Meldungen, höchstens 3 Tage) und mit
der nächsten erfolgreichen Meldung desselben Werkzeugs nachgereicht. Der Leitstand zeigt sie als „nachgereicht“; ein
älterer Stand überschreibt nie einen neueren. Hooks blockieren das Werkzeug nie (immer Exit-Code 0, 2 s Zeitlimit).

## 5. Sicherheit

- Ziel ist nur `http://127.0.0.1`, `localhost` oder `[::1]`; jede andere Adresse lehnt das Paket ab. Kein Proxy.
- Ein Schlüssel je Werkzeug; der Leitstand speichert nur seinen SHA-256 und nimmt Meldungen nur von diesem PC an.
- Schlüssel stehen nie in Projektdateien, Logs, Puffer oder Kommandozeilen.
- Gesendet werden nur kurze Meldetexte (gekürzt, ohne Steuerzeichen). Der Empfänger behandelt sie als fremden Text.

## 6. Protokoll (für andere Empfänger, z. B. Claude OS)

```
POST <LEITSTAND_URL>            Standard: http://127.0.0.1:5050/api/plugin/leitstand/meldung
Authorization: Bearer <schlüssel>
Content-Type: application/json
X-Jarvis: 1   X-Leitstand: 1

{"v": 1, "id": "<uuid hex>", "zeit": <unix sekunden>, "art": "<art>", "werkzeug": "claude-code",
 "sitzung": "<id>", "projekt": "<name>", "ort": "<ordner>", "quelle": "mcp|hook|cli", "daten": {…}}
```

Arten und `daten`: `start` {aufgabe, werkzeug}, `fortschritt` {text}, `pruefung` {art, ergebnis, details},
`entscheidung` {frage, optionen}, `naechster_schritt` {text}, `wartet` {grund}, `ende` {zusammenfassung, status}
und aus Hooks `weiter` (du hast geantwortet), `runde` (Antwort fertig), `schluss` {grund} (Sitzung zu).
`test` (Befehl `test`) prüft nur Schlüssel und Weg: Antwort `{"ok": true, "test": true}`, nichts wird gespeichert.
Antworten: 2xx angenommen · 401 Schlüssel falsch · 400/413 ungültig (wird verworfen) · 429/5xx/keine Verbindung →
Puffer. `id` macht doppelt gesendete Meldungen erkennbar.
