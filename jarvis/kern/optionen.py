# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Einstellungen des Kerns. Module bringen ihre eigenen mit (Liste OPTIONEN im jeweiligen Modul)."""
from .einstellungen import Option

# Muss zu web/app/themen-liste.js und den Dateien in web/themen/ passen (Test prüft das).
OBERFLAECHEN = ("kern", "gehirn", "plasma", "orbis", "filament", "torus", "hexa", "genom", "vortex", "nova", "sphaeren", "aura", "gitter", "begleiter", "band", "saga", "membran", "prisma",
                "geodaet", "helix", "strata", "bluete", "galaxie", "multiversum", "avatar", "singularitaet", "synapse",
                "ozean", "tesserakt", "reaktor", "phantom", "kosmos")

KERN = [
    Option("name", "text", "Jarvis", "allgemein", "Name des Assistenten",
           "So heißt dein Assistent, unter diesem Namen stellt er sich vor.", max_laenge=40),
    Option("nutzer", "text", "", "allgemein", "Dein Name", "So spricht dich Jarvis an.", max_laenge=60),
    Option("sprache", "wahl", "de-DE", "allgemein", "Sprache",
           "In dieser Sprache hört, antwortet und liest Jarvis vor.", wahl=["de-DE", "en-US"],
           namen={"de-DE": "Deutsch", "en-US": "Englisch"}),
    Option("oberflaeche", "wahl", "kern", "aussehen", "Oberfläche",
           "Das animierte Hintergrundbild der Startseite (Zentrale). „Kern“ ist die schnelle Standard-Ansicht.",
           wahl=list(OBERFLAECHEN)),
    Option("oberflaeche_farbe", "wahl", "grundfarbe", "aussehen", "Farbe der Oberfläche",
           "Grundfarbe: die Oberfläche übernimmt deine Grundfarbe. Original: Farben wie im Vorschaubild.",
           wahl=["grundfarbe", "original"], namen={"grundfarbe": "in meiner Grundfarbe", "original": "Originalfarben"}),
    Option("akzentfarbe", "farbe", "#36d6ff", "aussehen", "Grundfarbe",
           "Leuchtfarbe für Ringe, Knöpfe und Linien. Alle Oberflächen übernehmen sie."),
    Option("farbschema", "wahl", "dunkel", "aussehen", "Farbschema", "Automatisch folgt der Einstellung deines Systems.",
           wahl=["dunkel", "hell", "auto"], namen={"dunkel": "dunkel", "hell": "hell", "auto": "automatisch"}),
    Option("widgets", "liste", ["uhr", "wetter", "system", "kosten", "gedaechtnis"], "aussehen", "Widgets",
           "Welche Fenster auf der Hauptoberfläche stehen: uhr, wetter, system, netzwerk, kosten, "
           "ki (Plugin KI-Schalter), systemwaechter (Plugin Systemwächter), gedaechtnis. Geht auch direkt dort: Rechtsklick auf den Hintergrund.", max_eintraege=10,
           max_laenge=20),
    # Colours of the orb per state (web/app/buehne.js)
    Option("zustand_farbe_ruhe", "farbe", "#5c7a99", "aussehen", "Orb in Ruhe",
           "Jarvis wartet: die Oberfläche ist gedimmt und atmet langsam."),
    Option("zustand_farbe_hoeren", "farbe", "#14e394", "aussehen", "Orb beim Zuhören",
           "Der „Orb“ ist die leuchtende Mitte der Zentrale. Diese Farbe zeigt: Jarvis hört dir zu."),
    Option("zustand_farbe_denken", "farbe", "#ffb020", "aussehen", "Orb beim Denken", "Pulsiert, während Jarvis arbeitet."),
    Option("zustand_sprechen", "wahl", "grundfarbe", "aussehen", "Orb beim Sprechen",
           "Er leuchtet hell und bewegt sich mit der Stimme. Bei Originalfarben und „Grundfarbe“ zeigt die Oberfläche "
           "beim Sprechen ihre eigenen Farben.",
           wahl=["grundfarbe", "eigene"], namen={"grundfarbe": "in meiner Grundfarbe", "eigene": "eigene Farbe"}),
    Option("zustand_farbe_sprechen", "farbe", "#ff7a2f", "aussehen", "Eigene Farbe beim Sprechen",
           "Gilt nur, wenn oben „eigene Farbe“ gewählt ist."),
    Option("zustand_farbe_fehler", "farbe", "#ff3347", "aussehen", "Orb bei Fehlern",
           "Kurzes Aufblinken, wenn etwas schiefgeht oder Gemini Live nicht erreichbar ist."),
    Option("bewegung", "wahl", "voll", "aussehen", "Bewegung", "„Wenig“ schaltet Partikel und Wackeln ab.",
           wahl=["voll", "wenig"], namen={"voll": "voll", "wenig": "wenig (schont Akku und Grafikkarte)"}),
    Option("maus_effekt", "bool", True, "aussehen", "Oberfläche reagiert auf die Maus",
           "Teilchen weichen dem Zeiger aus, ein Klick auf den freien Hintergrund schickt eine Welle, die Ansicht kippt leicht."),
    Option("bots_kreisen", "bool", True, "aussehen", "Bots kreisen um Jarvis",
           "Deine aktiven Bots kreisen um die Mitte. Maus darauf zeigt, was sie tun; ziehen legt sie auf eine andere Bahn."),
    Option("netz_modus", "wahl", "pc", "netz", "Wer darf Jarvis öffnen?",
           "„Nur dieser PC“ ist am sichersten. „Auch Heimnetz“: Handy und andere PCs in deinem WLAN dürfen ebenfalls, "
           "aber erst nachdem du jedes Gerät einmal unter „Geräte (Handy)“ freigeschaltet hast. Aus dem Internet geht "
           "es nie.",
           wahl=["pc", "heimnetz"], neustart=True, namen={"pc": "nur dieser PC", "heimnetz": "auch Heimnetz (Handy)"}),
    Option("netz_port", "int", 5443, "netz", "Anschlussnummer im Heimnetz (Port)",
           "Nur ändern, wenn ein anderes Programm dieselbe Nummer benutzt. Am PC selbst bleibt es bei "
           "http://localhost.", minimum=1024, maximum=65535, neustart=True),
    Option("netz_namen", "liste", [], "netz", "Weitere Namen dieses PCs",
           "Nur nötig, wenn du den PC unter einem eigenen Namen aufrufst, z. B. jarvis.fritz.box oder ein "
           "Tailscale-Name. Mehrere mit Komma trennen.",
           max_eintraege=10, neustart=True),
    Option("strikt_lokal", "bool", False, "datenschutz", "Strikt lokal",
           "Der Hauptschalter für „nichts ins Internet“: keine Cloud-KI, keine Websuche, keine Online-Stimme. Geräte in "
           "deinem Heimnetz bleiben erreichbar."),
    Option("privat_weiche", "bool", True, "datenschutz", "Private Nachrichten lokal halten",
           "Wirkt, während eine KI aus dem Internet antwortet: Erkennt Jarvis private Daten (z. B. eine Kontonummer), "
           "geht die Nachricht nicht dorthin. Ersatzweise antwortet derzeit nur das Programm Ollama; läuft es nicht, "
           "wird gar nichts gesendet. Die Erkennung ist eine Hilfe, keine Garantie."),
]
