/* Systemwächter plugin for Project FreeJarvis (Project FreeJarvis © Max Kröner, PolyForm Noncommercial 1.0.0) */
/* The watchdog in the Zentrale: a bot that circles the orb (app/bots-umlauf.js). A click on it opens the window
   „Systemwächter“ (app/widgets.js): current values, messages with „Ja, machen“ / „Nein, lassen“, all drives and what
   was done. Drives and network come from the same routes as the widgets „System“ and „Netzwerk“.
   Nothing opens by itself: a dot on the bot shows that there is a message the user has not looked at yet. Only the click
   here answers a question. All text per textContent. */
"use strict";
(function () {
  const J = window.Jarvis;
  if (!J || !J.widgetAnmelden || !J.botAnmelden) return;     // only the Zentrale has widgets and bots
  const ID = "systemwaechter", STATUS = "/api/plugin/systemwaechter/status", ANSWER = "/api/plugin/systemwaechter/antwort";
  const SEEN = "systemwaechter-gesehen", PROBLEM = "#ffc65d", TIP = "#ffffff";       // PROBLEM: --warn
  const views = new Set();
  let latest = null, loading = false, timer = 0, bot = null;

  const zahl = (n) => n.toLocaleString("de-DE", { maximumFractionDigits: 1 });
  const gb = (mb) => zahl(mb / 1024) + " GB";

  // ------------------------------------------------------------------ the bot and its dot
  function seen() { try { return JSON.parse(localStorage.getItem(SEEN)) || []; } catch (e) { return []; } }
  const lookedAt = () => !!document.querySelector("#w-" + ID + ":not(.zu)");
  function mark(r) {
    if (!bot) {
      bot = J.botAnmelden({ id: "plugin:" + ID, name: "Systemwächter", abzeichen: "PC", farbe: "#2ee6c5", form: "auge",
        rolle: "Beobachtet Prozessor, Speicher, Grafikkarte, Laufwerke und Netzwerk.",
        klick: (neben) => { J.widgetZeigen(ID, neben); if (latest) mark(latest); load(); } });
    }
    if (!r.ok) return;                                        // no answer right now: the dot stays as it is
    let old = seen();
    if (lookedAt()) {
      old = old.concat(r.messages.map((m) => m.id).filter((id) => !old.includes(id))).slice(-50);
      try { localStorage.setItem(SEEN, JSON.stringify(old)); } catch (e) { /* private window */ }
    }
    const fresh = r.messages.filter((m) => !old.includes(m.id)), open = r.messages.length;
    bot.setzen({
      punkt: !fresh.length ? "" : fresh.some((m) => m.kind === "problem") ? PROBLEM : TIP,
      zeile: !r.active ? "Ausgeschaltet." : fresh.length ? (fresh.length === 1 ? "1 neue Meldung" : fresh.length + " neue Meldungen")
        : open ? (open === 1 ? "1 offene Meldung" : open + " offene Meldungen") : "Alles ruhig.",
    });
    const title = document.querySelector("#w-" + ID + " .fenster-kopf h3");
    if (title) title.textContent = "Systemwächter" + (open ? " (" + open + ")" : "");
  }

  async function load() {
    if (loading) return;
    loading = true;
    const r = await J.api(STATUS);
    loading = false;
    latest = r;
    if (r._status === 403) clearInterval(timer);             // a paired device without the PC right: no bot
    else mark(r);
    for (const view of views) view(r);
  }

  // ------------------------------------------------------------------ widget
  function widget(box, f) {
    const values = J.el("div", { class: "sw-werte" }), network = J.el("small", { class: "sw-netz" });
    const messages = J.el("div", { class: "sw-meldungen" }), quiet = J.el("small", { class: "sw-ruhe" });
    const drives = J.el("div", { class: "sw-laufwerke" }), done = J.el("div", { class: "sw-erledigt" });
    const top = J.el("div", { class: "sw-top" });
    box.append(values, network, messages, quiet, drives, done, top);
    let shown = "", limit = 0;                                 // limit: the user's warning threshold for C: (GB)

    const tile = (name) => {
      const s = J.el("span"), b = J.el("b", {}, "–");
      s.append(J.el("small", {}, name), b);
      values.appendChild(s);
      return b;
    };
    const cpu = tile("CPU"), ram = tile("RAM frei"), load = tile("GPU-Last"), vram = tile("VRAM frei");
    const down = tile("Netz ↓"), up = tile("Netz ↑");

    function button(text, klasse, message, yes) {
      const b = J.el("button", { type: "button", class: "knopf klein" + (klasse ? " " + klasse : "") }, text);
      b.addEventListener("click", async () => {
        const all = b.parentElement.querySelectorAll("button");
        all.forEach((x) => { x.disabled = true; });
        if (yes && message.question) b.textContent = "Läuft …";
        const r = await J.api(ANSWER, { id: message.id, ja: yes });
        J.toast(r.ok ? r.text : (r.fehler || "Das hat nicht geklappt."), !r.ok, 6000);
        shown = "";
        load();
      });
      return b;
    }
    function card(m) {
      const c = J.el("article", { class: "sw-meldung " + (m.kind === "problem" ? "problem" : "tipp") });
      const head = J.el("div", { class: "sw-kopf" }), choice = J.el("div", { class: "sw-wahl" });
      head.append(J.el("strong", {}, (m.kind === "tipp" ? "Tipp: " : "") + m.title), J.el("small", {}, m.time));
      if (m.question) choice.append(button("Ja, machen", "", m, true), button("Nein, lassen", "leer", m, false));
      else choice.append(button("Verstanden", "leer", m, false));
      c.append(head, J.el("p", {}, m.text), choice);
      return c;
    }
    function part(element, title, rows) {
      element.replaceChildren();
      if (!rows.length) return;
      const list = J.el("ul");
      for (const [left, right] of rows) {
        const li = J.el("li");
        li.append(J.el("span", {}, left), J.el("b", {}, right));
        list.appendChild(li);
      }
      element.append(J.el("small", {}, title), list);
    }

    function drive(l) {
      const main = l.name.toUpperCase() === "C:", low = l.knapp || (main && l.frei < limit);
      const row = J.el("div", { class: "sw-lw" + (main ? " haupt" : "") + (low ? " knapp" : "") });
      const head = J.el("div", { class: "wert" }), bar = J.el("div", { class: "balken" }), fill = J.el("i");
      head.append(J.el("span", {}, l.name + (low ? " wenig Platz" : "")), J.el("b", {}, zahl(l.frei) + " GB frei"));
      fill.style.width = Math.max(0, Math.min(100, l.belegt)) + "%";
      bar.appendChild(fill);
      row.append(head, bar, J.el("small", {}, zahl(l.gesamt - l.frei) + " GB belegt von " + zahl(l.gesamt) + " GB"));
      return row;
    }
    async function loadDrives() {
      const s = await J.api("/api/system");
      if (f.signal.aborted) return;
      const list = ((s.ok && s.laufwerke) || []).slice().sort((a, b) => (b.name === "C:") - (a.name === "C:"));
      drives.replaceChildren(J.el("small", {}, list.length ? "Laufwerke" : "Laufwerke gerade nicht lesbar."), ...list.map(drive));
    }
    async function loadNetwork() {
      const n = await J.api("/api/netzwerk");
      if (f.signal.aborted) return;
      const adapters = (n.ok && n.adapters) || [];
      const rate = (key) => {
        const known = adapters.filter((a) => a[key] != null);
        return known.length ? zahl(known.reduce((sum, a) => sum + a[key], 0)) + " Mbit/s" : "–";
      };
      down.textContent = rate("rx");
      up.textContent = rate("tx");
      network.textContent = !n.ok ? "Netz gerade nicht lesbar." : !adapters.length ? "Keine aktive Netzwerkverbindung."
        : adapters.map((a) => a.name).concat((n.wlan || []).map((w) => "WLAN-Signal " + w.signal + " %")).join(" · ");
    }

    function view(r) {
      const v = (r.ok && r.values) || {}, g = v.gpu;
      cpu.textContent = v.cpu == null ? "–" : v.cpu + " %";
      ram.textContent = v.ram_free == null ? "–" : zahl(v.ram_free) + " / " + zahl(v.ram_total) + " GB";
      load.textContent = !g || g.load == null ? "–" : g.load + " %";
      vram.textContent = g ? zahl((g.total_mb - g.used_mb) / 1024) + " / " + gb(g.total_mb) : "–";
      if (!r.ok) {
        quiet.hidden = false;
        quiet.textContent = r._status === 403 ? "Nur auf Geräten mit PC-Recht." : "Gerade keine neuen Werte.";
        return;
      }
      const now = JSON.stringify(r.messages);
      if (now !== shown) {                                     // unchanged cards stay, and with them the focus
        shown = now;
        messages.replaceChildren(...r.messages.map(card));
      }
      quiet.hidden = !!r.messages.length;
      quiet.textContent = !r.active ? "Ausgeschaltet (Einstellungen → Systemwächter)."
        : !r.measuring ? "Misst gleich …" : "Alles ruhig. Ich melde mich, wenn etwas ist.";
      done.replaceChildren();
      if (r.done.length) {
        const list = J.el("ul");
        for (const d of r.done.slice(0, 4)) {
          const li = J.el("li");
          li.append(J.el("small", {}, d.time), J.el("span", {}, d.text));
          list.appendChild(li);
        }
        done.append(J.el("small", {}, "Erledigt"), list);
      }
      part(top, "Größte Verbraucher", r.top.ram.slice(0, 4).map((a) => [a.name, zahl(a.ram_gb) + " GB · " + a.cpu + " %"]));
    }

    views.add(view);
    f.signal.addEventListener("abort", () => views.delete(view));
    quiet.textContent = "Misst gleich …";
    if (latest) view(latest);
    J.api("/api/einstellungen").then((s) => {
      if (f.signal.aborted) return;                            // closed meanwhile: no interval may be left behind
      limit = (s.ok && s.werte.systemwaechter_platte_gb) || 0;
      f.jede(loadDrives, 5000);
    });
    f.jede(loadNetwork, 3000);
  }

  document.head.appendChild(J.el("link", { rel: "stylesheet", href: "/plugins/systemwaechter/web/systemwaechter.css" }));
  J.widgetAnmelden(ID, "Systemwächter", widget, { aufKlick: true });
  timer = setInterval(() => { if (!document.hidden) load(); }, 5000);
  load();
})();
