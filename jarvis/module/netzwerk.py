# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Modul netzwerk: values for the widget „Netzwerk“ (jarvis/kern/netstats.py). Only reads, changes nothing."""
from jarvis.kern import netstats

NAME = "netzwerk"
TITEL = "Netzwerk"
OPTIONEN = []


def einrichten(app):
    monitor = netstats.Monitor()
    wlan = netstats.Cached(netstats.read_wlan, netstats.WLAN_AGE_S)
    programs = netstats.Cached(netstats.read_programs, netstats.PROGRAMS_AGE_S)

    def values(a):
        state = monitor.state()
        every = state.pop("adapters")
        connected = [x for x in every if x["up"]]
        info = None
        if any(x["kind"] == netstats.WLAN for x in connected):          # without WLAN, netsh is never started
            info = wlan.get()
        networks = info["networks"] if info else []
        return dict(state, ok=True, adapters=connected, wlan=networks, wlan_error=info["error"] if info else None,
                    programs=programs.get(), hints=netstats.hints(every, networks), window=netstats.HISTORY_S)

    def netzwerk_messen():
        monitor.run()

    app.route("GET", "/api/netzwerk", values)
    app.hintergrund.append(netzwerk_messen)
