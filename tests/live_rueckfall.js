/* Run by test_geminilive_rueckfall.py with node. Loads app/stimme.js, live-kern.js and zentrale.js with a minimal
   stand-in for the browser and checks when the Zentrale falls back from Gemini Live to the classic path. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.dirname(__dirname);
const SKRIPTE = ["web/app/stimme.js", "plugins/geminilive/web/live-kern.js", "plugins/geminilive/web/zentrale.js"];
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };

class Element {
  constructor(tag, attrs, text) {
    this.tag = tag; this.kinder = []; this.eltern = null; this.hoerer = {}; this.title = ""; this.eigen = text || "";
    this.id = (attrs || {}).id || ""; this.className = (attrs || {}).class || ""; this.hidden = !!(attrs || {}).hidden;
  }
  get classList() {
    const ohne = (c) => this.className.split(" ").filter((x) => x && x !== c);
    const setzen = (c, an) => { this.className = (an ? ohne(c).concat(c) : ohne(c)).join(" "); };
    return { add: (c) => setzen(c, true), remove: (c) => setzen(c, false), toggle: setzen,
      contains: (c) => this.className.split(" ").includes(c) };
  }
  get textContent() { return this.eigen + this.kinder.map((k) => (typeof k === "string" ? k : k.textContent)).join(""); }
  set textContent(v) { this.kinder = []; this.eigen = String(v); }
  get isConnected() { return true; }
  append(...k) { for (const x of k) { this.kinder.push(x); if (typeof x !== "string") x.eltern = this; } }
  appendChild(x) { this.append(x); return x; }
  insertBefore(x) { this.append(x); return x; }
  remove() { if (this.eltern) this.eltern.kinder = this.eltern.kinder.filter((k) => k !== this); }
  alle() { return this.kinder.filter((k) => typeof k !== "string").flatMap((k) => [k, ...k.alle()]); }
  passt(s) { return s[0] === "." ? this.classList.contains(s.slice(1)) : this.tag === s; }
  querySelectorAll(s) { return this.alle().filter((e) => e.passt(s)); }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
  addEventListener(n, fn) { this.hoerer[n] = fn; }
  klick() { this.hoerer.click(); }
}

async function browser(opt = {}) {
  const speicher = opt.speicher || new Map();
  const t = { sockets: [], gesagt: [], erkennung: 0, spuren: [], speicher, start: opt.start || null };
  const body = new Element("body"), head = new Element("head");
  const fest = (tag, attrs, text) => body.appendChild(new Element(tag, attrs, text));
  const kopf = fest("header", { class: "oben" });
  kopf.appendChild(new Element("span", { class: "werkzeuge" }));
  for (const id of ["nachrichten", "chat-panel", "k-kamera", "k-bildschirm", "mikro", "live"]) fest("div", { id });
  fest("span", { id: "ort" }, opt.ort || "LOKAL");
  const finde = (id) => body.alle().find((e) => e.id === id) || null;
  const geladen = [], ereignisse = {};
  const w = {
    console, btoa, atob, Blob, setImmediate, setTimeout: () => 0, setInterval: () => 0, clearInterval: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    document: {
      head, body, getElementById: finde, createElement: (tag) => new Element(tag),
      querySelector: (s) => body.querySelector(s), querySelectorAll: (s) => body.querySelectorAll(s),
      addEventListener: (n, fn) => { if (n === "DOMContentLoaded") geladen.push(fn); },
    },
    localStorage: { getItem: () => null },
    sessionStorage: { getItem: (k) => speicher.get(k) || null, setItem: (k, v) => speicher.set(k, v), removeItem: (k) => speicher.delete(k) },
    navigator: { mediaDevices: { getUserMedia: async () => {
      if (opt.mikroFehler) throw Object.assign(new Error(opt.mikroFehler), { name: "NotAllowedError" });
      const spur = { zu: false, stop() { this.zu = true; } };
      t.spuren.push(spur);
      return { getTracks: () => [spur] };
    } } },
    speechSynthesis: { cancel: () => {} },
    SpeechRecognition: class { start() { t.erkennung++; if (this.onstart) this.onstart(); } abort() {} },
    AudioContext: class {
      constructor() { this.audioWorklet = { addModule: async () => {} }; this.destination = {}; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {} }; }
      async resume() {}
      close() {}
    },
    AudioWorkletNode: class { constructor() { this.port = {}; } },
    WebSocket: class {
      constructor() { this.readyState = 1; t.sockets.push(this); }
      send() {}
      close() { this.readyState = 3; }
    },
  };
  w.window = w;
  w.Jarvis = {
    el: (tag, attrs, text) => new Element(tag, attrs, text),
    mitIcon: (tag, attrs, icon, text) => { const e = new Element(tag, attrs); e.appendChild(new Element("span", {}, text)); return e; },
    toast: () => {},
    zustand: (zustand) => w.dispatchEvent(new w.CustomEvent("jarvis-zustand", { detail: { zustand } })),
    api: async (pfad) => {
      if (pfad === "/api/einstellungen") return { ok: true, werte: { mikro: "immer", stimme: "browser" } };
      if (pfad === "/api/plugin/geminilive/status") return { ok: true, modus: opt.modus || "gemini_live" };
      if (pfad === "/api/plugin/geminilive/start") return t.start || { ok: true, token: "t", sitzung: "s", modell: "m", stimme: "v", anweisung: "", werkzeuge: [] };
      return { ok: true };
    },
  };
  w.JarvisChat = {
    still: () => {}, laeuft: () => false, vorlesen: (text) => t.gesagt.push(text),
    hinweis: (text, fehler) => finde("nachrichten").appendChild(new Element("div", { class: "hinweis" + (fehler ? " fehler" : "") }, text)),
  };
  vm.createContext(w);
  for (const s of SKRIPTE) vm.runInContext(fs.readFileSync(path.join(WURZEL, s), "utf8"), w, { filename: s });
  for (const fn of geladen) await fn();
  await warten();
  Object.assign(t, {
    w, L: w.JarvisLive,
    chat: () => finde("nachrichten").textContent,
    knoepfe: () => body.querySelectorAll(".live-erneut"),
    mikroLive: () => w.Jarvis.mikroErsatz.an(),
    anrufen: async () => { w.Jarvis.mikroErsatz.klick(); await warten(); },
    verbunden: async () => { const s = t.sockets[t.sockets.length - 1]; s.onopen(); await s.onmessage({ data: JSON.stringify({ setupComplete: {} }) }); await warten(); },
    zu: async (reason) => { t.sockets[t.sockets.length - 1].onclose({ reason }); await warten(); },
  });
  return t;
}

const FAELLE = {
  async "quota during a call: classic takes over, one line, retry button; a working retry ends the fallback"() {
    const t = await browser();
    assert.strictEqual(t.mikroLive(), true);
    assert.strictEqual(t.erkennung, 0, "classic recognition stays off while Live is the primary voice");
    await t.anrufen();
    await t.verbunden();
    await t.zu("You exceeded your current quota, please check your plan and billing details.");
    assert.strictEqual(t.L.aktiv(), false);
    assert.strictEqual(t.sockets.length, 1, "no reconnect against an exhausted quota");
    assert.ok(t.spuren[0].zu, "Live releases the microphone");
    assert.strictEqual(t.chat(), "Gemini-Kontingent erschöpft, ich spreche jetzt lokal weiter. Der bezahlte Tarif hebt das Limit an. Live erneut versuchen");
    assert.strictEqual(t.mikroLive(), false);
    assert.strictEqual(t.speicher.get("jarvis-live-ausfall"), "kontingent");
    assert.deepStrictEqual(t.gesagt, ["Gemini-Kontingent erschöpft, ich spreche jetzt lokal weiter."]);
    assert.ok(t.erkennung > 0, "classic recognition listens as set up (mikro: immer)");
    assert.strictEqual(t.knoepfe().length, 1);
    t.knoepfe()[0].klick();
    await warten();
    assert.strictEqual(t.mikroLive(), true, "during the attempt the button belongs to Live");
    await t.verbunden();
    assert.strictEqual(t.speicher.has("jarvis-live-ausfall"), false);
    assert.strictEqual(t.knoepfe().length, 0);
    t.L.stop();
    await warten();
    assert.strictEqual(t.mikroLive(), true);
  },
  async "rate limit before the setup is a quota error too; a cloud chat model is not called local"() {
    for (const grund of ["Resource has been exhausted (e.g. check quota).", "RATE_LIMIT_EXCEEDED", "Too Many Requests"]) {
      const t = await browser({ ort: "CLOUD" });
      await t.anrufen();
      await t.zu(grund);
      assert.strictEqual(t.speicher.get("jarvis-live-ausfall"), "kontingent", grund);
      assert.ok(t.chat().includes("ich mache jetzt klassisch weiter."), t.chat());
    }
  },
  async "invalid key reported by the server"() {
    const t = await browser({ start: { ok: false, fehler: "Token von Google nicht erhalten: API key not valid.", art: "schluessel" } });
    await t.anrufen();
    assert.strictEqual(t.sockets.length, 0);
    assert.ok(t.spuren[0].zu);
    assert.ok(t.chat().startsWith("Gemini-Schlüssel ungültig, ich spreche jetzt lokal weiter."), t.chat());
    assert.strictEqual(t.mikroLive(), false);
    assert.strictEqual(t.knoepfe().length, 1);
    t.knoepfe()[0].klick();                        // still invalid: the line comes again, with one button only
    await warten();
    assert.strictEqual(t.knoepfe().length, 1);
    assert.strictEqual(t.gesagt.length, 2);
  },
  async "invalid key reported by the socket"() {
    const t = await browser();
    await t.anrufen();
    await t.zu("API key not valid. Please pass a valid API key.");
    assert.strictEqual(t.speicher.get("jarvis-live-ausfall"), "schluessel");
  },
  async "a lost connection reconnects and does not switch"() {
    const t = await browser();
    await t.anrufen();
    await t.verbunden();
    await t.zu("");
    assert.strictEqual(t.sockets.length, 2);
    assert.strictEqual(t.L.aktiv(), true);
    for (let i = 0; i < 3; i++) await t.zu("");
    assert.strictEqual(t.L.aktiv(), false);
    assert.ok(t.chat().includes("Verbindung verloren"));
    assert.strictEqual(t.mikroLive(), true);
    assert.strictEqual(t.speicher.size, 0);
  },
  async "a blocked microphone is not a Google error"() {
    const t = await browser({ mikroFehler: "Permission denied" });
    await t.anrufen();
    assert.strictEqual(t.mikroLive(), true);
    assert.strictEqual(t.speicher.size, 0);
    assert.strictEqual(t.chat(), "Permission denied");
  },
  async "a failed retry for another reason stays classic"() {
    const t = await browser();
    await t.anrufen();
    await t.zu("quota");
    t.start = { ok: false, fehler: "Jarvis ist nicht erreichbar." };
    t.knoepfe()[0].klick();
    await warten();
    assert.strictEqual(t.mikroLive(), false);
    assert.strictEqual(t.knoepfe().length, 1);
  },
  async "the fallback survives a reload of the page, without speaking again"() {
    const t = await browser({ speicher: new Map([["jarvis-live-ausfall", "kontingent"]]) });
    assert.strictEqual(t.mikroLive(), false);
    assert.ok(t.chat().startsWith("Gemini-Kontingent erschöpft"), t.chat());
    assert.strictEqual(t.knoepfe().length, 1);
    assert.deepStrictEqual(t.gesagt, []);
  },
  async "the classic path has one interface: listen, stop, speak"() {
    const t = await browser({ modus: "klassisch" });
    const k = t.w.Jarvis.klassisch;
    assert.deepStrictEqual(Object.keys(k).sort(), ["aufhoeren", "hoert", "sprechen", "zuhoeren"]);
    assert.strictEqual(k.hoert(), true, "mikro: immer");
    k.aufhoeren();
    assert.strictEqual(k.hoert(), false);
    k.zuhoeren();
    assert.strictEqual(k.hoert(), true);
    k.sprechen("Hallo");
    assert.deepStrictEqual(t.gesagt, ["Hallo"]);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
})();
