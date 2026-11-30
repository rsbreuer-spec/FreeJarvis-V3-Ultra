# Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""What the watchdog reads from Windows, and the only two things it can do to a process (ask its windows to close,
end it). No extra packages. The process list is one system call and starts no program; only nvidia-smi and netsh are
programs, and both are asked rarely. Reads no files. Elsewhere than Windows everything answers "unknown"."""
import ctypes
import json
import os
import shutil
import subprocess
import time

from jarvis.kern import netstats, netz, systemwerte

WINDOWS = os.name == "nt"
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_EPOCH = 11644473600                        # seconds between 1601 (Windows) and 1970 (Unix)
_QUERY_LIMITED, _TERMINATE, _SYNCHRONIZE = 0x1000, 0x0001, 0x00100000
_WM_CLOSE, _GW_OWNER = 0x0010, 4
_LENGTH_MISMATCH = 0xC0000004


class Proc(object):
    __slots__ = ("pid", "parent", "name", "created", "cpu", "ram", "session")

    def __init__(self, pid, parent, name, created, cpu=0.0, ram=0, session=1):
        self.pid, self.parent, self.name, self.created = pid, parent, name, created
        self.cpu, self.ram, self.session = cpu, ram, session     # cpu: seconds used so far, ram: private bytes in memory


class _Text(ctypes.Structure):
    """UNICODE_STRING."""
    _fields_ = [("length", ctypes.c_uint16), ("maximum", ctypes.c_uint16), ("buffer", ctypes.c_void_p)]


class _ProcessInfo(ctypes.Structure):
    """The beginning of SYSTEM_PROCESS_INFORMATION (winternl.h)."""
    _fields_ = [
        ("next", ctypes.c_uint32), ("threads", ctypes.c_uint32), ("private_ws", ctypes.c_int64),
        ("hard_faults", ctypes.c_uint32), ("threads_high", ctypes.c_uint32), ("cycles", ctypes.c_uint64),
        ("created", ctypes.c_int64), ("user", ctypes.c_int64), ("kernel", ctypes.c_int64), ("name", _Text),
        ("priority", ctypes.c_int32), ("pid", ctypes.c_void_p), ("parent", ctypes.c_void_p),
        ("handles", ctypes.c_uint32), ("session", ctypes.c_uint32),
    ]


def unix_time(filetime):
    return filetime / 1e7 - _EPOCH


def parse_processes(address):
    """[Proc] from the buffer NtQuerySystemInformation(SystemProcessInformation) filled, without the idle process."""
    found = []
    while True:
        e = _ProcessInfo.from_address(address)
        pid = e.pid or 0
        if pid:
            name = ctypes.wstring_at(e.name.buffer, e.name.length // 2) if e.name.buffer else ""
            found.append(Proc(pid, e.parent or 0, name, unix_time(e.created), (e.user + e.kernel) / 1e7,
                              max(0, e.private_ws), e.session))
        if not e.next:
            return found
        address += e.next


def _kernel():
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(ctypes.c_int64)] * 4
    k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    return k


class System(object):
    """The watchdog's only door to the computer; the tests put a fake in its place."""
    own_pid = os.getpid()
    windows_dir = os.environ.get("SystemRoot") or r"C:\Windows"

    def __init__(self):
        self._paths, self._commands = {}, {}            # (pid, created) -> text; both never change for a process
        self._own_session = None
        self.network = netstats.Monitor()

    # ------------------------------------------------------------------ whole computer
    def cpu(self):
        return systemwerte.cpu_prozent()

    def ram(self):
        """(total, free) in GB, or None."""
        return systemwerte.ram_gb()

    def drives(self):
        return systemwerte.laufwerke()

    def network_state(self):
        self.network.sample()
        return self.network.state()

    def wlan(self):
        return netstats.read_wlan()["networks"]

    def gpu(self):
        """{load (%), used_mb, total_mb, temperature} of the first NVIDIA card, or None."""
        program = shutil.which("nvidia-smi") or os.path.join(self.windows_dir, "System32", "nvidia-smi.exe")
        try:
            r = subprocess.run([program, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, timeout=10, creationflags=_FLAGS)
        except (OSError, subprocess.SubprocessError):
            return None
        return parse_gpu(r.stdout.decode("utf-8", "replace")) if r.returncode == 0 else None

    def llama(self, port):
        """{sleeping, counters (None without --metrics), busy} of the llama-server on this PC, None if it does not
        answer. Only /props and /metrics are asked: /slots would keep the model in the graphics card for ever."""
        def read(path):
            status, _, data = netz.anfrage("http://127.0.0.1:%d%s" % (int(port), path), erlaubt=(netz.PC,), zeit=2,
                                           grenze=1_000_000)
            if status != 200:
                raise ValueError("HTTP %d" % status)
            return data.decode("utf-8", "replace")
        try:
            sleeping = bool(json.loads(read("/props")).get("is_sleeping"))
        except Exception:
            return None
        result = {"sleeping": sleeping, "counters": None, "busy": False}
        if not sleeping:
            try:
                result.update(parse_metrics(read("/metrics")))
            except Exception:
                pass
        return result

    # ------------------------------------------------------------------ processes
    def processes(self):
        if not WINDOWS:
            return []
        nt = ctypes.WinDLL("ntdll")
        f = nt.NtQuerySystemInformation
        f.argtypes = [ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        f.restype = ctypes.c_uint32
        size = 1 << 20
        for _ in range(6):
            buffer, needed = ctypes.create_string_buffer(size), ctypes.c_uint32(0)
            status = f(5, buffer, size, ctypes.byref(needed))
            if status == 0:
                found = parse_processes(ctypes.addressof(buffer))
                alive = {(p.pid, p.created) for p in found}
                for cache in (self._paths, self._commands):          # the click and the background loop both look
                    for key in [k for k in list(cache) if k not in alive]:
                        cache.pop(key, None)
                return found
            if status != _LENGTH_MISMATCH:
                break
            size = max(size * 2, needed.value + (1 << 16))
        return []

    def own_session(self):
        if self._own_session is None:
            if not WINDOWS:
                return 1
            session = ctypes.c_uint32(0)
            ok = _kernel().ProcessIdToSessionId(self.own_pid, ctypes.byref(session))
            self._own_session = session.value if ok else -1
        return self._own_session

    def path(self, proc):
        """Full program path, or None (protected processes cannot be opened without administrator rights)."""
        if not WINDOWS:
            return None
        return self._asked_once(self._paths, proc, _image)

    def command_line(self, proc):
        """Command line, only used to recognise a program. It can hold secrets: never stored, shown or sent."""
        if not WINDOWS:
            return None
        return self._asked_once(self._commands, proc, lambda k, handle: _command(handle))

    @staticmethod
    def _asked_once(cache, proc, read):
        key = (proc.pid, proc.created)
        try:
            return cache[key]
        except KeyError:
            pass
        k, text = _kernel(), None
        handle = k.OpenProcess(_QUERY_LIMITED, False, proc.pid)
        if handle:
            try:
                if _same_process(k, handle, proc):
                    text = read(k, handle)
            finally:
                k.CloseHandle(handle)
        cache[key] = text
        return text

    def foreground_pid(self):
        if not WINDOWS:
            return None
        u = _user()
        window = u.GetForegroundWindow()
        if not window:
            return None
        pid = ctypes.c_uint32(0)
        u.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value or None

    def windows(self):
        """{pid: [handles of its visible main windows]}."""
        if not WINDOWS:
            return {}
        u, found = _user(), {}

        @ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p)
        def each(window, _):
            if u.IsWindowVisible(window) and not u.GetWindow(window, _GW_OWNER) and u.GetWindowTextLengthW(window):
                pid = ctypes.c_uint32(0)
                u.GetWindowThreadProcessId(window, ctypes.byref(pid))
                found.setdefault(pid.value, []).append(window)
            return 1
        u.EnumWindows(each, None)
        return found

    def close_windows(self, handles):
        """Asks windows to close, like a click on their X: the program may ask to save first."""
        u = _user()
        return sum(1 for h in handles if u.PostMessageW(h, _WM_CLOSE, None, None))

    def terminate(self, proc, path):
        """Ends exactly this process: the one with this number, start time and program. True if it is gone."""
        if not WINDOWS or not path:
            return False
        k = _kernel()
        handle = k.OpenProcess(_QUERY_LIMITED | _TERMINATE | _SYNCHRONIZE, False, proc.pid)
        if not handle:
            return False
        try:
            # the handle stays open from the check to the end, so the number cannot move to another process meanwhile
            if not _same_process(k, handle, proc) or os.path.normcase(_image(k, handle) or "") != os.path.normcase(path):
                return False
            if not k.TerminateProcess(handle, 1):
                return False
            return k.WaitForSingleObject(handle, 5000) == 0
        finally:
            k.CloseHandle(handle)

    def sleep(self, seconds):
        time.sleep(seconds)

    # ------------------------------------------------------------------ USB
    def usb_devices(self):
        """[{kind: "netz"|"kamera", name, controller}] of the plugged in network adapters and cameras on USB."""
        if not WINDOWS:
            return []
        c = ctypes.WinDLL("cfgmgr32")
        found = []
        for kind, guid in (("netz", "{4d36e972-e325-11ce-bfc1-08002be10318}"),
                           ("kamera", "{ca3e7ab9-b4c3-4ae6-8251-579ef933890f}"),
                           ("kamera", "{6bdd1fc6-810f-11d0-bec7-08002be2092f}")):
            flags = 0x200 | 0x100                           # of this class, plugged in
            size = ctypes.c_uint32(0)
            if c.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), guid, flags) or size.value < 2:
                continue
            ids = ctypes.create_unicode_buffer(size.value)
            if c.CM_Get_Device_ID_ListW(guid, ids, size.value, flags):
                continue
            for device in ids[:].split("\0"):
                if not device.upper().startswith("USB\\"):
                    continue
                node = ctypes.c_uint32(0)
                if c.CM_Locate_DevNodeW(ctypes.byref(node), device, 0):
                    continue
                name = _device_text(c, node, 0x0D) or _device_text(c, node, 0x01)
                controller = _controller(c, node)
                if name and controller:
                    found.append({"kind": kind, "name": name, "controller": controller})
        return found


def _user():
    u = ctypes.WinDLL("user32")
    w = ctypes.c_void_p
    u.GetForegroundWindow.restype = w
    u.GetWindowThreadProcessId.argtypes = [w, ctypes.POINTER(ctypes.c_uint32)]
    u.IsWindowVisible.argtypes = [w]
    u.GetWindow.argtypes, u.GetWindow.restype = [w, ctypes.c_uint32], w
    u.GetWindowTextLengthW.argtypes = [w]
    u.PostMessageW.argtypes = [w, ctypes.c_uint32, w, w]
    return u


def _same_process(k, handle, proc):
    times = [ctypes.c_int64() for _ in range(4)]
    if not k.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
        return False
    return abs(unix_time(times[0].value) - proc.created) < 0.001


def _image(k, handle):
    buffer, size = ctypes.create_unicode_buffer(32768), ctypes.c_uint32(32768)
    return buffer.value if k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else None


def _command(handle):
    nt = ctypes.WinDLL("ntdll")
    f = nt.NtQueryInformationProcess
    f.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    f.restype = ctypes.c_uint32
    size, needed = 70000, ctypes.c_uint32(0)
    buffer = ctypes.create_string_buffer(size)
    if f(handle, 60, buffer, size, ctypes.byref(needed)) != 0:      # ProcessCommandLineInformation
        return None
    text = _Text.from_buffer(buffer)
    return ctypes.wstring_at(text.buffer, text.length // 2) if text.buffer else ""


def _device_text(c, node, which):
    buffer, size = ctypes.create_unicode_buffer(256), ctypes.c_uint32(512)
    if c.CM_Get_DevNode_Registry_PropertyW(node, which, None, buffer, ctypes.byref(size), 0):
        return ""
    return buffer.value


def _controller(c, node):
    """Instance id of the USB host controller (the first PCI device above), or ""."""
    for _ in range(12):
        parent = ctypes.c_uint32(0)
        if c.CM_Get_Parent(ctypes.byref(parent), node, 0):
            return ""
        ident = ctypes.create_unicode_buffer(512)
        if c.CM_Get_Device_IDW(parent, ident, 512, 0):
            return ""
        if ident.value.upper().startswith("PCI\\"):
            return ident.value.upper()
        node = parent
    return ""


# ---------------------------------------------------------------------------------------------------------------- parse
def parse_gpu(text):
    def number(value):
        try:
            return int(float(value))
        except ValueError:
            return None                                 # "[N/A]"
    try:
        load, used, total, temperature = [number(x.strip()) for x in text.strip().splitlines()[0].split(",")]
    except (ValueError, IndexError):
        return None
    if used is None or not total:
        return None
    return {"load": load, "used_mb": used, "total_mb": total, "temperature": temperature}


def parse_metrics(text):
    """{counters, busy} from llama-server's /metrics. The counters change exactly when it has worked on a request."""
    values = dict(line.split()[:2] for line in text.splitlines()
                  if line.startswith("llamacpp:") and len(line.split()) >= 2)
    counters = tuple(values.get("llamacpp:" + n)
                     for n in ("prompt_tokens_total", "tokens_predicted_total", "n_decode_total"))
    return {"counters": counters if any(c is not None for c in counters) else None,
            "busy": float(values.get("llamacpp:requests_processing") or 0) > 0}
