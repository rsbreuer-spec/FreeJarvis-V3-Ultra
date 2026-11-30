# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Einstellungen des Kerns. Module bringen ihre eigenen mit (Liste OPTIONEN im jeweiligen Modul)."""
from .einstellungen import Option

# Muss zu web/app/themen-liste.js und den Dateien in web/themen/ passen (Test prüft das).
OBERFLAECHEN = ("kern", "gehirn", "plasma", "orbis", "filament", "torus", "hexa", "genom", "vortex", "nova", "sphaeren", "aura", "gitter", "begleiter", "band", "saga", "membran", "prisma",
                "geodaet", "helix", "strata", "bluete", "galaxie", "multiversum", "avatar", "singularitaet", "synapse",
                "ozean", "tesserakt", "reaktor", "phantom", "kosmos")

KERN = [
    Option("name", "text", "Jarvis", "allgemein", "Name des Assistenten", max_laenge=40),
    Option("nutzer", "text", "", "allgemein", "Dein Name", "So spricht dich Jarvis an.", max_laenge=60),
    Option("sprache", "wahl", "de-DE", "allgemein", "Sprache", wahl=["de-DE", "en-US"],
           namen={"de-DE": "Deutsch", "en-US": "Englisch"}),
    Option("oberflaeche", "wahl", "kern", "aussehen", "Oberfläche",
           "Hintergrund der Zentrale. „Kern“ ist der schnelle Standard, „Gehirn“ kommt aus dem Max-Klon, die anderen "
           "aus FreeJarvis 2.1.",
           wahl=list(OBERFLAECHEN)),
    Option("oberflaeche_farbe", "wahl", "grundfarbe", "aussehen", "Farbe der Oberfläche",
           "Grundfarbe: die Oberfläche übernimmt deine Grundfarbe. Original: Farben wie im Vorschaubild.",
           wahl=["grundfarbe", "original"], namen={"grundfarbe": "in meiner Grundfarbe", "original": "Originalfarben"}),
    Option("akzentfarbe", "farbe", "#36d6ff", "aussehen", "Grundfarbe",
           "Leuchtfarbe für Ringe, Knöpfe und Linien. Alle Oberflächen übernehmen sie."),
    Option("farbschema", "wahl", "dunkel", "aussehen", "Farbschema", "Automatisch folgt der Einstellung deines Systems.",
           wahl=["dunkel", "hell", "auto"], namen={"dunkel": "dunkel", "hell": "hell", "auto": "automatisch"}),
    Option("widgets", "liste", ["uhr", "wetter", "system", "kosten", "gedaechtnis"], "aussehen", "Widgets",
           "Welche Fenster auf der Hauptoberfläche stehen: uhr, wetter, system, kosten, ki (Plugin KI-Schalter), "
           "gedaechtnis. Geht auch direkt dort über den Knopf „Widgets“.", max_eintraege=10,
           max_laenge=20),
    # Colours of the orb per state (web/app/buehne.js)
    Option("zustand_farbe_ruhe", "farbe", "#5c7a99", "aussehen", "Orb in Ruhe",
           "Jarvis wartet: die Oberfläche ist gedimmt und atmet langsam."),
    Option("zustand_farbe_hoeren", "farbe", "#14e394", "aussehen", "Orb beim Zuhören"),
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
    Option("netz_modus", "wahl", "pc", "netz", "Erreichbarkeit",
           "Nur dieser PC ist am sichersten. Auch Heimnetz: zusätzlich ein HTTPS-Zugang für Handy und andere PCs "
           "im Heimnetz – jedes Gerät muss einmal gekoppelt werden (Einstellungen → Geräte). Nie aus dem Internet.",
           wahl=["pc", "heimnetz"], neustart=True, namen={"pc": "nur dieser PC", "heimnetz": "auch Heimnetz (Handy)"}),
    Option("netz_port", "int", 5443, "netz", "Port im Heimnetz", "Für den HTTPS-Zugang. Der PC selbst bleibt auf "
           "http://localhost.", minimum=1024, maximum=65535, neustart=True),
    Option("netz_namen", "liste", [], "netz", "Eigene Namen",
           "Zusätzliche Namen dieses PCs, z. B. jarvis.fritz.box oder dein Tailscale-Name. Kommen ins Zertifikat.",
           max_eintraege=10, neustart=True),
    Option("strikt_lokal", "bool", False, "datenschutz", "Strikt lokal",
           "Nichts geht ins Internet. Adressen im eigenen Heimnetz bleiben erlaubt."),
    Option("privat_weiche", "bool", True, "datenschutz", "Privat-Weiche",
           "Nachrichten mit privaten Daten gehen an die lokale KI statt in die Cloud."),
]
