# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Network readings for the widget „Netzwerk“: throughput per adapter, WLAN details, programs with open internet
connections. Read-only and without extra packages. The byte counters and the TCP table come from iphlpapi (ctypes), so
sampling every two seconds starts no process; only the WLAN details come from netsh, at most every 30 seconds.
Windows only: elsewhere the readers answer None."""
import collections
import ctypes
import ipaddress
import os
import re
import struct
import subprocess
import threading
import time

from . import netz

SAMPLE_S = 2.0              # pause between two readings of the byte counters
HISTORY_S = 300.0           # length of the chart
GAP_S = 10.0                # no rate across a longer pause (standby): it would be an average over the whole gap
WLAN_AGE_S = 30.0           # netsh is a process start: never more often than this
PROGRAMS_AGE_S = 5.0
WEAK_SIGNAL = 50            # percent
TOP = 5

ETHERNET, WLAN, MOBILE = "ethernet", "wlan", "mobil"
_KINDS = {6: ETHERNET, 71: WLAN, 243: MOBILE, 244: MOBILE}      # IANA interface types
_BLUETOOTH = 10             # NdisPhysicalMediumBluetooth


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_uint32 * 4)]


class _IfRow(ctypes.Structure):
    """MIB_IF_ROW2 (netioapi.h)."""
    _fields_ = [
        ("luid", ctypes.c_uint64), ("index", ctypes.c_uint32), ("guid", _Guid),
        ("alias", ctypes.c_uint16 * 257), ("description", ctypes.c_uint16 * 257),
        ("address_length", ctypes.c_uint32), ("address", ctypes.c_ubyte * 32), ("permanent_address", ctypes.c_ubyte * 32),
        ("mtu", ctypes.c_uint32), ("type", ctypes.c_uint32), ("tunnel_type", ctypes.c_int32),
        ("media_type", ctypes.c_int32), ("physical_medium", ctypes.c_int32), ("access_type", ctypes.c_int32),
        ("direction_type", ctypes.c_int32), ("flags", ctypes.c_ubyte), ("oper_status", ctypes.c_int32),
        ("admin_status", ctypes.c_int32), ("media_connect_state", ctypes.c_int32), ("network_guid", _Guid),
        ("connection_type", ctypes.c_int32),
        ("transmit_link_speed", ctypes.c_uint64), ("receive_link_speed", ctypes.c_uint64),
        ("in_octets", ctypes.c_uint64), ("in_counters", ctypes.c_uint64 * 8),
        ("out_octets", ctypes.c_uint64), ("out_counters", ctypes.c_uint64 * 8),           # the last one: OutQLen
    ]


def adapter_kind(if_type, flags, physical_medium):
    """Kind of a real network adapter, or None. Left out: virtual adapters (Tailscale, vEthernet, Wi-Fi Direct), the
    filter layers Windows stacks on every adapter (they would count the same bytes again) and Bluetooth."""
    hardware, filtering = flags & 1, flags & 2
    if not hardware or filtering or physical_medium == _BLUETOOTH:
        return None
    return _KINDS.get(if_type)


def read_adapters():
    """[{id, name, kind, up, rx, tx (bytes since the adapter started), link (Mbit/s or None)}] or None."""
    if os.name != "nt":
        return None
    api = ctypes.WinDLL("iphlpapi")
    api.GetIfTable2.argtypes, api.GetIfTable2.restype = [ctypes.POINTER(ctypes.c_void_p)], ctypes.c_uint32
    api.FreeMibTable.argtypes, api.FreeMibTable.restype = [ctypes.c_void_p], None
    table = ctypes.c_void_p()
    if api.GetIfTable2(ctypes.byref(table)) != 0:
        return None
    try:
        count = ctypes.c_uint32.from_address(table.value).value
        rows = (_IfRow * count).from_address(table.value + 8)           # the rows start 8-byte aligned
        found = []
        for row in rows:
            kind = adapter_kind(row.type, row.flags, row.physical_medium)
            if kind is None:
                continue
            up = row.oper_status == 1
            speed = row.receive_link_speed
            found.append({"id": row.luid, "name": bytes(row.alias).decode("utf-16-le", "replace").split("\0")[0],
                          "kind": kind, "up": up, "rx": row.in_octets, "tx": row.out_octets,
                          # an unknown speed is reported as all ones
                          "link": round(speed / 1e6) if up and 0 < speed < 10 ** 13 else None})
        return found
    finally:
        api.FreeMibTable(table)


class Monitor(object):
    """Turns the byte counters into rates and keeps the history of the sum over all connected adapters."""

    def __init__(self, reader=read_adapters, clock=time.monotonic):
        self._reader, self._clock = reader, clock
        self._lock = threading.Lock()
        self._last = {}                             # id -> (time, rx, tx)
        self._adapters = []
        self._history = collections.deque()         # (time, rx, tx) in Mbit/s
        self._available = os.name == "nt" or reader is not read_adapters

    def sample(self):
        rows = self._reader()
        now = self._clock()
        with self._lock:
            self._available = rows is not None
            adapters, last, total = [], {}, None
            for row in rows or []:
                rx = tx = None
                if row["up"]:
                    old = self._last.get(row["id"])
                    if old and 0 < now - old[0] <= GAP_S:
                        factor = 8 / (now - old[0]) / 1e6
                        # a counter that went backwards means the adapter was restarted
                        rx, tx = max(0, row["rx"] - old[1]) * factor, max(0, row["tx"] - old[2]) * factor
                        total = (rx, tx) if total is None else (total[0] + rx, total[1] + tx)
                    last[row["id"]] = (now, row["rx"], row["tx"])
                adapters.append({"name": row["name"], "kind": row["kind"], "up": row["up"], "link": row["link"],
                                 "rx": rx, "tx": tx})
            self._adapters, self._last = adapters, last
            if total is not None:
                self._history.append((now,) + total)
            self._trim(now)

    def _trim(self, now):
        while self._history and now - self._history[0][0] > HISTORY_S:
            self._history.popleft()

    def state(self):
        """{available, adapters (all, also unplugged ones), history [[age in s, rx, tx]], peak {rx, tx} or None}."""
        with self._lock:
            now = self._clock()
            self._trim(now)
            history = [[round(now - t, 1), round(rx, 3), round(tx, 3)] for t, rx, tx in self._history]
            adapters = [dict(a, rx=None if a["rx"] is None else round(a["rx"], 3),
                             tx=None if a["tx"] is None else round(a["tx"], 3)) for a in self._adapters]
            peak = {"rx": max(h[1] for h in history), "tx": max(h[2] for h in history)} if history else None
            return {"available": self._available, "adapters": adapters, "history": history, "peak": peak}

    def run(self):
        """Background loop. A failed reading must not end it."""
        while True:
            try:
                self.sample()
            except Exception:
                with self._lock:
                    self._available, self._adapters, self._last = False, [], {}
            time.sleep(SAMPLE_S)


class Cached(object):
    """A slow reading that is repeated at most every `age` seconds, and only when somebody asks. While one caller reads,
    the others get the previous value instead of waiting (or starting the same program again)."""

    def __init__(self, read, age, clock=time.monotonic):
        self._read, self._age, self._clock = read, age, clock
        self._lock = threading.Lock()
        self._time, self._value = None, None

    def get(self):
        if self._time is not None and self._clock() - self._time < self._age:
            return self._value
        if not self._lock.acquire(blocking=False):
            return self._value
        try:
            if self._time is None or self._clock() - self._time >= self._age:
                try:
                    self._value = self._read()
                except Exception:
                    self._value = None
                self._time = self._clock()
            return self._value
        finally:
            self._lock.release()


# ---------------------------------------------------------------------------------------------------------------- WLAN
def _number(text):
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    return float(m.group(0).replace(",", ".")) if m else None


def parse_netsh(text):
    """Connected interfaces in the output of `netsh wlan show interfaces` (German or English Windows):
    [{name, ssid, signal (%), band, channel, rx_rate, tx_rate (Mbit/s)}]. Missing values are None."""
    blocks, block = [], None
    for line in text.splitlines():
        key, colon, value = line.partition(":")
        if not colon:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "name":
            block = {"name": value}
            blocks.append(block)
        elif block is None or not value:
            continue
        elif key == "ssid":
            block["ssid"] = value
        elif key == "signal":
            block["signal"] = _number(value)
        elif key in ("kanal", "channel"):
            block["channel"] = _number(value)
        elif key in ("bereich", "band"):
            block["band"] = value
        elif key.startswith(("empfangsrate", "receive rate")):
            block["rx_rate"] = _number(value)
        elif "bertragungsrate" in key or key.startswith("transmit rate"):    # the „Ü“ may arrive garbled
            block["tx_rate"] = _number(value)
    found = []
    for b in blocks:
        if not b.get("ssid") or b.get("signal") is None:
            continue                                                        # not connected
        channel = None if b.get("channel") is None else int(b["channel"])
        band = b.get("band")
        if not band and channel:                                            # older Windows names no band
            band = "2,4 GHz" if channel <= 14 else "5 GHz"
        found.append({"name": b["name"], "ssid": b["ssid"], "signal": int(b["signal"]),
                      "band": band.replace("2.4", "2,4") if band else None, "channel": channel,
                      "rx_rate": b.get("rx_rate"), "tx_rate": b.get("tx_rate")})
    return found


def read_wlan():
    """{networks: [...], error: text or None}."""
    if os.name != "nt":
        return {"networks": [], "error": None}
    program = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "netsh.exe")
    try:
        r = subprocess.run([program, "wlan", "show", "interfaces"], capture_output=True, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return {"networks": [], "error": "WLAN-Angaben gerade nicht lesbar."}
    try:
        text = r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        text = r.stdout.decode("oem", "replace")
    if r.returncode != 0:
        return {"networks": [], "error": "WLAN-Angaben nicht lesbar. Windows verlangt dafür eventuell den Standortzugriff "
                                         "(Einstellungen, Datenschutz und Sicherheit, Standort)."}
    return {"networks": parse_netsh(text), "error": None}


# ------------------------------------------------------------------------------------------------ programs that are online
_ESTABLISHED = 5


def parse_tcp4(table):
    """(remote address, pid) of the established connections in a MIB_TCPTABLE_OWNER_PID."""
    count = struct.unpack_from("<I", table, 0)[0]
    for i in range(count):
        state, _, _, remote, _, pid = struct.unpack_from("<II4s4sII", _row(table, i, 24))
        if state == _ESTABLISHED:
            yield ipaddress.IPv4Address(remote), pid


def parse_tcp6(table):
    """The same for a MIB_TCP6TABLE_OWNER_PID."""
    count = struct.unpack_from("<I", table, 0)[0]
    for i in range(count):
        _, _, _, remote, _, _, state, pid = struct.unpack_from("<16sII16sIIII", _row(table, i, 56))
        if state == _ESTABLISHED:
            yield ipaddress.IPv6Address(remote), pid


def _row(table, i, size):
    return table[4 + i * size:4 + (i + 1) * size]


def top_programs(connections, names, top=TOP):
    """[{name, connections}] of the programs with the most connections into the internet. Not counted: this PC, the home
    network and Tailscale (netz.ip_art)."""
    count = collections.Counter()
    for address, pid in connections:
        if pid and netz.ip_art(address) == netz.INTERNET:
            name = names.get(pid) or "unbekannt"
            count[name[:-4] if name.lower().endswith(".exe") else name] += 1
    ordered = sorted(count.items(), key=lambda x: (-x[1], x[0].lower()))
    return [{"name": n, "connections": c} for n, c in ordered[:top]]


def _tcp_table(family):
    api = ctypes.WinDLL("iphlpapi")
    f = api.GetExtendedTcpTable
    f.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int32, ctypes.c_uint32, ctypes.c_int32,
                  ctypes.c_uint32]
    f.restype = ctypes.c_uint32
    size, buffer = ctypes.c_uint32(0), None
    for _ in range(5):                              # the table can grow between asking for its size and reading it
        result = f(buffer, ctypes.byref(size), 0, family, 4, 0)        # 4: TCP_TABLE_OWNER_PID_CONNECTIONS
        if result == 0 and buffer is not None:
            return buffer.raw
        if result != 122:                           # ERROR_INSUFFICIENT_BUFFER
            break
        size = ctypes.c_uint32(size.value + 1024)
        buffer = ctypes.create_string_buffer(size.value)
    raise OSError("TCP table not readable")


def process_names():
    """{pid: file name} of all processes. A snapshot names also those that cannot be opened without administrator
    rights."""
    class Entry(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32), ("pid", ctypes.c_uint32),
                    ("heap", ctypes.c_size_t), ("module", ctypes.c_uint32), ("threads", ctypes.c_uint32),
                    ("parent", ctypes.c_uint32), ("priority", ctypes.c_int32), ("flags", ctypes.c_uint32),
                    ("file", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes, f.restype = [ctypes.c_void_p, ctypes.POINTER(Entry)], ctypes.c_int32
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = k.CreateToolhelp32Snapshot(2, 0)     # TH32CS_SNAPPROCESS
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return {}
    try:
        entry, names = Entry(), {}
        entry.size = ctypes.sizeof(Entry)
        more = k.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            names[entry.pid] = entry.file
            more = k.Process32NextW(snapshot, ctypes.byref(entry))
        return names
    finally:
        k.CloseHandle(snapshot)


def read_programs():
    """Top programs right now, or None where this cannot be read."""
    if os.name != "nt":
        return None
    connections = list(parse_tcp4(_tcp_table(2))) + list(parse_tcp6(_tcp_table(23)))     # AF_INET, AF_INET6
    return top_programs(connections, process_names())


# ------------------------------------------------------------------------------------------------------------- hints
def hints(adapters, networks):
    """German advice lines for the widget."""
    lines = []
    cable = [a for a in adapters if a["kind"] == ETHERNET]
    if any(a["kind"] == WLAN and a["up"] for a in adapters) and cable and not any(a["up"] for a in cable):
        lines.append("Der Anschluss für ein Netzwerkkabel ist frei, genutzt wird WLAN. Ein Kabel ist meist schneller "
                     "und stabiler.")
    for n in networks:
        if n["signal"] < WEAK_SIGNAL:
            lines.append("Schwaches WLAN-Signal (%d %%). Näher an den Router oder ein Netzwerkkabel nutzen." % n["signal"])
    return lines
