/* Run by test_wach.py with node: waking the chosen brain after the wake word (web/app/wach.js) - the local model
   sleeps, Jarvis says so, questions wait and are answered afterwards. The server and the voices are stand-ins.
   Every case prints "ok: <name>". */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.dirname(__dirname);
const warten = async () => { for (let i = 0; i < 40; i++) await new Promise((r) => setImmediate(r)); };

function browser(opt = {}) {
  const t = { api: [], gesagt: [], live: [], zeigt: [], log: [], uhren: [] };
  let stand = Object.assign({ ok: true, aktiv: true, laeuft: true, bereit: true, weckt: false, kontext: { schlaeft: false }, name: "Bonsai" }, opt.stand);
  const ereignisse = {};
  const w = {
    console, setImmediate,
    setTimeout: (fn, ms) => { t.uhren.push({ fn, ms }); return t.uhren.length; },
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    addEventListener: (n, fn) => (ereignisse[n] = ereignisse[n] || []).push(fn),
    dispatchEvent: (e) => (ereignisse[e.type] || []).forEach((fn) => fn(e)),
    AbortController,
  };
  w.window = w;
  w.Jarvis = {
    api: async (pfad, daten) => {
      t.api.push(pfad);
      if (pfad === "/api/plugin/lokalki/wecken") {
        const schlief = stand.aktiv && stand.laeuft && (!stand.bereit || stand.kontext.schlaeft);
        if (schlief) stand = Object.assign({}, stand, { weckt: true });
        return Object.assign({}, stand, { schlief });
      }
      if (pfad === "/api/plugin/lokalki/status") return Object.assign({}, stand);
      return { ok: false, _status: 404 };
    },
  };
  w.JarvisWeckLog = { log: (e, d) => t.log.push([e, d]) };
  w.JarvisStimme = { sagen: (text, o) => t.gesagt.push([text, !!(o && o.gewaehlt)]) };
  if (opt.live) {
    w.JarvisLive = { aktiv: () => true, vorlesen: (text) => (opt.liveFrei === false ? false : (t.live.push(text), true)) };
  }
  w.addEventListener("jarvis-gehirn-wach", (e) => t.zeigt.push(e.detail.zustand));
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(path.join(WURZEL, "web", "app", "wach.js"), "utf8"), w, { filename: "wach.js" });
  Object.assign(t, {
    W: w.JarvisWach,
    wacht: () => { stand = Object.assign({}, stand, { bereit: true, weckt: false, kontext: { schlaeft: false } }); },
    // the next look at the status (the 1 s timer of wach.js)
    takt: async () => { const u = t.uhren.filter((x) => x.ms === 1000 && !x.lief); for (const x of u) { x.lief = true; x.fn(); } await warten(); },
    eintrag: (name) => (t.log.find((e) => e[0] === name) || [null, null])[1],
    geloggt: (name) => t.log.some((e) => e[0] === name),
  });
  return t;
}

const FAELLE = {
  async "awake: nothing is said, a question goes out at once"() {
    const t = browser();
    await t.W.pruefen("weckwort");
    assert.strictEqual(t.W.laedt(), false);
    let raus = false;
    await t.W.warten(null, null).then(() => { raus = true; });
    assert.ok(raus);
    assert.deepStrictEqual([t.gesagt, t.zeigt], [[], []]);
  },
  async "a cloud model or a stopped server is never woken"() {
    for (const stand of [{ aktiv: false, kontext: { schlaeft: true } }, { laeuft: false, bereit: false }]) {
      const t = browser({ stand });
      await t.W.pruefen("weckwort");
      assert.strictEqual(t.W.laedt(), false, JSON.stringify(stand));
    }
  },
  async "Phonon or Gemini Flash: Bonsai sleeps, the header says so, a question waits and Jarvis says once that he wakes up"() {
    const t = browser({ stand: { kontext: { schlaeft: true } } });
    const fertig = t.W.pruefen("weckwort");
    await warten();
    assert.strictEqual(t.W.laedt(), true);
    assert.deepStrictEqual(t.zeigt, ["laedt"]);
    let eins = false, zwei = false;
    t.W.warten(null, null).then(() => { eins = true; });
    t.W.warten(null, null).then(() => { zwei = true; });
    await warten();
    assert.deepStrictEqual(t.gesagt, [["Moment, ich werd grad wach …", true]], "once, in the chosen voice");
    await t.takt();
    assert.deepStrictEqual([eins, zwei], [false, false], "still asleep: both wait");
    t.wacht();
    await t.takt();
    await fertig;
    assert.deepStrictEqual([eins, zwei, t.W.laedt()], [true, true, false], "both go out now, none is lost");
    assert.deepStrictEqual(t.zeigt, ["laedt", "bereit"]);
    assert.strictEqual(t.gesagt.length, 1, "no \"schieß los\": the questions are answered instead");
    assert.deepStrictEqual(t.eintrag("wach.ende").fragen, 2);
    t.uhren.find((u) => u.ms === 4000).fn();
    assert.deepStrictEqual(t.zeigt, ["laedt", "bereit", ""]);
  },
  async "Gemini Live: the waiting question gets the sentence as its tool answer at once, a second one a shorter one"() {
    const t = browser({ live: true, stand: { bereit: false } });
    t.W.pruefen("anruf");
    await warten();
    const zwischen = [];
    t.W.warten(null, (s) => zwischen.push(s));
    t.W.warten(null, (s) => zwischen.push(s));
    assert.deepStrictEqual(zwischen, ["Moment, ich werd grad wach …", "Einen Moment noch, gleich."]);
    assert.deepStrictEqual(t.gesagt, [], "Gemini says it, not the page");
  },
  async "Gemini Live: woken without a question, Jarvis says \"So, bin da – schieß los.\""() {
    const t = browser({ live: true, stand: { kontext: { schlaeft: true } } });
    const fertig = t.W.pruefen("weckwort");
    await warten();
    t.wacht();
    await t.takt();
    await fertig;
    assert.deepStrictEqual(t.live, ["So, bin da – schieß los."]);
    assert.ok(t.geloggt("wach.bereit-gesagt"));
  },
  async "a cancelled question stops waiting"() {
    const t = browser({ stand: { kontext: { schlaeft: true } } });
    t.W.pruefen("weckwort");
    await warten();
    const ab = new AbortController();
    let raus = false;
    t.W.warten(ab.signal, null).then(() => { raus = true; });
    await warten();
    assert.strictEqual(raus, false);
    ab.abort();
    await warten();
    assert.strictEqual(raus, true);
  },
  async "two wake words while it wakes start one wake-up"() {
    const t = browser({ stand: { kontext: { schlaeft: true } } });
    t.W.pruefen("weckwort");
    await warten();
    t.W.pruefen("weckwort");
    await warten();
    assert.strictEqual(t.api.filter((p) => p === "/api/plugin/lokalki/wecken").length, 1);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    try { await fall(); } catch (e) { console.error("FAILED: " + name + "\n" + e.stack); process.exit(1); }
    console.log("ok: " + name);
  }
})();
