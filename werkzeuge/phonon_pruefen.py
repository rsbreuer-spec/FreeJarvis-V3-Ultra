# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Checks the files of the local voice Phonon (size and checksum), lets both voices speak and measures it.

    python werkzeuge\\phonon_pruefen.py

Runs on its own, next to a running Jarvis; downloads nothing and changes no setting. The test sentences are written to
<voice folder>\\phonon\\probe so you can listen to them. --modell <folder> measures with another model (no checksum).
"""
import argparse
import hashlib
import io
import os
import subprocess
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis.kern import phonon  # noqa: E402
from jarvis.kern.http import JarvisFehler  # noqa: E402
from jarvis.kern.sprechtext import sprechtext  # noqa: E402
from jarvis.module.stimme import STIMME_ORDNER  # noqa: E402

# Official files: gradium/phonon-40m-de @ 79cfc7b4 and gradium/phonon-voices @ 0ee17205 on huggingface.co.
# 40 hex digits: git blob id (small text files), 64: SHA-256.
DATEIEN = (
    ("modell", "config.json", 4634, "1a2d919878f37c9bc0578ef19f9d19c29762cb24"),
    ("modell", "tokenizer.json", 278111, "72c0dcacaa598164a35a3d5b9918865342dbb955"),
    ("modell", "model.q8.gguf", 74553568, "f8680286808bccc1a158a4ba5a2a143b17542f84023f4b7ef9f26bd0e1d08cb4"),
    ("stimmen", "anton.safetensors", 256136, "b645c79148a02f6cd2ef7a6b3658373166e19a9a1c49fb81408be5d79667e6cb"),
    ("stimmen", "jette.safetensors", 256136, "720e656aa74cd81729593e0672a6213f5f9e5480bead08321e2a6a327eb8e453"),
)
SAETZE = (
    "Guten Morgen, Ralph.",
    "Draußen sind es 3 °C, zieh dich warm an.",
    "Heute hast du 0,42 € für Cloud-KI ausgegeben.",
    "Das Meeting ist am 3. Dezember um 14:30 Uhr, danach läuft der Download vom Server.",
)


def pruefsumme(pfad, soll):
    with open(pfad, "rb") as f:
        daten = f.read()
    if len(soll) == 40:
        return hashlib.sha1(b"blob %d\0" % len(daten) + daten).hexdigest()
    return hashlib.sha256(daten).hexdigest()


def dateien_pruefen(basis):
    alles = True
    for ordner, name, groesse, soll in DATEIEN:
        pfad = os.path.join(basis, ordner, name)
        if not os.path.isfile(pfad):
            ergebnis = "FEHLT"
        elif os.path.getsize(pfad) != groesse:
            ergebnis = "FALSCHE GRÖSSE: %d statt %d Bytes" % (os.path.getsize(pfad), groesse)
        elif pruefsumme(pfad, soll) != soll:
            ergebnis = "FALSCHE PRÜFSUMME"
        else:
            ergebnis = "in Ordnung"
        alles = alles and ergebnis == "in Ordnung"
        print("  %-28s %s" % (ordner + "\\" + name, ergebnis))
    return alles


def speicher(pid):
    """Working set of the worker in MB: the venv's python.exe and the interpreter it starts."""
    if os.name != "nt":
        return None
    befehl = ("(Get-CimInstance Win32_Process -Filter 'ProcessId=%d OR ParentProcessId=%d' | "
              "Measure-Object WorkingSetSize -Sum).Sum" % (pid, pid))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", befehl], capture_output=True, timeout=60)
        return int(r.stdout.strip()) / 1e6
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def messen(stimme, ausgabe):
    s = {"sprache": "de-DE", "phonon_stimme": "anton", "tempo": 1.0}
    grund = stimme.grund(s)
    if grund:
        print(grund)
        return False
    os.makedirs(ausgabe, exist_ok=True)
    t = time.perf_counter()
    stimme.sprechen(s, "Ja.")
    print("\nStart mit erstem Wort (einmal nach %d Minuten Ruhe): %.2f s" % (phonon.RUHE // 60, time.perf_counter() - t))
    for name in phonon.STIMMEN:
        s["phonon_stimme"] = name
        alles = []
        for satz in SAETZE:
            t = time.perf_counter()
            audio = stimme.sprechen(s, sprechtext(satz))
            dauer = time.perf_counter() - t
            with wave.open(io.BytesIO(audio)) as w:
                rate, daten = w.getframerate(), w.readframes(w.getnframes())
            alles.append(daten + b"\0\0" * (rate // 3))
            print("  %-5s fertig nach %.2f s, Ton %.1f s: %s" % (name, dauer, len(daten) / 2.0 / rate, satz))
        ziel = os.path.join(ausgabe, name + ".wav")
        with wave.open(ziel, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(alles))
        print("  zum Anhören: %s" % ziel)
    mb = speicher(stimme._prozess.pid)
    if mb:
        print("Arbeitsspeicher des Phonon-Prozesses: %.0f MB" % mb)
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ordner", default=STIMME_ORDNER, help="Ordner der Sprachprogramme (enthält phonon)")
    p.add_argument("--modell", help="anderer Modellordner, ohne Prüfsummen")
    a = p.parse_args()
    stimme = phonon.Phonon(lambda: a.ordner)
    basis = os.path.join(a.ordner, "phonon")
    ok = True
    if a.modell:
        python, _, stimmen = stimme.pfade()
        stimme.pfade = lambda: (python, a.modell, stimmen)
    else:
        print("Dateien in %s:" % basis)
        ok = dateien_pruefen(basis)
    try:
        ok = messen(stimme, os.path.join(basis, "probe")) and ok
    except JarvisFehler as e:
        print(e.text)
        ok = False
    finally:
        stimme.stoppen()
    print("\nAlles in Ordnung." if ok else "\nNoch nicht in Ordnung, siehe oben.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
