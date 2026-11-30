# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul ki: Einstellungen der KI-Anbieter, Modellliste, Verbindungstest."""
import re

from jarvis.ki import anbieter, tempo
from jarvis.kern.einstellungen import Option

NAME = "ki"
TITEL = "KI & Modelle"
G = "ki"
OPTIONEN = [
    Option("anbieter", "wahl", "ollama", G, "Anbieter", "Ollama läuft lokal und kostenlos. ChatGPT, Gemini und Claude "
           "laufen in der Cloud, brauchen einen Schlüssel und kosten je nach Verbrauch.", wahl=list(anbieter.ANBIETER),
           namen=anbieter.NAMEN),
    Option("modell", "text", "", G, "Modell", "Leer = automatisch das erste verfügbare.", max_laenge=120),
    Option("ollama_url", "url", "http://localhost:11434", G, "Ollama-Adresse",
           "Auch ein anderer PC im Heimnetz geht, z. B. http://192.168.1.50:11434. Das zählt als lokal."),
    Option("ollama_halten", "wahl", "30m", G, "Modell geladen halten",
           "Wie lange Ollama das Modell nach einer Antwort im Speicher behält. Länger = schnellere nächste Antwort, "
           "belegt aber Grafik- bzw. Arbeitsspeicher.", wahl=["5m", "30m", "2h", "-1"], namen={"5m": "5 Minuten", "30m": "30 Minuten", "2h": "2 Stunden", "-1": "immer"}),
    Option("vorwaermen", "bool", True, G, "Modell vorwärmen",
           "Lädt das Ollama-Modell vorab: beim Start, beim Öffnen der Zentrale und nach einem Modellwechsel. "
           "Gemessen: erstes Wort nach 0,1 statt 5 Sekunden."),
    Option("claude_key", "text", "", G, "Claude-Schlüssel", "Von console.anthropic.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("openai_url", "url", "https://api.openai.com/v1", G, "ChatGPT: Adresse",
           "Für ChatGPT so lassen. Andere OpenAI-kompatible Dienste gehen auch, z. B. https://api.groq.com/openai/v1 "
           "oder LM Studio http://localhost:1234/v1"),
    Option("openai_key", "text", "", G, "ChatGPT: Schlüssel", "Von platform.openai.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("gemini_key", "text", "", G, "Gemini: Schlüssel", "Von aistudio.google.com. Bleibt auf diesem PC.",
           geheim=True, max_laenge=300),
    Option("openrouter_key", "text", "", G, "OpenRouter: Schlüssel",
           "Von openrouter.ai/keys. Ein Schlüssel für hunderte Modelle, Abrechnung über dein OpenRouter-Guthaben. "
           "Bleibt auf diesem PC.", geheim=True, max_laenge=300),
    Option("openrouter_favoriten", "text", "", G, "OpenRouter: Favoriten",
           "Nur diese Modelle in der Auswahl zeigen, eines pro Zeile, z. B. google/gemini-2.5-flash. Leer = alle.",
           max_laenge=3000),
    Option("antwortlaenge", "wahl", "kurz", G, "Antwortlänge", wahl=["kurz", "normal", "ausfuehrlich"], namen={"kurz": "kurz", "normal": "normal", "ausfuehrlich": "ausführlich"}),
    Option("denken", "wahl", "auto", G, "Nachdenken (lokale KI)",
           "Gilt nur für lokale OpenAI-kompatible Server (z. B. llama.cpp). Ohne Nachdenken kommt die Antwort viel "
           "schneller, mit Nachdenken stimmt sie öfter. Automatisch: nachdenken bei Zahlen, Geld, Code, "
           "Entscheidungen und Plänen sowie bei Missionen.",
           wahl=["auto", "aus", "nur_missionen", "immer"],
           namen={"auto": "automatisch", "aus": "nie", "nur_missionen": "nur bei Missionen", "immer": "immer"}),
    Option("denken_budget", "int", anbieter.DENK_BUDGET, G, "Denk-Budget im Chat (Token)",
           "So lange darf die lokale KI höchstens nachdenken, bevor sie antworten muss (llama.cpp). Kommt keine "
           "Antwort, fragt Jarvis ohne Nachdenken neu. Gilt nicht für Missionen. 0 = ohne Grenze.",
           minimum=0, maximum=32000),
    Option("denken_cloud", "bool", False, G, "Rechnungen und Entscheidungen an Cloud-KI",
           "Nur bei „automatisch“ mit lokaler KI: Was sonst Nachdenken auslösen würde, beantwortet das Cloud-Modell "
           "unten. Die Nachricht geht dann ins Internet und kostet je nach Modell Geld. Private Nachrichten, Gespräche "
           "mit privaten Angaben, PC-Befehle und „Strikt lokal“ bleiben lokal, bei erreichtem Kostenlimit auch. Die "
           "Cloud-KI sieht den lokalen Verlauf nicht."),
    Option("denken_cloud_anbieter", "wahl", "openrouter", G, "Cloud-KI dafür: Anbieter",
           "Braucht den passenden Schlüssel oben.", wahl=["openrouter", "gemini", "claude"],
           namen={k: anbieter.NAMEN[k] for k in ("openrouter", "gemini", "claude")}),
    Option("denken_cloud_modell", "text", "", G, "Cloud-KI dafür: Modell",
           "Ein günstiges Modell, z. B. google/gemini-2.5-flash bei OpenRouter. Leer = bleibt lokal.", max_laenge=120),
    Option("sparmodus", "bool", True, G, "Sparmodus", "Kürzerer Verlauf, knappes Gedächtnis: weniger Token."),
    Option("verlauf_zusammenfassen", "bool", True, G, "Lange Gespräche zusammenfassen",
           "Ältere Nachrichten fasst die gewählte KI kurz zusammen, damit Jarvis den Faden behält. Läuft nach der "
           "Antwort im Hintergrund. Bei Cloud-KI kostet das ab und zu eine kleine zusätzliche Anfrage."),
    Option("prompt_cache", "bool", True, G, "Zwischenspeicher (Claude)",
           "Feste Anweisungen und bisheriger Verlauf kosten ab der zweiten Frage nur noch einen Bruchteil."),
    Option("persona", "text", "", G, "Persönlichkeit", "Eigene Anweisungen zum Charakter von Jarvis.", max_laenge=2000),
    Option("persona_profile", "objekte", [], "persona", "Persönlichkeits-Profile",
           "Mehrere Charaktere zum Umschalten, z. B. „Sachlich“, „Locker“, „Streamer“. Im Chat: „Persönlichkeit: Name“.",
           max_eintraege=20, felder=[
               Option("name", "text", "", titel="Name", max_laenge=40),
               Option("assistent", "text", "", titel="Name des Assistenten (leer = wie eingestellt)", max_laenge=40),
               Option("text", "text", "", titel="Charakter und Regeln", max_laenge=3000),
           ]),
    Option("persona_aktiv", "text", "", "persona", "Aktives Profil", "Leer = kein Profil, nur „Persönlichkeit“.", max_laenge=40),
    Option("lokal_modell", "text", "", "datenschutz", "Lokales Modell für Privates",
           "Ollama-Modell, das private Nachrichten bekommt. Leer = erstes verfügbares.", max_laenge=120),
    Option("privat_woerter", "text", "", "datenschutz", "Eigene private Stichwörter",
           "Mit Komma getrennt. Nachrichten mit diesen Wörtern bleiben lokal.", max_laenge=1000),
]


def einrichten(app):
    def modelle(a):
        s = app.einstellungen.alle()
        if a.query.get("neu") == "1":
            anbieter.cache_leeren()
        liste = anbieter.alle_modelle(s)
        orte = {k: ("cloud" if anbieter.ist_cloud(s, k) else "lokal") for k in anbieter.ANBIETER}
        return {"ok": True, "anbieter": s["anbieter"], "modell": s["modell"], "liste": liste, "orte": orte}

    def testen(a):
        s = app.einstellungen.alle()
        k = a.daten.get("anbieter")
        if k not in anbieter.ANBIETER:
            return 400, {"ok": False, "fehler": "Unbekannter Anbieter."}
        anbieter.cache_leeren()
        r = anbieter.LISTEN[k](s)
        return {"ok": r["ok"], "text": ("Verbunden, %d Modelle gefunden." % len(r["modelle"])) if r["ok"] else r["fehler"]}

    waermer = tempo.Waermer(app)
    app.dienste["waermer"] = waermer
    app.hintergrund.append(lambda: waermer.anstossen("start"))
    app.bei_aenderung.append(lambda geaendert: waermer.anstossen("wechsel")
                             if set(geaendert) & {"anbieter", "modell", "ollama_url", "vorwaermen"} else None)
    mess_sperre = __import__("threading").Lock()

    def vorwaermen(a):
        return {"ok": True, "gestartet": waermer.anstossen("zentrale"), "stand": waermer.stand}

    def vorwaermen_stand(a):
        return {"ok": True, "stand": waermer.stand}

    def ollama_modelle(s):
        r = anbieter.LISTEN["ollama"](s)
        return r.get("modelle", []) if r.get("ok") else []

    def hardware(a):
        s = app.einstellungen.alle()
        return dict(tempo.bericht(s, app.daten, ollama_modelle(s)), ok=True)

    def messen(a):
        s = app.einstellungen.alle()
        m = a.daten.get("modell")
        if not isinstance(m, str) or not re.match(r"^[A-Za-z0-9._:/-]{1,120}$", m) or m not in ollama_modelle(s):
            return 400, {"ok": False, "fehler": "Nur installierte Ollama-Modelle lassen sich messen."}
        if not mess_sperre.acquire(blocking=False):
            return 409, {"ok": False, "fehler": "Es läuft schon eine Messung."}
        try:
            return dict(tempo.messen(s, m), ok=True)
        except Exception as e:                     # Ollama weg, Modell defekt …: verständlich melden
            return 502, {"ok": False, "fehler": "Messung fehlgeschlagen: %s" % (str(e)[:200] or type(e).__name__)}
        finally:
            mess_sperre.release()

    app.route("GET", "/api/ki/modelle", modelle)
    app.route("POST", "/api/ki/testen", testen)
    app.route("POST", "/api/ki/vorwaermen", vorwaermen)
    app.route("GET", "/api/ki/vorwaermen", vorwaermen_stand)
    app.route("GET", "/api/ki/hardware", hardware)
    app.route("POST", "/api/ki/tempo", messen)
