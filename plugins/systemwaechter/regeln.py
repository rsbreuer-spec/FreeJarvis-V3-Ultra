# Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0)
"""When the watchdog speaks up, and about what. Pure logic: the time is passed in, nothing is read or changed.

A finding is a dict {topic, kind ("problem"|"tipp"), title, text, severity, step, action}.
  topic     at most one message per topic and hour
  title     never names a program (it may go to places where program names must not)
  severity  higher is worse; step: this much worse than at the time of a "no" allows to ask again (None: never)
  action    None, {"type": "unload_bonsai"} or {"type": "close_program", "name": ..., "path": ...}
"""
import collections
import uuid

SUSTAIN_S = 120             # a shortage must last this long
RESOLVE_S = 600             # a message disappears after its reason has been gone this long
REPEAT_S = 3600             # at most one message per topic in this time
REJECT_S = 7 * 86400        # a "no" is remembered this long
OFFER_IDLE_S = 600          # the local AI is only offered for unloading after this long without use
FORGET_APP_S = 36 * 3600    # a program not seen for this long starts over
USED_CPU = 5.0              # percent of the whole processor: a program above this is "in use"
SMALL_GB = 0.5              # closing a program smaller than this is not worth a question
BUSY_CPU = 3.0              # for a RAM shortage only quiet programs are offered


def number(value, digits=1):
    return ("%.*f" % (digits, value)).replace(".", ",")


def duration(hours):
    if hours >= 48:
        return "%d Tagen" % int(hours // 24)
    if hours >= 2:
        return "%d Stunden" % int(hours)
    return "%d Minuten" % max(1, int(hours * 60))


def action_key(action):
    if not action:
        return ""
    return action["type"] if action["type"] != "close_program" else "close:" + action["path"].lower()


class Sustain(object):
    """For how long a condition has held without a break."""

    def __init__(self):
        self.since = {}

    def seconds(self, key, condition, now):
        if not condition:
            self.since.pop(key, None)
            return 0
        return now - self.since.setdefault(key, now)


class CpuWindow(object):
    def __init__(self):
        self.values = collections.deque()

    def add(self, value, now, window):
        if value is not None:
            self.values.append((now, value))
        while self.values and now - self.values[0][0] > window:
            self.values.popleft()

    def average(self, now, window):
        """The mean of the last `window` seconds, None as long as they are not covered."""
        if not self.values or now - self.values[0][0] < 0.9 * window:
            return None
        return sum(v for _, v in self.values) / len(self.values)


class IdleClock(object):
    """How long the local AI has not been used, from llama-server's activity counters."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.key, self.counters, self.since = None, None, None

    def update(self, key, info, now):
        """key: identifies the running process. Returns idle seconds, None if that cannot be told."""
        if key != self.key:
            self.key, self.counters, self.since = key, None, now
        if info is None:                            # not answering, e.g. still loading
            self.since = now
            return None
        if not info["sleeping"]:
            if info["counters"] is None:            # without --metrics use cannot be seen
                self.since = now
                return None
            if info["busy"] or info["counters"] != self.counters:
                self.since, self.counters = now, info["counters"]
        return now - self.since


class Apps(object):
    """Remembers since when a big program has not been used (in the foreground or busy)."""

    def __init__(self, saved=None):
        self.records = {k: dict(v) for k, v in (saved or {}).items()
                        if isinstance(v, dict) and all(isinstance(v.get(n), (int, float)) for n in ("used", "seen"))}

    def update(self, apps, now, threshold_gb):
        """apps: [{path, ram_gb, cpu, foreground}]; sets app["idle_h"] on the big ones."""
        for app in apps:
            app["idle_h"] = 0.0
            path = (app.get("path") or "").lower()
            if not path:
                continue
            if app["ram_gb"] < threshold_gb:
                self.records.pop(path, None)
                continue
            record = self.records.get(path)
            if record is None or now - record["seen"] > FORGET_APP_S:
                record = self.records[path] = {"used": now, "seen": now}
            if app["foreground"] or app["cpu"] >= USED_CPU:
                record["used"] = now
            record["seen"] = now
            app["idle_h"] = (now - record["used"]) / 3600
        for path in [k for k, v in self.records.items() if now - v["seen"] > FORGET_APP_S]:
            del self.records[path]


def _finding(topic, kind, title, text, severity=0.0, step=None, action=None):
    return {"topic": topic, "kind": kind, "title": title, "text": text, "severity": float(severity), "step": step,
            "action": action}


def _close(app):
    return {"type": "close_program", "name": app["name"], "path": app["path"]}


def _bonsai_question(view, cfg, allows, gains):
    """(action, question) to unload the idle local AI, or (None, ""). gains: "ram" or "vram", only asked if unloading
    would free some of that."""
    b = view.get("bonsai")
    action = {"type": "unload_bonsai"}
    if not b or not b.get("offer_" + gains) or not allows(action):
        return None, ""
    return action, (" Die lokale KI ist seit %s unbenutzt. Soll ich sie entladen? Jarvis nutzt dafür die Funktion "
                    "„Grafikkarte freigeben“ (Cloud-KI: %s)." % (duration(b["idle_s"] / 3600), cfg["cloud_name"]))


def _close_question(apps, cfg, allows, wanted):
    """(action, question) for the first program in `apps` that may be offered for closing, or (None, "")."""
    if not cfg["offer_close"]:
        return None, ""
    for app in apps:
        if app["closable"] and not app["foreground"] and wanted(app) and allows(_close(app)):
            return _close(app), (" Soll ich %s schließen? Es ist gerade nicht im Vordergrund. Ich bitte es nur zu "
                                 "schließen, nach ungespeicherter Arbeit fragt das Programm selbst." % app["name"])
    return None, ""


def _list(apps, text):
    return ", ".join("%s (%s)" % (a["name"], text(a)) for a in apps[:3])


def findings(view, cfg, allows=lambda topic, severity, action: True):
    """view: what the watchdog sees right now (waechter.Watchdog.view). allows(topic, severity, action): False if the
    user has said no to this action."""
    out = []
    apps = view.get("apps") or []
    by_ram = sorted(apps, key=lambda a: -a["ram_gb"])

    free = view.get("ram_free")
    if free is not None and view.get("ram_short_s", 0) >= SUSTAIN_S:
        severity = -free
        ok = lambda action: allows("ram", severity, action)
        text = "Nur noch %s GB Arbeitsspeicher frei." % number(free)
        if by_ram:
            text += " Am meisten brauchen: %s." % _list(by_ram, lambda a: number(a["ram_gb"]) + " GB")
        action, question = _bonsai_question(view, cfg, ok, "ram")
        if not action:
            action, question = _close_question(by_ram, cfg, ok,
                                               lambda a: a["ram_gb"] >= SMALL_GB and a["cpu"] < BUSY_CPU)
        out.append(_finding("ram", "problem", "Arbeitsspeicher knapp", text + question, severity, 1.0, action))

    free = view.get("vram_free")
    if free is not None and view.get("vram_short_s", 0) >= SUSTAIN_S:
        severity = -free
        text = "Der Grafikspeicher ist fast voll: noch %d MB frei." % free
        action, question = _bonsai_question(view, cfg, lambda a: allows("vram", severity, a), "vram")
        if not action:
            text += " Reicht er nicht, lagert Windows in den Arbeitsspeicher aus und alles wird langsamer."
        out.append(_finding("vram", "problem", "Grafikspeicher voll", text + question, severity, 400, action))

    cpu = view.get("cpu_avg")
    if cpu is not None and cpu > cfg["cpu"]:
        busy = sorted(apps, key=lambda a: -a["cpu"])
        text = "Der Prozessor liegt seit %d Minuten im Mittel bei %d %%." % (cfg["cpu_minutes"], round(cpu))
        if busy:
            text += " Am meisten rechnen: %s." % _list(busy, lambda a: "%d %%" % round(a["cpu"]))
        action, question = _close_question(busy[:1], cfg, lambda a: allows("cpu", cpu, a), lambda a: a["cpu"] >= 25)
        out.append(_finding("cpu", "problem", "Prozessor ausgelastet", text + question, cpu, 10, action))

    for drive in view.get("drives") or []:
        if drive["name"].upper() == "C:" and drive["frei"] < cfg["disk_gb"]:
            out.append(_finding("disk:C", "problem", "Laufwerk C: wird voll",
                                "Auf C: sind nur noch %d GB frei. Windows braucht dort Platz für Updates und "
                                "Auslagerung. Ich lösche nichts; räum z. B. Downloads auf oder verschiebe große Dateien."
                                % drive["frei"], -drive["frei"], 5))

    weak = [w for w in view.get("wlan") or [] if w["signal"] < 50]
    if weak:
        signal = min(w["signal"] for w in weak)
        out.append(_finding("wlan", "problem", "WLAN-Signal schwach",
                            "Das WLAN-Signal liegt bei %d %%. Näher an den Router oder ein Netzwerkkabel nutzen." % signal,
                            100 - signal, 20))

    if not cfg["tips"]:
        return out
    if view.get("cable_free"):
        out.append(_finding("ethernet", "tipp", "Netzwerkkabel möglich",
                            "Der Anschluss für ein Netzwerkkabel ist frei, genutzt wird WLAN. Ein Kabel ist meist "
                            "schneller und stabiler."))
    if view.get("usb_shared"):
        wlan, camera = view["usb_shared"]
        out.append(_finding("usb", "tipp", "USB: WLAN und Kamera zusammen",
                            "„%s“ (WLAN) und „%s“ (Kamera) hängen am selben USB-Controller. Wenn Videoanrufe oder das "
                            "Netz stocken, steck eines davon an einen anderen Anschluss, am besten direkt hinten am "
                            "Rechner, und prüf, ob es besser wird." % (wlan, camera)))
    asked = {action_key(f["action"]) for f in out}
    for app in by_ram:
        if action_key(_close(app)) in asked:
            continue                                            # one question about a program is enough
        if app["tippable"] and app["ram_gb"] >= cfg["program_gb"] and app.get("idle_h", 0) >= cfg["idle_h"]:
            topic = "idle:" + app["path"].lower()
            text = ("%s braucht rund %s GB Arbeitsspeicher und wurde seit %s nicht benutzt."
                    % (app["name"], number(app["ram_gb"]), duration(app["idle_h"])))
            action, question = _close_question([app], cfg, lambda a: allows(topic, app["ram_gb"], a), lambda a: True)
            out.append(_finding(topic, "tipp", "Großes Programm ungenutzt", text + question, app["ram_gb"], 1.0, action))
    return out


class Inbox(object):
    """Open messages, the hourly limit per topic, and what the user has said no to."""

    def __init__(self, saved=None):
        saved = saved if isinstance(saved, dict) else {}
        self.posted = {k: v for k, v in (saved.get("posted") or {}).items() if isinstance(v, (int, float))}
        self.rejected = {k: v for k, v in (saved.get("rejected") or {}).items()
                         if isinstance(v, dict) and isinstance(v.get("until"), (int, float))
                         and isinstance(v.get("severity"), (int, float))}
        self.open = {}                                          # topic -> message

    def saved(self, now):
        return {"posted": {k: v for k, v in self.posted.items() if now - v < REPEAT_S and k not in self.open},
                "rejected": {k: v for k, v in self.rejected.items() if now < v["until"]}}

    def _worse(self, topic, severity):
        r = self.rejected.get(topic)
        return bool(r and r.get("step") and severity >= r["severity"] + r["step"])

    def allows(self, topic, severity, action, now):
        """False while the user's "no" to this action still counts. It no longer counts for the same topic once that
        has become clearly worse."""
        key = action_key(action)
        for name, r in self.rejected.items():
            if r.get("action") == key and now < r["until"] and not (name == topic and self._worse(topic, severity)):
                return False
        return True

    def refused(self, key, now):
        return any(r.get("action") == key and now < r["until"] for r in self.rejected.values())

    def update(self, found, now, still_possible=lambda action: True):
        """Takes the current findings. Returns (new messages, closed messages)."""
        new, closed = [], []
        current = {f["topic"]: f for f in found}
        for topic, m in list(self.open.items()):
            f = current.get(topic)
            gone = m["action"] is not None and not still_possible(m["action"])
            if f:
                m["absent"], m["severity"] = None, f["severity"]
                if m["action"] is None and f["action"] is None:
                    m["text"] = f["text"]                       # fresh numbers; an asked question stays as asked
            elif m["absent"] is None:
                m["absent"] = now
            if gone or (m["absent"] is not None and now - m["absent"] >= RESOLVE_S):
                closed.append(self.open.pop(topic))
        for topic, f in current.items():
            if topic in self.open or now - self.posted.get(topic, -REPEAT_S) < REPEAT_S:
                continue
            r = self.rejected.get(topic)
            if r and now < r["until"] and not self._worse(topic, f["severity"]):
                continue
            m = dict(f, id=uuid.uuid4().hex, time=now, absent=None)
            self.open[topic], self.posted[topic] = m, now
            new.append(m)
        return new, closed

    def by_id(self, ident):
        return next((m for m in self.open.values() if m["id"] == ident), None)

    def answer(self, ident, yes, now):
        """Removes the message. A "no" (and "understood" on a message without a question) is remembered."""
        m = self.by_id(ident)
        if m is None:
            return None
        del self.open[m["topic"]]
        if yes and m["action"] is not None:
            self.rejected.pop(m["topic"], None)
        else:
            self.rejected[m["topic"]] = {"until": now + REJECT_S, "severity": m["severity"], "step": m["step"],
                                         "action": action_key(m["action"])}
        return m

    def drop(self, ident):
        m = self.by_id(ident)
        if m is not None:
            del self.open[m["topic"]]
        return m
