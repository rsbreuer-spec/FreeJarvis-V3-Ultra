/* Run by test_systemwaechter.py with node: the watchdog as a bot in the Zentrale (plugins/systemwaechter/web).
   Nothing opens by itself, a dot shows news until the window has been looked at, a click opens the window. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const code = fs.readFileSync(path.join(__dirname, "..", "plugins", "systemwaechter", "web", "systemwaechter.js"), "utf8");
const tick = () => new Promise((r) => setImmediate(r));
const message = (id, kind) => ({ id, kind, title: "t", text: "x", question: false, time: "10:00" });
const answer = (messages) => ({ ok: true, active: true, measuring: true, values: {}, top: { ram: [] }, done: [], messages });

async function start(first, stored) {
  const page = { reply: first, bots: [], states: [], widgets: [], shown: [], toasts: [], open: false, timer: null, cleared: false };
  const store = stored || new Map();
  const J = {
    api: async () => page.reply,
    el: () => ({ append() {}, appendChild() {}, replaceChildren() {}, addEventListener() {} }),
    toast: (text) => page.toasts.push(text),
    widgetAnmelden: (id, title, fn, options) => page.widgets.push({ id, options }),
    widgetZeigen: (id, near) => { page.shown.push({ id, near }); page.open = true; },
    botAnmelden: (o) => { page.bots.push(o); return { setzen: (s) => page.states.push(s) }; },
  };
  vm.runInNewContext(code, {
    window: { Jarvis: J },
    document: { hidden: false, head: { appendChild() {} }, getElementById: () => null,
      querySelector: (s) => (page.open && s === "#w-systemwaechter:not(.zu)" ? {} : null) },
    localStorage: { getItem: (k) => store.get(k) || null, setItem: (k, v) => store.set(k, v) },
    setInterval: (fn) => { page.timer = fn; return 1; },
    clearInterval: () => { page.cleared = true; },
  });
  await tick();
  page.dot = () => page.states[page.states.length - 1].punkt;
  page.line = () => page.states[page.states.length - 1].zeile;
  page.next = async (reply) => { page.reply = reply; page.timer(); await tick(); };
  page.store = store;
  return page;
}

// The window: all drives (C: first and marked, a low one in the warning colour), CPU, RAM, GPU, graphics memory and
// network, read again and again while it is open
async function windowContent() {
  const el = (tag, attrs, text) => ({
    cls: (attrs && attrs.class) || "", own: text == null ? "" : String(text), children: [], style: {}, hidden: false,
    append(...x) { this.children.push(...x); }, appendChild(x) { this.children.push(x); return x; },
    replaceChildren(...x) { this.children = x; this.own = ""; }, addEventListener() {},
    set textContent(v) { this.own = String(v); this.children = []; },
    get textContent() { return [this.own].concat(this.children.map((c) => c.textContent)).filter(Boolean).join("|"); },
  });
  const status = Object.assign(answer([]), { values: { cpu: 12, ram_free: 2.5, ram_total: 31.6,
    gpu: { load: 7, used_mb: 15360, total_mb: 16384 } } });
  const replies = {
    "/api/plugin/systemwaechter/status": status,
    "/api/einstellungen": { ok: true, werte: { systemwaechter_platte_gb: 60 } },
    "/api/system": { ok: true, laufwerke: [{ name: "D:", frei: 263, gesamt: 492, belegt: 47, knapp: false },
      { name: "C:", frei: 58, gesamt: 439, belegt: 87, knapp: false },
      { name: "E:", frei: 12, gesamt: 477, belegt: 97, knapp: true }] },
    "/api/netzwerk": { ok: true, adapters: [{ name: "WLAN", rx: 12.5, tx: 0.5 }, { name: "Ethernet", rx: null, tx: null }],
      wlan: [{ signal: 88 }] },
  };
  let fn = null;
  const jobs = [];
  const J = { api: async (path) => replies[path], el, widgetAnmelden: (id, title, f) => { fn = f; }, widgetZeigen() {},
    botAnmelden: () => ({ setzen() {} }) };
  vm.runInNewContext(code, { window: { Jarvis: J }, localStorage: { getItem: () => null, setItem() {} },
    document: { hidden: false, head: { appendChild() {} }, querySelector: () => null },
    setInterval: () => 1, clearInterval() {} });
  await tick();
  const box = el("div");
  fn(box, { signal: { aborted: false, addEventListener() {} }, jede: (job, ms) => { jobs.push(ms); job(); } });
  await tick();
  await tick();
  const part = (cls) => box.children.find((c) => c.cls === cls);
  assert.strictEqual(part("sw-werte").textContent,
    "CPU|12 %|RAM frei|2,5 / 31,6 GB|GPU-Last|7 %|VRAM frei|1 / 16 GB|Netz ↓|12,5 Mbit/s|Netz ↑|0,5 Mbit/s");
  assert.strictEqual(part("sw-netz").textContent, "WLAN · Ethernet · WLAN-Signal 88 %");
  const rows = part("sw-laufwerke").children.slice(1);
  assert.deepStrictEqual(rows.map((r) => r.cls), ["sw-lw haupt knapp", "sw-lw", "sw-lw knapp"]);
  assert.strictEqual(rows[0].textContent, "C: wenig Platz|58 GB frei|381 GB belegt von 439 GB");
  assert.strictEqual(rows[0].children[1].children[0].style.width, "87%");
  assert.deepStrictEqual(jobs.sort(), [3000, 5000]);
}

(async () => {
  const p = await start(answer([]));
  // Registered as a window that only a click opens; loading opens nothing and says nothing
  assert.strictEqual(p.widgets.length, 1);
  assert.strictEqual(p.widgets[0].options.aufKlick, true);
  assert.strictEqual(p.bots.length, 1);
  assert.deepStrictEqual([p.shown.length, p.dot(), p.line()], [0, "", "Alles ruhig."]);

  await p.next(answer([message("a", "tipp")]));
  assert.deepStrictEqual([p.dot(), p.line()], ["#ffffff", "1 neue Meldung"]);
  await p.next(answer([message("a", "tipp"), message("b", "problem")]));
  assert.deepStrictEqual([p.dot(), p.line()], ["#ffc65d", "2 neue Meldungen"]);
  assert.deepStrictEqual([p.shown.length, p.toasts.length, p.bots.length], [0, 0, 1]);

  // A short failure keeps the dot
  const before = p.states.length;
  await p.next({ ok: false });
  assert.strictEqual(p.states.length, before);

  // The click opens the window next to the bot; the messages are then seen
  p.bots[0].klick({ x: 10, y: 20, r: 24 });
  await tick();                                              // the click asks the server itself
  await p.next(answer([message("a", "tipp"), message("b", "problem")]));
  assert.strictEqual(p.shown[0].id, "systemwaechter");
  assert.strictEqual(p.shown[0].near.x, 10);
  assert.deepStrictEqual([p.dot(), p.line()], ["", "2 offene Meldungen"]);

  // Seen stays seen after a reload; a new one lights the dot again
  const again = await start(answer([message("a", "tipp"), message("b", "problem")]), p.store);
  assert.strictEqual(again.dot(), "");
  await again.next(answer([message("c", "problem")]));
  assert.strictEqual(again.dot(), "#ffc65d");

  await windowContent();

  // A paired device without the PC right gets no bot
  const device = await start({ ok: false, _status: 403 });
  assert.deepStrictEqual([device.bots.length, device.cleared], [0, true]);
})().catch((e) => { console.error(e); process.exit(1); });
