# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""The normal "choose folder / choose program" window of this PC.

A browser never reveals real local paths, so the server opens the window itself. It runs in a short-lived Python
process: tkinter needs its own main thread, and a crashing dialog cannot take Jarvis down. Nothing from a request
ends up in the program text, the only argument is one of the two fixed kinds in ARTEN.
"""
import os
import subprocess
import sys
import threading

ARTEN = ("ordner", "programm")
ZEITLIMIT = 300
_SPERRE = threading.Lock()

# The invisible owner window is "topmost": Windows then shows the dialog in front of the browser, although Jarvis runs
# in the background and may not take the focus on its own.
SKRIPT = """
import sys
import tkinter as tk
from tkinter import filedialog
art = sys.argv[1]
r = tk.Tk()
r.title("Jarvis")
r.attributes("-alpha", 0.0)
r.attributes("-topmost", True)
r.geometry("1x1+%d+%d" % (r.winfo_screenwidth() // 3, r.winfo_screenheight() // 4))
r.lift()
r.focus_force()
r.update()
if art == "ordner":
    p = filedialog.askdirectory(parent=r, mustexist=True, title="Ordner für Jarvis freigeben")
else:
    p = filedialog.askopenfilename(parent=r, title="Programm für Jarvis freigeben",
                                   filetypes=[("Programme (*.exe)", "*.exe")] if sys.platform == "win32" else [])
sys.stdout.buffer.write((p or "").encode("utf-8"))
r.destroy()
"""


class DialogFehler(Exception):
    pass


def oeffnen(art):
    """Shows the dialog and waits for the choice. Returns the path, or "" if the user closed the window."""
    if art not in ARTEN:
        raise ValueError("Unbekannte Dialog-Art %r" % art)
    if not _SPERRE.acquire(blocking=False):
        raise DialogFehler("Es ist schon ein Auswahl-Fenster offen. Schau in die Taskleiste.")
    try:
        try:
            r = subprocess.run([sys.executable, "-I", "-c", SKRIPT, art], capture_output=True, timeout=ZEITLIMIT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise DialogFehler("Das Auswahl-Fenster war zu lange offen und wurde geschlossen.")
        except OSError:
            raise DialogFehler("Das Auswahl-Fenster ließ sich nicht öffnen. Bitte den Pfad eintippen.")
        if r.returncode != 0:
            raise DialogFehler("Das Auswahl-Fenster ist auf diesem System nicht verfügbar. Bitte den Pfad eintippen.")
        pfad = r.stdout.decode("utf-8", "replace").strip()
        return os.path.normpath(pfad) if pfad else ""
    finally:
        _SPERRE.release()
