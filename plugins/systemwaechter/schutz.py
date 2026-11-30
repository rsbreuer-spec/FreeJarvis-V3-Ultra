# Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""The hard limits of the watchdog: which processes it may end or ask to close. Pure logic, no system calls.

Everything is forbidden unless a rule allows it:
  - Docker, WSL and their virtual machines (customer project) are never touched, neither are their child processes.
  - A process that cannot be assigned safely (no readable program path, system session) is never touched.
  - Windows, security software, browsers, shells, developer tools, password managers and Jarvis itself are never closed.
  - Only two helper programs that Jarvis itself starts may be ended on the watchdog's own account, and only after the
    Jarvis that started them is gone.
"""
import ntpath
import re

# Anything whose name, path or command line matches belongs to Docker or the virtual machines it runs in.
DOCKER_NAME = re.compile(r"docker|containerd|vpnkit|buildkit|^runc|^vmmem|^vmwp|^vmms|^vmcompute|^wsl|^msrdc|kubectl|"
                         r"kubernetes", re.I)
DOCKER_TEXT = re.compile(r"docker|containerd|vpnkit|\\wsl\\|wslservice", re.I)

BROWSERS = frozenset(("chrome", "msedge", "firefox", "brave", "opera", "opera_gx", "vivaldi", "arc"))
# Programs that are never closed (file name without ".exe", lower case).
PROTECTED = BROWSERS | frozenset((
    # Windows
    "system", "registry", "secure system", "memory compression", "smss", "csrss", "wininit", "winlogon", "services",
    "lsass", "lsaiso", "svchost", "fontdrvhost", "dwm", "explorer", "sihost", "taskhostw", "runtimebroker",
    "searchhost", "searchindexer", "startmenuexperiencehost", "shellexperiencehost", "shellhost", "textinputhost",
    "ctfmon", "audiodg", "conhost", "dllhost", "spoolsv", "wmiprvse", "applicationframehost", "systemsettings",
    "taskmgr", "lockapp", "widgets", "phoneexperiencehost",
    # security
    "msmpeng", "mpdefendercoreservice", "nissrv", "securityhealthservice", "securityhealthsystray", "smartscreen",
    # parts of browsers (the browsers above are protected because the Zentrale itself runs in one of them)
    "msedgewebview2", "iexplore",
    # shells, developer tools, servers: they may run anything
    "cmd", "powershell", "pwsh", "windowsterminal", "openconsole", "wt", "bash", "sh", "git", "ssh", "putty", "node",
    "python", "pythonw", "py", "java", "javaw", "claude", "code", "cursor", "devenv",
    # Jarvis and the local AI
    "llama-server", "llama-cli", "whisper-server", "ollama", "ollama app",
    # remote access, network, passwords
    "tailscale", "tailscaled", "tailscale-ipn", "ngrok", "cloudflared", "openvpn", "wireguard",
    "keepass", "keepassxc", "1password", "bitwarden",
))
PROTECTED_PREFIXES = ("tailscale", "keepass", "1password", "bitwarden", "nvidia", "nv", "amd", "radeon", "realtek",
                      "avast", "avg", "avira", "avp", "kaspersky", "norton", "bitdefender", "bdagent", "eset", "ekrn",
                      "malwarebytes", "mbam", "sophos", "mcafee", "windows", "microsoft.", "msi")

WHISPER = "Whisper"
PHONON = "Phonon"
HELPER_MIN_AGE = 120            # seconds: a helper that has just been started is left alone


def stem(name):
    name = (name or "").strip().lower()
    return name[:-4] if name.endswith(".exe") else name


def norm(path):
    return ntpath.normcase(ntpath.normpath(path)) if path else ""


class Snapshot(object):
    """One look at the running processes. procs: objects with pid, parent, name, created (unix time), session.
    path_of / command_of: functions(proc) -> text or None, only asked when a rule needs them."""

    def __init__(self, procs, path_of, command_of, own_pid, own_session, windows_dir, now, whisper_path="",
                 worker_path=""):
        self.procs = list(procs)
        self.by_pid = {p.pid: p for p in self.procs}
        self.path_of, self.command_of = path_of, command_of
        self.own_pid, self.own_session, self.now = own_pid, own_session, now
        self.windows_dir = norm(windows_dir)
        self.whisper_path, self.worker_path = norm(whisper_path), norm(worker_path)
        self._own = None

    def parent_of(self, proc):
        """The running parent, or None. A "parent" younger than its child only reuses the number of a dead one."""
        parent = self.by_pid.get(proc.parent)
        if parent is None or parent.pid == proc.pid or parent.created > proc.created:
            return None
        return parent

    def chain(self, proc):
        """The process and its living ancestors."""
        seen = set()
        while proc is not None and proc.pid not in seen and len(seen) < 30:
            seen.add(proc.pid)
            yield proc
            proc = self.parent_of(proc)

    def own_family(self):
        """PIDs of this Jarvis: itself, its ancestors and everything it has started."""
        if self._own is None:
            me = self.by_pid.get(self.own_pid)
            own = {self.own_pid} | {p.pid for p in self.chain(me)} if me else {self.own_pid}
            for p in self.procs:
                if any(a.pid == self.own_pid for a in self.chain(p)):
                    own.add(p.pid)
            self._own = own
        return self._own


def is_docker(proc, snap):
    """True for Docker, WSL and everything they have started."""
    for p in snap.chain(proc):
        if DOCKER_NAME.search(p.name or ""):
            return True
        path = snap.path_of(p)
        if path and DOCKER_TEXT.search(path):
            return True
    command = snap.command_of(proc)
    return bool(command and DOCKER_TEXT.search(command))


def close_block(proc, snap):
    """Why this program must not be asked to close, or "" if it may be (after the user's click)."""
    if proc.pid <= 4:
        return "System"
    if is_docker(proc, snap):
        return "Docker"
    name = stem(proc.name)
    if name in PROTECTED or name.startswith(PROTECTED_PREFIXES):
        return "geschützt"
    if proc.pid in snap.own_family():
        return "Jarvis"
    if proc.session == 0 or proc.session != snap.own_session:
        return "Dienst oder anderer Benutzer"
    path = norm(snap.path_of(proc))
    if not path or not ntpath.isabs(path):
        return "nicht sicher zuzuordnen"
    if not snap.windows_dir or path.startswith(snap.windows_dir + "\\"):
        return "Windows"
    if stem(ntpath.basename(path)) != name:
        return "nicht sicher zuzuordnen"
    return ""


def _is_whisper(proc, snap):
    if stem(proc.name) != "whisper-server" or not snap.whisper_path or norm(snap.path_of(proc)) != snap.whisper_path:
        return False
    command = " %s " % (snap.command_of(proc) or "")
    # exactly the way jarvis/module/hoeren.py starts it
    return all(part in command for part in (" -ng ", " -t ", " --host 127.0.0.1 ", " --port "))


def _is_phonon(proc, snap):
    if stem(proc.name) not in ("python", "pythonw") or not snap.worker_path:
        return False
    command = (snap.command_of(proc) or "").replace("/", "\\").lower()
    # exactly the way jarvis/kern/phonon.py starts it: python -I <this installation>\...\phonon_worker.py
    return re.search(r'\s"?-i"?\s+"?' + re.escape(snap.worker_path) + r'"?(\s|$)', command) is not None


def helper_kind(proc, snap):
    """"Whisper" or "Phonon" if this is a left over helper of this Jarvis installation that may be ended, else None:
    exact program and command line, started a while ago, and the process that started it no longer runs."""
    if proc.pid <= 4 or proc.session != snap.own_session or snap.now - proc.created < HELPER_MIN_AGE:
        return None
    if snap.parent_of(proc) is not None or proc.pid in snap.own_family():
        return None
    kind = WHISPER if _is_whisper(proc, snap) else PHONON if _is_phonon(proc, snap) else None
    return None if kind is None or is_docker(proc, snap) else kind
