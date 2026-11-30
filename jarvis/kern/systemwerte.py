# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Echte Werte des Rechners: CPU, Arbeitsspeicher, Festplatte, Laufwerke, Laufzeiten. Ohne Zusatzpakete
(Windows über ctypes, Linux über /proc, macOS soweit möglich)."""
import collections
import os
import shutil
import sys
import threading
import time

CPU_FENSTER = 10.0          # seconds the CPU value is averaged over
LAUFWERK_ALTER = 10.0       # seconds the drive list is reused (the widget asks every few seconds)
KNAPP_ANTEIL = 0.10         # a drive is low below 10 % free ...
KNAPP_GB = 30               # ... or below 30 GB free
_CPU = {"verlauf": collections.deque(), "wert": None}        # verlauf: (time, idle, total)
_LAUFWERKE = {"zeit": None, "liste": []}
_SPERRE = threading.Lock()
_GESTARTET = time.monotonic()          # imported while Jarvis starts: the base of "Jarvis läuft seit"


def _cpu_probe():
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class FT(ctypes.Structure):
                _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]
            i, k, u = FT(), FT(), FT()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)):
                return None

            def f(x):
                return (x.hi << 32) | x.lo
            return f(i), f(k) + f(u)
        if sys.platform == "darwin":
            return None
        with open("/proc/stat") as fh:
            v = [int(x) for x in fh.readline().split()[1:]]
        return v[3] + (v[4] if len(v) > 4 else 0), sum(v[:8])
    except Exception:
        return None


def cpu_prozent():
    """Average load over the last CPU_FENSTER seconds: the newest counters against the oldest ones still in the window.
    Without an older reading (first call, long pause) a short sample is taken."""
    with _SPERRE:
        verlauf = _CPU["verlauf"]
        while verlauf and time.monotonic() - verlauf[0][0] > CPU_FENSTER:
            verlauf.popleft()
        if not verlauf:
            a = _cpu_probe()
            if a is None:
                return None
            verlauf.append((time.monotonic(),) + a)
            time.sleep(0.3)
        b = _cpu_probe()
        if b is None:
            return None
        jetzt = time.monotonic()
        _, leer, gesamt = verlauf[0]
        if b[1] > gesamt:
            _CPU["wert"] = max(0.0, min(100.0, 100.0 * (1 - (b[0] - leer) / (b[1] - gesamt))))
        if jetzt - verlauf[-1][0] >= 1:              # many callers at once must not flood the history
            verlauf.append((jetzt,) + b)
        return _CPU["wert"]


def _laufwerk_pfade():
    """Roots of the local drives: fixed and removable on Windows (no network shares, no CD), "/" elsewhere."""
    if os.name != "nt":
        return ["/"]
    try:
        import ctypes
        k = ctypes.windll.kernel32
        maske = k.GetLogicalDrives()
        pfade = ["%s:\\" % chr(65 + i) for i in range(26) if maske & (1 << i)]
        return [p for p in pfade if k.GetDriveTypeW(p) in (2, 3)]          # DRIVE_REMOVABLE, DRIVE_FIXED
    except Exception:
        return []


def laufwerke():
    """[{name, frei, gesamt (GB), belegt (%), knapp}] for every local drive that answers."""
    with _SPERRE:
        if _LAUFWERKE["zeit"] is not None and time.monotonic() - _LAUFWERKE["zeit"] < LAUFWERK_ALTER:
            return list(_LAUFWERKE["liste"])
        liste = []
        for pfad in _laufwerk_pfade():
            try:
                du = shutil.disk_usage(pfad)
            except OSError:
                continue                                    # e.g. a card reader without a card
            if du.total <= 0:
                continue
            frei = du.free / 2 ** 30                        # same "GB" as the Windows Explorer
            liste.append({"name": pfad.rstrip("\\") or pfad, "frei": round(frei), "gesamt": round(du.total / 2 ** 30),
                          "belegt": round(100 * (du.total - du.free) / du.total),
                          "knapp": frei < KNAPP_GB or du.free < KNAPP_ANTEIL * du.total})
        _LAUFWERKE["zeit"], _LAUFWERKE["liste"] = time.monotonic(), liste
        return list(liste)


def jarvis_laufzeit_s():
    return time.monotonic() - _GESTARTET


def ram_gb():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullTotalPhys / 2 ** 30, m.ullAvailPhys / 2 ** 30
            return None
        mi = {}
        with open("/proc/meminfo") as f:
            for zeile in f:
                k, v = zeile.split(":", 1)
                mi[k] = int(v.split()[0])
        return mi["MemTotal"] / 1048576, mi.get("MemAvailable", mi.get("MemFree", 0)) / 1048576
    except Exception:
        return None


def laufzeit_s():
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            k.GetTickCount64.restype = ctypes.c_ulonglong
            return k.GetTickCount64() / 1000.0
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except Exception:
        return None


def dauer(sek):
    sek = int(sek)
    d, h, m = sek // 86400, sek % 86400 // 3600, sek % 3600 // 60
    if d:
        return "%d Tag%s %d Std" % (d, "e" if d > 1 else "", h)
    if h:
        return "%d Std %d Min" % (h, m)
    return "%d Min" % m


def messen(pfad="."):
    w = {"kerne": os.cpu_count()}
    c = cpu_prozent()
    w["cpu"] = None if c is None else round(c)
    r = ram_gb()
    if r and r[0]:
        w["ram"] = round(100 * (r[0] - r[1]) / r[0])
        w["ram_belegt"], w["ram_gesamt"] = round(r[0] - r[1], 1), round(r[0], 1)
    else:
        w["ram"] = w["ram_belegt"] = w["ram_gesamt"] = None
    try:
        du = shutil.disk_usage(pfad)
        w["platte"] = round(100 * (du.total - du.free) / du.total)
        w["platte_frei"] = round(du.free / 1e9)
    except OSError:
        w["platte"] = w["platte_frei"] = None
    w["laufwerke"] = laufwerke()
    up = laufzeit_s()
    w["laufzeit"] = None if up is None else dauer(up)            # the operating system
    w["jarvis_laufzeit"] = dauer(jarvis_laufzeit_s())
    w["windows"] = os.name == "nt"
    warn = []
    if w["cpu"] is not None and w["cpu"] >= 85:
        warn.append("CPU %d Prozent" % w["cpu"])
    if w["ram"] is not None and w["ram"] >= 90:
        warn.append("Arbeitsspeicher %d Prozent" % w["ram"])
    if w["platte"] is not None and w["platte"] >= 95:
        warn.append("Festplatte %d Prozent" % w["platte"])
    w["auffaellig"] = warn
    return w


def satz(w):
    def p(v, einheit):
        return "nicht messbar" if v is None else "%s%s" % (v, einheit)
    return ("System jetzt: CPU %s, Arbeitsspeicher %s, Festplatte %s, Rechner läuft seit %s. Auffällig: %s."
            % (p(w["cpu"], " Prozent"), p(w["ram"], " Prozent"), p(w["platte"], " Prozent belegt"),
               p(w["laufzeit"], ""), ", ".join(w["auffaellig"]) if w["auffaellig"] else "nichts"))
