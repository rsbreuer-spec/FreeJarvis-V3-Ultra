/* Run by test_leitstand.py with node: the Leitstand on tiny fake pages. In the Zentrale (web/ansicht.js +
   web/leitstand.js): dock entry with counter, tool bots that come and go, the short view with counters, the strip
   „Hier wirst du gebraucht“ and the way to the page. On the page (web/ansicht.js + web/seite.js): every project as a
   folding card with sessions as rows, the fold state kept over a redraw, filter and search, the key figures (tokens
   today and over seven days, projects, models), the lane of running sessions and the detail dialog of a session.
   Every text only as textContent. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const lesen = (n) => fs.readFileSync(path.join(__dirname, "..", "plugins", "leitstand", "web", n), "utf8");
const code = lesen("leitstand.js"), ansicht = lesen("ansicht.js"), seite = lesen("seite.js");
for (const c of [code, ansicht, seite]) assert(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(c), "only textContent");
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

const projekt = (name, mehr) => Object.assign({ name, braucht_dich: false, aktiv: false, ruhig: false, zeit: "vor 3 min",
  sitzungen: [], aeltere: [], entscheidungen: [], pruefungen: [], verlauf: [], frueher: null }, mehr);
const sitzung = (id, zustand, mehr) => Object.assign({ id, werkzeug: "claude-code", name: "Claude Code", titel: "Titel " + id,
  eigener_titel: true, bezeichnung: "", zustand, zustand_text: zustand, aufgabe: "", text: "", grund: "", naechste: [],
  zusammenfassung: "", seit: "09:00", zuletzt: "vor 2 min", gemeldet: false }, mehr);
const BOESE = "<img src=x onerror=alert(1)>";
const TAGE = ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01"];
const VERBRAUCH = { eingabe: 1200, ausgabe: 34000, cache_lesen: 2400000, cache_schreiben: 90000, tokens: 2525200, websuchen: 1,
  anfragen: 42, unteragenten: 5000, zuege: 7, werkzeuge: 30, aktiv_s: 3900, kosten: 1.5, kosten_unvollstaendig: false,
  modelle: [{ name: "claude-opus-5-5", tokens: 2520200, ausgabe: 33000, kosten: 1.49 }, { name: BOESE, tokens: 5000, ausgabe: 1000, kosten: null }],
  tage: [0, 0, 0, 0, 0, 25200, 2500000], vollstaendig: true };
const UEBERSICHT = { heute: { tokens: 2500000, kosten: 1.2 }, summe: { tokens: 3100000, kosten: 1.87 }, vollstaendig: true,
  tage: TAGE.map((tag, i) => ({ tag, tokens: i === 6 ? 2500000 : i === 5 ? 600000 : 0, kosten: i === 6 ? 1.2 : i === 5 ? 0.67 : 0 })),
  projekte: [{ name: "Shop", tokens: 3000000, kosten: 1.8, heute: 2500000 }, { name: "Ruhig", tokens: 100000, kosten: 0.07, heute: 0 }],
  modelle: [{ name: "claude-opus-5-5", tokens: 3000000, kosten: 1.8 }, { name: "claude-haiku-5-5", tokens: 100000, kosten: 0.07 }] };
const status = (projekte, mehr) => Object.assign({ ok: true, an: true, bots: false, stand: Math.random(), offen: 0, wartend: 0,
  arbeitend: 0, verbunden: true, gebraucht: [], hinweis: null, projekte }, mehr);
const VIEL = () => status([
  projekt("Shop", { braucht_dich: true, aktiv: true,
    sitzungen: [sitzung("claude-code/a", "wartet", { titel: BOESE, grund: "Freigabe für Bash", verbrauch: VERBRAUCH,
      start_ts: 1795000000, zuletzt_ts: 1795003600, ort: "E:\Projekte\Shop", aufgabe: "Kasse bauen", naechste: ["Tests", "Review"] }),
      sitzung("codex/b", "arbeitet", { werkzeug: "codex", name: "Codex", eigener_titel: false, titel: "Session seit 08:10", aufgabe: "Login reparieren", naechste: ["Tests schreiben"] }),
      sitzung("claude-code/c", "aktiv")],
    aeltere: [sitzung("claude-code/alt", "ruht", { titel: "Alte Session" })],
    entscheidungen: [{ id: "e1", werkzeug: "Codex", frage: "Merge nach main?", optionen: ["Ja", "Nein"], zeit: "10:01" }],
    pruefungen: [{ art: "Tests", einig: false, zeit: "10:02", eintraege: [{ werkzeug: "Claude Code", ergebnis: "bestanden", details: "812 grün", zeit: "10:02" }, { werkzeug: "Codex", ergebnis: "fehlgeschlagen", details: "", zeit: "10:03" }] }],
    verlauf: [{ zeit: "10:00", werkzeug: "Codex", art: "start", text: "Login reparieren", nachgereicht: false }] }),
  projekt("Ruhig", { sitzungen: [sitzung("claude-code/d", "fertig", { zusammenfassung: "Erledigt." })] }),
  projekt("Uralt", { ruhig: true, zeit: "28.11. 10:00", aeltere: [sitzung("claude-code/e", "ruht")] }),
], { offen: 1, wartend: 1, arbeitend: 2, bots: true, verbrauch: UEBERSICHT, gebraucht: [
  { art: "wartet", projekt: "Shop", titel: BOESE, sitzung: "claude-code/a", zeit: "10:00", werkzeug: "Claude Code", grund: "Freigabe für Bash" },
  { art: "entscheidung", projekt: "Shop", titel: "Session seit 08:10", sitzung: "codex/b", zeit: "10:01", id: "e1", werkzeug: "Codex", frage: "Merge nach main?", optionen: ["Ja", "Nein"] }] });

function fakeJ(page) {
  const J = {
    api: async (pfad, daten) => { page.calls.push([pfad, daten]); return pfad.endsWith("/erledigt") ? { ok: true } : page.reply; },
    el: (tag, attrs, t) => { const e = new El(tag, attrs); if (t !== undefined) e.textContent = t; return e; },
    icon: (n) => new El("svg", { class: "ic", "data-icon": n }),
    mitIcon: (tag, attrs, n, t) => { const e = new El(tag, attrs); e.appendChild(new El("svg", { "data-icon": n })); if (t) e.appendChild(J.el("span", {}, t)); return e; },
    toast: () => {},
  };
  return J;
}

(async () => {
  // ------------------------------------------------------------------ the Zentrale: dock, bots, short view
  const dock = new El("nav", { class: "dock" });
  const einst = new El("a", { href: "/einstellungen.html" });
  dock.append(new El("button", { "data-ziel": "chat" }), einst);
  const page = { reply: status([]), widgets: {}, shown: [], bots: [], removed: [], calls: [], timer: null };
  const J = Object.assign(fakeJ(page), {
    widgetAnmelden: (id, titel, fn, o) => { page.widgets[id] = { fn, o }; },
    widgetZeigen: (id, neben) => { page.shown.push(id); page.neben = neben; },
    botAnmelden: (o) => { const b = { o, s: null, setzen(s) { this.s = s; }, entfernen() { page.removed.push(o.id); } }; page.bots.push(b); return b; },
  });
  const store = new Map();
  const ctx = {
    window: { Jarvis: J }, JSON, Math, Date, Set, Map, String, Object, innerHeight: 900,
    document: { hidden: false, head: { appendChild() {} }, createTextNode: text,
      querySelector: (s) => (s === ".dock" ? dock : null) },
    localStorage: { getItem: (k) => store.get(k) || null, setItem: (k, v) => store.set(k, v) },
    setInterval: (fn) => { page.timer = fn; return 1; }, clearInterval: () => {},
  };
  vm.createContext(ctx);
  vm.runInContext(ansicht, ctx);
  vm.runInContext(code, ctx);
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

  page.reply = VIEL();
  await page.timer(); await tick();
  const zahl = knopf.querySelector(".ls-zahl");
  assert(!zahl.hidden);
  assert.strictEqual(zahl.textContent, "2");
  assert(/1 offene Entscheidungen, 1 warten auf dich/.test(knopf.getAttribute("aria-label")));

  // bots: working, active and waiting sessions, a dot only on the waiting one
  assert.deepStrictEqual(page.bots.map((b) => b.o.id).sort(), ["plugin:leitstand:claude-code/a", "plugin:leitstand:claude-code/c", "plugin:leitstand:codex/b"]);
  assert.strictEqual(page.bots.find((b) => b.o.id === "plugin:leitstand:claude-code/a").s.punkt, "#ffc65d");
  assert.strictEqual(page.bots.find((b) => b.o.id === "plugin:leitstand:codex/b").s.punkt, "");

  // the short view: counters, the strip and the way to the page; no project cards here
  const box = new El("div"), ctl = new AbortController();
  page.widgets.leitstand.fn(box, { signal: ctl.signal, jede() {} });
  await tick();
  assert(box.classList.contains("ls-ansicht"));
  assert(box.querySelector(".ls-zaehler").textContent.includes("Projekte"));
  assert(box.querySelector(".ls-zaehler").textContent.startsWith("1 wartet"));
  const kurz = box.querySelector(".ls-kurz");
  assert(kurz.textContent.includes("Heute") && kurz.textContent.includes("2,5 Mio.") && kurz.textContent.includes("≈ 1,20 $"), "today's tokens: " + kurz.textContent);
  assert(kurz.textContent.includes("7 Tage ≈ 1,87 $"));
  assert.strictEqual(kurz.querySelectorAll(".ls-saeule").length, 7, "seven small bars");
  const strip = box.querySelector(".ls-gebraucht");
  assert(!strip.hidden);
  assert.strictEqual(strip.querySelectorAll(".ls-bedarf").length, 2);
  assert(strip.textContent.includes("Hier wirst du gebraucht"));
  assert.strictEqual(findText(strip, "Shop · " + BOESE).length, 1, "the title as plain text");
  assert.strictEqual(box.querySelectorAll(".ls-projekt").length, 0, "the cards are on the page");
  assert.strictEqual(box.querySelector(".ls-zur-seite").getAttribute("href"), "/plugins/leitstand/web/index.html");
  const fertig = strip.querySelectorAll(".ls-bedarf")[1].querySelectorAll("button")[0];
  assert.strictEqual(strip.querySelectorAll(".ls-bedarf")[0].querySelectorAll("button").length, 0, "nothing to click for a waiting session");
  await fertig.click(); await tick();
  assert(page.calls.some(([p, d]) => p === "/api/plugin/leitstand/erledigt" && d.id === "e1"), "„Erledigt“ only changes the display");

  // nobody waits: no strip, a calm line; sessions that stopped working leave the orb
  page.reply = status([projekt("Shop", { aktiv: true, sitzungen: [sitzung("claude-code/a", "fertig")] })], { bots: true });
  await page.timer(); await tick();
  assert.deepStrictEqual(page.removed.sort(), ["plugin:leitstand:claude-code/a", "plugin:leitstand:claude-code/c", "plugin:leitstand:codex/b"]);
  assert(knopf.querySelector(".ls-zahl").hidden);
  assert(box.querySelector(".ls-gebraucht").hidden);
  assert(box.querySelector(".ls-ruhe").textContent.includes("Gerade braucht dich niemand. Aktiv: Shop."));

  // nothing to see: the server's concrete reason
  page.reply = status([], { verbunden: false, hinweis: "Claude-Code-Sessions: Den Ordner ~/.claude/projects gibt es nicht." });
  await page.timer(); await tick();
  const leer = box.querySelector(".ls-leer");
  assert(!leer.hidden);
  assert(leer.textContent.includes("Den Ordner ~/.claude/projects gibt es nicht."));
  ctl.abort();

  // ------------------------------------------------------------------ the page: all projects as folding cards
  const sp = { reply: VIEL(), calls: [], timer: null };
  const ids = {};
  const html = (id, tag, attrs) => (ids[id] = new El(tag, Object.assign({ id }, attrs)));
  const filter = html("filter", "div");
  for (const f of ["alle", "dich", "aktiv", "ruhend"]) filter.appendChild(new El("button", { "data-filter": f }));
  for (const [id, tag] of [["kennzahlen", "div"], ["puls", "span"], ["gebraucht", "section"], ["laufend-teil", "section"], ["laufend", "div"], ["leer", "p"], ["projekte", "div"], ["suche", "input"], ["alle-auf", "button"], ["alle-zu", "button"], ["detail-zu", "button"], ["detail-inhalt", "div"]]) html(id, tag);
  const dialog = html("detail", "dialog");
  dialog.open = false;
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; for (const fn of dialog.listeners.close || []) fn(); };
  ids.suche.value = "";
  const store2 = new Map();
  const ctx2 = {
    window: { Jarvis: fakeJ(sp) }, JSON, Math, Date, Set, Map, String, Object,
    document: { hidden: false, createTextNode: text, getElementById: (id) => ids[id] || null },
    localStorage: { getItem: (k) => store2.get(k) || null, setItem: (k, v) => store2.set(k, v), removeItem: (k) => store2.delete(k) },
    setInterval: (fn) => { sp.timer = fn; return 1; },
  };
  vm.createContext(ctx2);
  vm.runInContext(ansicht, ctx2);
  vm.runInContext(seite, ctx2);
  await tick(); await tick();
  const namen = () => ids.projekte.children.map((k) => k.querySelector("h3").textContent);

  // key figures: needs you, running, today, seven days with bars, projects, models
  const kacheln = ids.kennzahlen.children;
  assert.deepStrictEqual(kacheln.map((k) => k.querySelector("h4").textContent),
    ["Braucht dich", "Läuft gerade", "Tokens heute", "7 Tage", "Projekte · 7 Tage", "Modelle · 7 Tage"]);
  assert(kacheln[0].classList.contains("warn") && kacheln[0].textContent.includes("1 warten · 1 Entscheidung"));
  assert(kacheln[2].textContent.includes("2,5 Mio.") && kacheln[2].textContent.includes("≈ 1,20 $ API-Gegenwert"));
  assert.strictEqual(kacheln[3].querySelectorAll(".ls-saeule").length, 7);
  assert(kacheln[3].querySelectorAll(".ls-saeule")[6].classList.contains("heute"), "today stands out");
  assert(kacheln[4].textContent.includes("Shop") && kacheln[4].querySelectorAll("li").length === 2);
  assert(kacheln[5].textContent.includes("Opus 5.5") && kacheln[5].textContent.includes("97 % der Tokens"));

  // the lane: running and waiting sessions of all projects as big cards
  assert(!ids["laufend-teil"].hidden);
  const lauf = ids.laufend.children;
  assert.strictEqual(lauf.length, 3, "waiting, working, active");
  assert(lauf[0].classList.contains("z-wartet") && lauf[0].textContent.includes("Shop") && lauf[0].textContent.includes("2,5 Mio. Tokens"));
  assert.strictEqual(findText(lauf[0], BOESE).length, 1, "the title as plain text");

  // a click on a session opens its detail: times, tokens, models, cost as an estimate, work
  await lauf[0].click();
  assert(dialog.open, "the dialog is open");
  const d = ids["detail-inhalt"];
  for (const t of ["Shop", "E:\Projekte\Shop", "1 h 0 min", "1 h 5 min", "Züge", "42", "Werkzeugaufrufe", "Websuchen",
    "2,5 Mio.", "davon 5.000 durch Sub-Agenten", "Cache gelesen", "2.400.000", "claude-opus-5-5", "≈ 1,49 $", "Preis unbekannt",
    "≈ 1,50 $", "geschätzt nach API-Listenpreis", "Schätzung, keine Rechnung", "Kasse bauen", "Wartet auf", "Freigabe für Bash"]) {
    assert(d.textContent.includes(t), "detail shows " + t);
  }
  assert.strictEqual(findText(d, BOESE).length, 2, "title and model name as plain text");
  assert.deepStrictEqual(d.querySelector("ol").children.map((li) => li.textContent), ["Review", "Tests"], "next steps, newest first");
  await ids["detail-zu"].click();
  assert(!dialog.open);
  // the same from a row of a project card; a session without numbers says why
  await ids.projekte.children[0].querySelector(".ls-sitzungen").children[1].querySelector(".ls-zeile").click();
  assert(dialog.open && d.textContent.includes("Codex schreibt keine Token-Zahlen"));
  dialog.close();
  assert.deepStrictEqual(namen(), ["Shop", "Ruhig", "Uralt"], "all projects, in the server's order");
  assert.strictEqual(ids.gebraucht.querySelectorAll(".ls-bedarf").length, 2);
  const [shop, ruhig, uralt] = ids.projekte.children;
  assert(shop.classList.contains("dich"));
  assert(!shop.querySelector(".ls-inhalt").hidden, "open by default");
  assert(uralt.querySelector(".ls-inhalt").hidden && uralt.classList.contains("zu"), "a resting project starts folded");
  assert(shop.textContent.includes("7 Tage: 3 Mio. Tokens · ≈ 1,80 $"), "the project's week");
  const zeilen = shop.querySelector(".ls-sitzungen").children;
  assert.strictEqual(zeilen.length, 3, "one row per session");
  assert(zeilen[0].classList.contains("z-wartet"));
  assert.strictEqual(findText(shop, BOESE).filter((e) => e.tag === "strong").length, 1, "the title as plain text");
  assert(zeilen[1].querySelector(".ls-titel").classList.contains("leise"), "a made-up title looks quieter");
  assert(zeilen[1].textContent.includes("Login reparieren") && zeilen[1].textContent.includes("Nächster Schritt: Tests schreiben"));
  assert(zeilen[1].textContent.includes("seit 09:00 · vor 2 min"));
  assert(zeilen[1].querySelector(".ls-wer").textContent.includes("Codex"), "other tools are named");
  assert(!zeilen[2].querySelector(".ls-wer"), "Claude Code without a label");
  assert(shop.textContent.includes("Merge nach main?") && shop.textContent.includes("uneinig") && shop.textContent.includes("Verlauf"));
  assert(shop.querySelector(".ls-aeltere").textContent.includes("ältere (1)"));
  assert(ruhig.textContent.includes("Erledigt."));
  assert(ruhig.querySelector(".ls-sitzung").classList.contains("kompakt"), "done sessions are quieter");
  const viele = ctx2.window.Jarvis.leitstand.karte(projekt("Viele", { sitzungen: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => sitzung("claude-code/v" + i, "ruht")) }));
  assert.strictEqual(viele.querySelector(".ls-ruhiger").children.length, 6, "six resting sessions of today in sight");
  assert(viele.querySelector(".ls-aeltere").textContent.includes("weitere von heute (2)"), "the rest folded");
  // Antigravity: steps instead of tokens, the tool named at the row and in the detail
  const ag = sitzung("antigravity/c1", "ruht", { werkzeug: "antigravity", name: "Antigravity", titel: "Landingpage",
    schritte: { schritte: 745, unter: 8, schritte_unter: 262 }, start_ts: 1795000000, zuletzt_ts: 1795003600 });
  const agKarte = ctx2.window.Jarvis.leitstand.karte(projekt("ShiftPro", { sitzungen: [ag] }));
  const agZeile = agKarte.querySelector(".ls-sitzung");
  assert(agZeile.textContent.includes("1.007 Schritte · 8 Sub-Agenten"), agZeile.textContent);
  assert(agZeile.querySelector(".ls-wer").textContent.includes("Antigravity"));
  const agDetail = ctx2.window.Jarvis.leitstand.detail(ag, projekt("ShiftPro"));
  assert(agDetail.textContent.includes("745") && agDetail.textContent.includes("8 mit 262 Schritten")
    && agDetail.textContent.includes("Antigravity legt keine Token-Zahlen offen ab"));
  assert(zeilen[0].textContent.includes("2,5 Mio. Tokens") && zeilen[0].textContent.includes("≈ 1,50 $"), "tokens in the row");

  // the head folds the card; the state stays over a redraw
  await shop.querySelector(".ls-projektkopf").click();
  assert(shop.querySelector(".ls-inhalt").hidden);
  assert.strictEqual(shop.querySelector(".ls-projektkopf").getAttribute("aria-expanded"), "false");
  sp.reply = VIEL();
  await sp.timer(); await tick();
  assert(ids.projekte.children[0].querySelector(".ls-inhalt").hidden, "still folded after the redraw");
  assert(!ids.projekte.children[1].querySelector(".ls-inhalt").hidden);
  await ids["alle-auf"].click();
  assert(ids.projekte.children.every((k) => !k.querySelector(".ls-inhalt").hidden), "all open");
  await ids["alle-zu"].click();
  assert(ids.projekte.children.every((k) => k.querySelector(".ls-inhalt").hidden), "all folded");

  // filter and search
  await filter.querySelector('button[data-filter="dich"]').click();
  assert.deepStrictEqual(namen(), ["Shop"]);
  assert.strictEqual(store2.get("leitstand-seite-filter"), "dich");
  await filter.querySelector('button[data-filter="ruhend"]').click();
  assert.deepStrictEqual(namen(), ["Uralt"]);
  await filter.querySelector('button[data-filter="alle"]').click();
  ids.suche.value = "alte session";
  for (const fn of ids.suche.listeners.input) fn();
  assert.deepStrictEqual(namen(), ["Shop"], "search finds session titles too");
  ids.suche.value = "nichts dergleichen";
  for (const fn of ids.suche.listeners.input) fn();
  assert(!ids.leer.hidden && ids.leer.textContent.includes("Kein Projekt passt"));

  // ------------------------------------------------------------------ coming back: cards, parts, filter and detail
  ids.suche.value = "";
  for (const fn of ids.suche.listeners.input) fn();
  await filter.querySelector('button[data-filter="aktiv"]').click();
  await ids.projekte.children[0].querySelector(".ls-projektkopf").click();          // Shop open again, the rest folded
  const alt = ids.projekte.children[0].querySelector(".ls-aeltere");
  alt.open = true;
  for (const fn of alt.listeners.toggle || []) fn();                                 // „ältere“ unfolded
  await ids.laufend.children[0].click();                                             // the detail of the waiting session
  assert.strictEqual(store2.get("leitstand-seite-detail"), "claude-code/a");
  const ids3 = {}, sp3 = { reply: VIEL(), calls: [], timer: null };
  const html3 = (id, tag) => (ids3[id] = new El(tag, { id }));
  const filter3 = html3("filter", "div");
  for (const f of ["alle", "dich", "aktiv", "ruhend"]) filter3.appendChild(new El("button", { "data-filter": f }));
  for (const [id, tag] of [["kennzahlen", "div"], ["puls", "span"], ["gebraucht", "section"], ["laufend-teil", "section"], ["laufend", "div"], ["leer", "p"], ["projekte", "div"], ["suche", "input"], ["alle-auf", "button"], ["alle-zu", "button"], ["detail-zu", "button"], ["detail-inhalt", "div"]]) html3(id, tag);
  const dialog3 = html3("detail", "dialog");
  dialog3.open = false;
  dialog3.showModal = () => { dialog3.open = true; };
  dialog3.close = () => { dialog3.open = false; for (const fn of dialog3.listeners.close || []) fn(); };
  ids3.suche.value = "";
  const ctx3 = Object.assign({}, ctx2, { window: { Jarvis: fakeJ(sp3) }, setInterval: (fn) => { sp3.timer = fn; return 1; },
    document: { hidden: false, createTextNode: text, getElementById: (id) => ids3[id] || null } });
  vm.createContext(ctx3);
  vm.runInContext(ansicht, ctx3);
  vm.runInContext(seite, ctx3);
  await tick(); await tick();
  assert.strictEqual(filter3.querySelector('button[data-filter="aktiv"]').getAttribute("aria-pressed"), "true", "the filter is kept");
  const shop3 = ids3.projekte.children[0];
  assert.strictEqual(shop3.querySelector("h3").textContent, "Shop");
  assert(!shop3.querySelector(".ls-inhalt").hidden, "the card the user opened is open");
  assert(shop3.querySelector(".ls-aeltere").getAttribute("open") === "", "„ältere“ is still unfolded");
  assert(ids3.projekte.children.slice(1).every((k) => k.querySelector(".ls-inhalt").hidden), "the folded ones stay folded");
  assert(dialog3.open && findText(ids3["detail-inhalt"], BOESE).length >= 1, "the detail that was open is open again");
  dialog3.close();
  assert(!store2.has("leitstand-seite-detail"), "closed: not opened again next time");
  console.log("ok");
})().catch((e) => { console.error(e); process.exit(1); });
