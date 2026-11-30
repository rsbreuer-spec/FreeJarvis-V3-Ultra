"""Background starter used by jarvis-start.ps1.

Runs `python -m jarvis` with its output in daten/jarvis.log and waits for it. The full path of this file in the
command line lets jarvis-stopp.ps1 find exactly this installation (it ends this process and its children).
"""
import os
import subprocess
import sys

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRENZE = 5 * 1024 * 1024


def main(argv=None, wurzel=WURZEL):
    argv = list(sys.argv[1:] if argv is None else argv)
    ordner = os.path.join(wurzel, "daten")
    os.makedirs(ordner, exist_ok=True)
    log = os.path.join(ordner, "jarvis.log")
    modus = "wb" if os.path.isfile(log) and os.path.getsize(log) > GRENZE else "ab"
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    with open(log, modus) as f:
        return subprocess.call([sys.executable, "-m", "jarvis", "--kein-browser"] + argv, cwd=wurzel, env=env,
                               stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)


if __name__ == "__main__":
    sys.exit(main())
