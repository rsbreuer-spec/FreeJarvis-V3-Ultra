# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Filter für den Antwort-Strom: entfernt <think>…</think> (Denk-Modelle) und Steuerzeilen und sammelt sie ein.

Steuerzeilen:
  [merken: Satz]                       Gedächtnis
  [bot: Name | Aufgabe]                Aufgabe an einen Bot
  [suche: Begriffe]                    Websuche anfordern
  [kamera: Frage]                      ein Bild durch die Kamera ansehen
  [pc: aktion | ziel | inhalt]         PC-Aktion
  [werkzeug: name | {"param": "…"}]    Werkzeug eines Agenten
  [fertig: Zusammenfassung]            Agent ist fertig
Die letzten drei stehen am Ende der Antwort, dürfen lang sein und ] enthalten (z. B. Code). Sie werden deshalb bis
zum Ende der Antwort gesammelt.
"""
import re

MARKEN = {
    "merken": re.compile(r"^\[\s*merken\s*:\s*(.+?)\s*\]$", re.I | re.S),
    "bot": re.compile(r"^\[\s*bot\s*:\s*([^|\]]+?)\s*\|\s*(.+?)\s*\]$", re.I | re.S),
    "suche": re.compile(r"^\[\s*suche\s*:\s*(.+?)\s*\]$", re.I | re.S),
    "kamera": re.compile(r"^\[\s*kamera\b\s*:?\s*(.*?)\s*\]$", re.I | re.S),    # the question may be missing
}
PC_GRENZE = 60000
LANG = ("[pc:", "[werkzeug:", "[fertig:")


class Filter(object):
    def __init__(self):
        self.puffer, self.denkt = "", False
        self.gesammelt = {k: [] for k in MARKEN}
        self.gesammelt["pc"] = []
        self.gesammelt["werkzeug"] = []
        self.gesammelt["fertig"] = []

    def __call__(self, text, ende=False):
        self.puffer += text
        out = []
        while self.puffer:
            if self.denkt:
                j = self.puffer.find("</think>")
                if j < 0:
                    self.puffer = "" if ende else self.puffer[-8:]
                    break
                self.puffer, self.denkt = self.puffer[j + 8:], False
                continue
            i1, i2 = self.puffer.find("<think>"), self.puffer.find("[")
            kandidaten = [i for i in (i1, i2) if i >= 0]
            if not kandidaten:
                halten = 0
                if not ende:                         # könnte der Anfang von <think> sein
                    for k in range(min(6, len(self.puffer)), 0, -1):
                        if "<think>".startswith(self.puffer[-k:]):
                            halten = k
                            break
                out.append(self.puffer[:len(self.puffer) - halten])
                self.puffer = self.puffer[len(self.puffer) - halten:]
                break
            i = min(kandidaten)
            out.append(self.puffer[:i])
            self.puffer = self.puffer[i:]
            if self.puffer.startswith("<think>"):
                self.puffer, self.denkt = self.puffer[7:], True
                continue
            klein = self.puffer[:10].lower()
            if not ende and any(m.startswith(klein) and len(klein) < len(m) for m in LANG):
                break                                # könnte noch eine lange Marke werden
            lang = next((m for m in LANG if klein.startswith(m)), None)
            if lang:
                if not ende and len(self.puffer) < PC_GRENZE:
                    break                            # bis zum Ende der Antwort sammeln
                j = self.puffer.rfind("]")
                roh = self.puffer[len(lang):j] if j > len(lang) else self.puffer[len(lang):]
                self.puffer = ""
                if lang == "[pc:":
                    teile = [t.strip() for t in roh.split("|", 2)]
                    if teile and teile[0]:
                        self.gesammelt["pc"].append(tuple(teile + [""] * (3 - len(teile))))
                elif lang == "[werkzeug:":
                    name, _, args = roh.partition("|")
                    if name.strip():
                        self.gesammelt["werkzeug"].append((name.strip()[:60], args.strip()))
                else:
                    self.gesammelt["fertig"].append(roh.strip())
                continue
            j = self.puffer.find("]")
            if j < 0:
                grenze = 4500 if self.puffer[:5].lower() == "[bot:" else 300    # Bot-Aufgaben dürfen lang sein
                if ende and "\n" not in self.puffer.strip() and any(rx.match(self.puffer.strip() + "]") for rx in MARKEN.values()):
                    self.puffer = self.puffer.strip() + "]"      # the answer ended before "]" (seen with Bonsai)
                    continue
                if ende or len(self.puffer) > grenze:
                    out.append(self.puffer)
                    self.puffer = ""
                break
            marke, self.puffer = self.puffer[:j + 1], self.puffer[j + 1:]
            for name, rx in MARKEN.items():
                m = rx.match(marke)
                if m:
                    g = m.groups()
                    self.gesammelt[name].append(g[0][:300] if len(g) == 1 else tuple(x[:4000] for x in g))
                    break
            else:
                out.append(marke)
        return "".join(out)
