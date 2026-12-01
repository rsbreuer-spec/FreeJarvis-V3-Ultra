/* Run by test_leitstand.py with node: the Leitstand in the Zentrale (plugins/leitstand/web/leitstand.js) on a tiny fake
   page. Dock entry with counter, project cards (needs-you first is the server's job; the filter here), decisions
   highlighted, tool bots that come and go, and every text only as textContent. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const code = fs.readFileSync(path.join(__dirname, "..", "plugins", "leitstand", "web", "leitstand.js"), "utf8");
assert(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(code), "only textContent");
const tick = () => new Promise((r) => setImmediate(r));

class El {
  constructor(tag, attrs) {
    this.tag = tag; this.children = []; this.attrs = {}; this.hidden = false; this.style = {}; this.dataset = {};
    this.listeners = {}; this._text = ""; this.parent = null;
    const self = this;
    this.classList = { toggle(k, an) { const s = new Set((self.attrs.class || "").split(" ").filter(Boolean)); if (an) s.add(k); else s.delete(k); self.attrs.class = [...s].join(" "); },
      contains(k) { return (self.attrs.class || "").split(" ").includes(k); } };
    for (const [k, v] of Object.entries(attrs || {})) if (v !== false && v != null) this.setAttribute(k, v === true ? "" : String(v));
  }
  setAttribute(k, v) { this.attrs[k] = v; if (k === "hidden") this.hidden = true; if (k.startsWith("data-")) this.dataset[k.slice(5)] = v; }
  getAttribute(k) { return this.attrs[k]; }
  get className() { return this.attrs.class || ""; }
  set textContent(t) { this.children = []; this._text = String(t); }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(" "); }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  append(...cs) { for (const c of cs) this.appendChild(typeof c === "string" ? text(c) : c); }
  replaceChildren(...cs) { this.children = []; this._text = ""; this.append(...cs); }
  insertBefore(c, vor) { c.parent = this; const i = this.children.indexOf(vor); if (i < 0) this.children.push(c); else this.children.splice(i, 0, c); }
  getBoundingClientRect() { return { left: 600, top: 840, width: 48, height: 48 }; }
  addEventListener(n, fn) { (this.listeners[n] = this.listeners[n] || []).push(fn); }
  async click() { for (const fn of this.listeners.click || []) await fn(); }
  all() { return this.children.flatMap((c) => [c].concat(c.all ? c.all() : [])); }
  querySelectorAll(sel) { return this.all().filter((e) => matches(e, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function text(t) { return { textContent: String(t), all: () => [] }; }
function matches(e, sel) {
  if (!e.attrs) return false;
  if (sel.startsWith(".")) return (e.attrs.class || "").split(" ").includes(sel.slice(1));
  const a = sel.match(/^(\w+)\[(\w[\w-]*)="([^"]*)"\]$/);
  if (a) return e.tag === a[1] && e.attrs[a[2]] === a[3];
  return e.tag === sel;
}
function findText(root, t) { return root.all().filter((e) => e.attrs && e._text === t); }

const projekt = (name, mehr) => Object.assign({ name, braucht_dich: false, aktiv: false, zeit: "10:00", werkzeuge: [],
  entscheidungen: [], pruefungen: [], verlauf: [], frueher: null }, mehr);
const werkzeug = (id, zustand, mehr) => Object.assign({ id, werkzeug: "claude-code", name: "Claude Code", bezeichnung: "",
  zustand, zustand_text: zustand, aufgabe: "Aufgabe " + id, text: "", grund: "", naechste: [], zusammenfassung: "",
  seit: "09:00", zuletzt: "10:00" }, mehr);
const BOESE = "<img src=x onerror=alert(1)>";
const status = (projekte, mehr) => Object.assign({ ok: true, an: true, bots: false, stand: Math.random(), offen: 0, wartend: 0,
  arbeitend: 0, verbunden: true, projekte }, mehr);

(async () => {
  const dock = new El("nav", { class: "dock" });
  const einst = new El("a", { href: "/einstellungen.html" });
  dock.append(new El("button", { "data-ziel": "chat" }), einst);
  const page = { reply: status([]), widgets: {}, shown: [], bots: [], removed: [], calls: [], timer: null };
  const J = {
    api: async (pfad, daten) => { page.calls.push([pfad, daten]); return pfad.endsWith("/erledigt") ? { ok: true } : page.reply; },
    el: (tag, attrs, t) => { const e = new El(tag, attrs); if (t !== undefined) e.textContent = t; return e; },
    icon: (n) => new El("svg", { class: "ic", "data-icon": n }),
    mitIcon: (tag, attrs, n, t) => { const e = new El(tag, attrs); e.appendChild(new El("svg", { "data-icon": n })); if (t) e.appendChild(J.el("span", {}, t)); return e; },
    toast: () => {},
    widgetAnmelden: (id, titel, fn, o) => { page.widgets[id] = { fn, o }; },
    widgetZeigen: (id, neben) => { page.shown.push(id); page.neben = neben; },
    botAnmelden: (o) => { const b = { o, s: null, setzen(s) { this.s = s; }, entfernen() { page.removed.push(o.id); } }; page.bots.push(b); return b; },
  };
  const store = new Map();
  vm.runInNewContext(code, {
    window: { Jarvis: J }, JSON, Math, Date, Set, Map, String, innerHeight: 900,
    document: { hidden: false, head: { appendChild() {} }, createTextNode: text,
      querySelector: (s) => (s === ".dock" ? dock : null) },
    localStorage: { getItem: (k) => store.get(k) || null, setItem: (k, v) => store.set(k, v) },
    setInterval: (fn) => { page.timer = fn; return 1; }, clearInterval: () => {},
  });
  await tick();

  // dock entry: before the settings, with a hidden counter
  const knopf = dock.children[1];
  assert(knopf.classList.contains("dock-leitstand"), "dock entry before Einstellungen");
  assert.strictEqual(dock.children[2], einst);
  assert(knopf.querySelector(".ls-zahl").hidden, "no counter without news");
  assert.strictEqual(page.widgets.leitstand.o.aufKlick, true);
  await knopf.click(); await tick();
  assert.deepStrictEqual(page.shown, ["leitstand"]);
  assert.strictEqual(JSON.stringify(page.neben), JSON.stringify({ x: 624, y: 168, r: 24 }), "opens beside the dock entry, high up");

  // news: decisions and a waiting tool count, highest first is the server's order
  page.reply = status([
    projekt("Shop", { braucht_dich: true, aktiv: true, werkzeuge: [werkzeug("a", "wartet", { grund: "Freigabe für Bash" }), werkzeug("b", "arbeitet", { werkzeug: "codex", name: "Codex" })],
      entscheidungen: [{ id: "e1", werkzeug: "Codex", frage: BOESE, optionen: ["Ja", "Nein"], zeit: "10:01" }],
      pruefungen: [{ art: "Tests", einig: false, zeit: "10:02", eintraege: [{ werkzeug: "Claude Code", ergebnis: "bestanden", details: "812 grün", zeit: "10:02" }, { werkzeug: "Codex", ergebnis: "fehlgeschlagen", details: "", zeit: "10:03" }] }] }),
    projekt("Ruhig", { werkzeuge: [werkzeug("c", "fertig", { zusammenfassung: "Erledigt." })] }),
  ], { offen: 1, wartend: 1, arbeitend: 1, bots: true });
  await page.timer(); await tick();
  const zahl = knopf.querySelector(".ls-zahl");
  assert(!zahl.hidden);
  assert.strictEqual(zahl.textContent, "2");
  assert(/1 offene Entscheidungen, 1 warten auf dich/.test(knopf.getAttribute("aria-label")));

  // bots: the working and the waiting tool, a dot only on the waiting one
  assert.deepStrictEqual(page.bots.map((b) => b.o.id).sort(), ["plugin:leitstand:a", "plugin:leitstand:b"]);
  const wartend = page.bots.find((b) => b.o.id === "plugin:leitstand:a");
  assert.strictEqual(wartend.s.punkt, "#ffc65d");
  assert.strictEqual(page.bots.find((b) => b.o.id === "plugin:leitstand:b").s.punkt, "");

  // window: cards, the decision highlighted, foreign text only as text
  const box = new El("div"), ctl = new AbortController();
  page.widgets.leitstand.fn(box, { signal: ctl.signal, jede() {} });
  await tick();
  const karten = box.querySelectorAll(".ls-projekt");
  assert.strictEqual(karten.length, 2);
  assert(karten[0].classList.contains("dich"));
  const frage = findText(box, BOESE);
  assert.strictEqual(frage.length, 1, "the question as plain text");
  assert.strictEqual(frage[0].tag, "p");
  assert(box.textContent.includes("uneinig"));
  assert(box.textContent.includes("Freigabe für Bash"));
  assert(box.textContent.includes("Erledigt."));

  // filter „Braucht dich“ hides the quiet project and is remembered
  const dich = box.querySelector('button[data-filter="dich"]');
  await dich.click();
  assert.strictEqual(box.querySelectorAll(".ls-projekt").length, 1);
  assert.strictEqual(store.get("leitstand-filter"), "dich");

  // „Erledigt“ only changes the display
  const fertig = karten[0].querySelector(".ls-entscheidung").querySelectorAll("button")[0];
  await fertig.click(); await tick();
  assert(page.calls.some(([p, d]) => p === "/api/plugin/leitstand/erledigt" && d.id === "e1"));

  // tools that stopped working leave the orb
  page.reply = status([projekt("Shop", { werkzeuge: [werkzeug("a", "fertig")] })], { bots: true });
  await page.timer(); await tick();
  assert.deepStrictEqual(page.removed.sort(), ["plugin:leitstand:a", "plugin:leitstand:b"]);
  assert(knopf.querySelector(".ls-zahl").hidden);

  // nothing connected yet: the way to the keys
  page.reply = status([], { verbunden: false });
  await page.timer(); await tick();
  await box.querySelector('button[data-filter="alle"]').click();
  assert(box.querySelector(".ls-leer").textContent.includes("Einstellungen → Leitstand"));
  ctl.abort();
  console.log("ok");
})().catch((e) => { console.error(e); process.exit(1); });
