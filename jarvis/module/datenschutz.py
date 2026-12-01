# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul datenschutz: Übersicht „Was bleibt auf deinem PC, was verlässt ihn?“ (wie in 2.1, Einstellungen → Datenschutz).

Berechnet aus den aktuellen Einstellungen, mit derselben Prüfung wie beim Senden (anbieter.ist_cloud löst die Adresse
wirklich auf: Ollama im Heimnetz zählt als lokal, eine Adresse im Internet als Cloud).
"""
from jarvis.ki import anbieter

NAME = "datenschutz"
TITEL = "Datenschutz"
OPTIONEN = []

ANBIETER_NAME = {"ollama": "Ollama", "claude": "Anthropic (Claude)", "openai": "OpenAI (ChatGPT) bzw. deinen Dienst",
                 "gemini": "Google (Gemini)", "openrouter": "OpenRouter (und den dort gewählten Modellanbieter)"}


def uebersicht(app, s):
    """Liste von {bereich, text, raus, symbol}. raus=True: verlässt den PC (bzw. das Heimnetz)."""
    strikt = bool(s.get("strikt_lokal"))
    a = s.get("anbieter") if s.get("anbieter") in anbieter.ANBIETER else "ollama"
    cloud = anbieter.ist_cloud(s, a) and not strikt
    wohin = ANBIETER_NAME.get(a, a)
    L = []

    def zeile(bereich, symbol, text, raus):
        L.append({"bereich": bereich, "symbol": symbol, "text": text, "raus": bool(raus)})

    if strikt:
        zeile("KI-Anfragen", "ki", "Strikt lokal: nur deine lokale KI (Ollama) auf diesem PC oder im Heimnetz.", False)
    elif cloud:
        zeile("KI-Anfragen", "ki", "gehen an %s: deine Nachricht und die letzten Nachrichten des Gesprächs." % wohin, True)
    else:
        zeile("KI-Anfragen", "ki", "bleiben auf deinem PC bzw. in deinem Heimnetz (Ollama).", False)
    wissen = cloud and a in ("gemini", "openrouter", "claude") and bool(s.get("chat_wissen_cloud"))
    gc = cloud and (s.get("gedaechtnis_cloud") or wissen)
    zeile("Gedächtnis", "gehirn", ("wird bei Anfragen an %s mitgeschickt%s." % (
        wohin, ", im Chat auch der Projektüberblick" if wissen else "")) if gc else "bleibt auf deinem PC.", gc)
    if cloud:
        pw = bool(s.get("privat_weiche"))
        zeile("Private Nachrichten", "schild", "werden erkannt und von der lokalen KI beantwortet. Läuft sie nicht, geht nichts raus."
              if pw else "gehen ebenfalls in die Cloud (Privat-Weiche ist aus).", not pw)
    stimme, hoeren = app.dienste.get("stimme"), app.dienste.get("hoeren")
    ersatz = bool(s.get("ersatz_an"))
    if ersatz and hoeren and s.get("ersatz_erkennung") == "whisper" and not hoeren.grund(s):
        zeile("Spracheingabe", "mikro", "Whisper erkennt deine Sprache auf diesem PC (Ersatz-Stimme). Gemini Live schickt "
              "den Ton an Google, solange du es nutzt.", False)
    elif strikt:
        zeile("Spracheingabe", "mikro", "aus (Strikt lokal). Bitte tippen.", False)
    else:
        zeile("Spracheingabe", "mikro", "läuft über einen Online-Dienst des Browsers (Chrome: Google, Edge: Microsoft)"
              + (", nur wenn du das Mikrofon einschaltest." if s.get("mikro") == "aus" else "."), True)
    st = s.get("stimme")
    if ersatz and st == "browser" and s.get("ersatz_stimme_lokal", True) and stimme and not stimme.lokal_grund(s):
        st = "phonon"                     # the fallback voice speaks instead of the browser voice
    if st == "aus":
        zeile("Sprachausgabe", "stimme", "aus.", False)
    elif st in ("phonon", "piper"):
        name = "Phonon" if stimme and stimme.lokal_name(s) == "phonon" else "Piper"
        zeile("Sprachausgabe", "stimme", "%s spricht auf deinem PC." % name, False)
    elif st == "gemini":
        zeile("Sprachausgabe", "stimme", "Strikt lokal ist an: Statt Gemini Flash liest die Stimme auf deinem PC." if strikt else
              "Gemini Flash: Antworten gehen zum Vorlesen an Google, auch die der lokalen KI. Als privat erkannte Texte "
              "und Ansagen liest die Stimme auf deinem PC.", not strikt)
    elif st == "elevenlabs" and not strikt:
        zeile("Sprachausgabe", "stimme", "Antworten aus der Cloud gehen zum Vorlesen an ElevenLabs"
              + (", lokale Antworten auch." if s.get("stimme_lokal_cloud") else ". Lokale Antworten liest der Browser."), True)
    else:
        zeile("Sprachausgabe", "stimme", "nur Stimmen, die auf deinem PC installiert sind." if strikt else
              "Browser-Stimme. Stimmen mit „Online“ oder „Natural“ im Namen laufen über Server von Microsoft bzw. Google.", not strikt)
    if "wetter" in app.dienste:
        zeile("Wetter", "welt", "aus (Strikt lokal)." if strikt else "nur der Ortsname geht an Open-Meteo.", not strikt)
    if s.get("welt_an") and not strikt:
        zeile("Nachrichten & Weltkarte", "welt", "Nachrichten-Feeds, Live-Daten und Karte kommen aus dem Internet. "
              "OpenFreeMap, NASA und RainViewer sehen deine IP und den Kartenausschnitt, die Flugdienste den abgefragten "
              "Bereich.", True)
    if s.get("websuche") and not strikt:
        if s.get("suche_dienst") in ("duckduckgo", "openrouter"):
            ersatz = ["Tavily"] if s.get("tavily_key") else []
            if s.get("suche_openrouter_ersatz") and s.get("openrouter_key"):
                ersatz.append("OpenRouter (kostet je Suche)")
            ziel = "OpenRouter (kostet je Suche)" if s.get("suche_dienst") == "openrouter" else \
                "DuckDuckGo" + (", ersatzweise an " + " bzw. ".join(ersatz) if ersatz else "")
            zeile("Websuche", "suche", "Suchbegriffe gehen an %s; beim Lesen einer Seite sieht deren Betreiber deine IP. "
                  "Bei privaten Daten wird nicht gesucht." % ziel, True)
        elif s.get("suche_dienst") == "tavily" and s.get("tavily_key"):
            zeile("Websuche", "suche", "Suchbegriffe gehen an Tavily (tavily.com, mit deinem Schlüssel); beim Lesen einer "
                  "Seite sieht deren Betreiber deine IP. Bei privaten Daten wird nicht gesucht.", True)
        elif s.get("suche_dienst") == "searxng" and s.get("suche_url"):
            zeile("Websuche", "suche", "Suchbegriffe gehen an deine SearXNG-Instanz, die damit Suchmaschinen fragt. "
                  "Bei privaten Daten wird nicht gesucht.", True)
        elif a == "claude" and cloud:
            zeile("Websuche", "suche", "Claude sucht bei Bedarf selbst im Web.", True)
    if s.get("pc_an"):
        pc = cloud and s.get("pc_cloud")
        zeile("PC-Steuerung", "pc", ("Ordnerlisten und gelesene Dateien gehen an %s." % wohin) if pc else
              "Dateiinhalte bleiben auf deinem PC" + (" (Lesen geht nur mit lokaler KI)." if cloud else "."), pc)
    if s.get("sehen_an"):
        bild = s.get("sehen_anbieter")
        sc = s.get("sehen_cloud") and ((bild == "wie_ki" and cloud) or (bild == "gemini" and not strikt))
        zeile("Kamera & Bildschirm", "auge", "Fotos gehen an die Cloud-KI, nur auf deinen Klick." if sc else
              "Fotos sieht nur die lokale KI, auf deinen Klick oder wenn du im Chat danach fragst.", sc)
    if s.get("mail_an"):
        mc = cloud and s.get("mail_cloud")
        zeile("Mail", "mail", "Mails werden von deinem Postfach gelesen" + (" und an %s gegeben." % wohin if mc else
              "; Inhalte sieht nur die lokale KI."), True)
    if s.get("ha_an"):
        zeile("Home Assistant", "haus", "Befehle gehen an deinen Home Assistant (meist im Heimnetz).",
              anbieter.netz.ist_internet(s.get("ha_url") or ""))
    if s.get("twitch_an") and not strikt:
        zeile("Twitch", "stream", "Jarvis liest den öffentlichen Chat deines Kanals.", True)
    team = app.dienste.get("bots")
    if team is not None:
        aktive = team.aktive()
        if aktive:
            wolke = [b["name"] for b in aktive if team.ist_cloud(s, b)]
            zeile("Bots", "team", "arbeiten nur lokal." if strikt or not wolke else
                  "Cloud-Bots: %s. Ihre Aufgaben gehen an den jeweiligen Anbieter." % ", ".join(wolke[:6]), bool(wolke) and not strikt)
    kosten_hinweis = ""
    if cloud and not float(s.get("kosten_limit") or 0):
        kosten_hinweis = "Tipp: Unter Kosten ein Monatslimit setzen."
    raus = sum(1 for z in L if z["raus"])
    return {"zeilen": L, "raus": raus, "lokal": len(L) - raus, "strikt": strikt, "hinweis": kosten_hinweis,
            "ki_ort": "cloud" if cloud else "lokal"}


def einrichten(app):
    def route(a):
        return dict(uebersicht(app, app.einstellungen.alle()), ok=True)
    app.route("GET", "/api/datenschutz/uebersicht", route)
