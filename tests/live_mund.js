/* Run by test_geminilive_mund.py with node: Gemini Live as the voice only. The real live-kern.js in a stand-in browser
   with a fake socket; Google and the chosen model are never called. Every case prints "ok: <name>". */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const plain = (x) => JSON.parse(JSON.stringify(x));

async function browser(opt) {
  opt = opt || {};
  const t = { sockets: [], quellen: [], log: [], fragen: [], anfragen: [] };
  let uhr = 1000000;
  const w = {
    console: { log: () => {}, warn: () => {}, debug: () => {}, error: console.error },
    btoa, atob, Blob, AbortController, TextDecoder, TextEncoder,
    Date: { now: () => uhr },
    setTimeout: () => 0, setInterval: () => 0, clearTimeout: () => {}, clearInterval: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    addEventListener: () => {}, localStorage: { getItem: () => null },
    navigator: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ label: "Testmikrofon", stop() {} }] }) } },
    AudioWorkletNode: class { constructor() { this.port = {}; } },
    AudioContext: class {
      constructor() { this.state = "running"; this.currentTime = 0; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
      createMediaStreamSource() { return { connect: () => {} }; }
      createAnalyser() { return { connect: () => {} }; }
      createBuffer(a, laenge, rate) { return { duration: laenge / rate, copyToChannel: () => {} }; }
      createBufferSource() { const q = { connect: () => {}, start: () => {}, stop: () => {} }; t.quellen.push(q); return q; }
      async resume() {}
      close() {}
    },
    WebSocket: class {
      constructor() { this.readyState = 1; this.gesendet = []; t.sockets.push(this); }
      send(x) { this.gesendet.push(JSON.parse(x)); }
      close() { this.readyState = 3; }
    },
    // the chat path for the Live page (no gehirn hook): one answer per request, as NDJSON
    fetch: async (url, o) => {
      t.anfragen.push({ url, body: JSON.parse(o.body) });
      const zeilen = [{ t: "gespraech", id: "g1" }, { t: "aktion", typ: "freigabe", id: "f1", text: "Datei schreiben" },
        { t: "delta", text: "Lokal " }, { t: "fertig", text: "Lokal gedacht.", index: 1 }];
      const bytes = new TextEncoder().encode(zeilen.map((z) => JSON.stringify(z) + "\n").join(""));
      let weg = false;
      return { ok: true, body: { getReader: () => ({ read: async () => (weg ? { done: true } : ((weg = true), { value: bytes, done: false })) }) } };
    },
  };
  w.window = w;
  w.Jarvis = {
    api: async (pfad) => (pfad === "/api/plugin/geminilive/start"
      ? { ok: true, token: "t", sitzung: "s", modell: "m", stimme: "Charon", anweisung: "MUND", mund: opt.mund !== false,
          werkzeuge: [{ name: "antwort_holen" }] }
      : { ok: true }),
  };
  w.JarvisWeckLog = { an: () => {}, log: (e, d) => t.log.push([e, plain(d || {})]) };
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(path.join(WEB, "live-kern.js"), "utf8"), w, { filename: "live-kern.js" });
  const L = w.JarvisLive;
  if (opt.gehirn !== false) {
    L.gehirn = (text, signal) => new Promise((ok, nein) => {
      const f = { text, signal, ok, nein };
      t.fragen.push(f);
      signal.addEventListener("abort", () => nein(new Error("abgebrochen")));
    });
  }
  t.ereignisse = [];
  L.on("ereignis", (e) => t.ereignisse.push(plain(e)));
  t.werkzeuge = [];
  L.on("werkzeug", (x) => t.werkzeuge.push(x.name));
  L.start(opt.frage ? { frage: opt.frage } : undefined);
  await warten();
  const sock = () => t.sockets[t.sockets.length - 1];
  const server = async (m) => { await sock().onmessage({ data: JSON.stringify(m) }); await warten(); };
  sock().onopen();
  await server({ setupComplete: {} });
  Object.assign(t, {
    L, sock, server,
    vor: (ms) => { uhr += ms; },
    sagt: (text) => server({ serverContent: { inputTranscription: { text } } }),
    ton: (text) => server({ serverContent: { modelTurn: { parts: [{ inlineData: { mimeType: "audio/pcm;rate=24000", data: "A".repeat(6400) } }] },
      outputTranscription: text ? { text } : undefined } }),
    fertig: () => server({ serverContent: { turnComplete: true } }),
    werkzeug: (text, id) => server({ toolCall: { functionCalls: [{ id: id || "c1", name: "antwort_holen", args: { text } }] } }),
    antworten: () => sock().gesendet.filter((m) => m.toolResponse).map((m) => m.toolResponse.functionResponses[0]),
    auftraege: () => sock().gesendet.filter((m) => m.clientContent).map((m) => m.clientContent.turns[0].parts[0].text),
    eintrag: (name) => (t.log.find((e) => e[0] === name) || [null, null])[1],
  });
  return t;
}

const FAELLE = {
  async "every utterance goes to the chosen model, Gemini reads the answer, delay and faithfulness are logged"() {
    const t = await browser();
    assert.strictEqual(t.L.mund(), true);
    await t.sagt("Wie spät ist es?");
    t.vor(400);
    await t.werkzeug("Wie spät ist es?");
    assert.strictEqual(t.fragen.length, 1);
    assert.strictEqual(t.fragen[0].text, "Wie spät ist es?");
    assert.deepStrictEqual(t.werkzeuge, ["antwort_holen"]);
    t.vor(1500);
    t.fragen[0].ok("Kurz nach zwölf, Boss.");
    await warten();
    assert.deepStrictEqual(plain(t.antworten()), [{ id: "c1", name: "antwort_holen", response: { result: "Kurz nach zwölf, Boss." } }]);
    t.vor(600);
    await t.ton("Kurz nach zwölf, Boss.");
    assert.strictEqual(t.quellen.length, 1, "the answer is played");
    await t.fertig();
    assert.deepStrictEqual(t.eintrag("live.mund.erster-ton"), { nach_ms: 2500, art: "werkzeug", gesamt_ms: 2500, gehirn_ms: 1500, nach_antwort_ms: 600 });
    assert.deepStrictEqual(t.eintrag("live.mund.treue"), { nach_ms: 2500, prozent: 100, zeichen: 22 });
    assert.deepStrictEqual(t.eintrag("live.mund.frage"), { nach_ms: 400, nach_sprache_ms: 400, zeichen: 16 });
    assert.deepStrictEqual(t.auftraege(), [], "no extra turn");
  },

  async "audio Gemini makes up on its own is dropped, the chosen model answers and Gemini reads that"() {
    const t = await browser();
    await t.sagt("Hallo, wer bist ");
    await t.sagt("du?");
    await t.ton("Ich bin Gemini.");
    await t.ton();
    assert.strictEqual(t.quellen.length, 0, "never heard");
    assert.strictEqual(t.fragen.length, 0);
    await t.fertig();
    assert.strictEqual(t.fragen.length, 1, "asked after the turn");
    assert.strictEqual(t.fragen[0].text, "Hallo, wer bist du?");
    assert.ok(t.eintrag("live.mund.eigenantwort-verworfen").ms > 0);
    t.fragen[0].ok("Ich bin Jarvis, dein Assistent.");
    await warten();
    const [auftrag] = t.auftraege();
    assert.ok(/nicht vom Nutzer gesprochen/.test(auftrag) && /wörtlich/.test(auftrag) && auftrag.endsWith("Ich bin Jarvis, dein Assistent."));
    await t.ton("Ich bin Jarvis, dein Assistent.");
    assert.strictEqual(t.quellen.length, 1, "the read-out answer is heard");
    await t.fertig();
    assert.strictEqual(t.eintrag("live.mund.erster-ton").art, "nachgeholt");
    assert.strictEqual(t.fragen.length, 1, "the read-out turn does not ask again");
  },

  async "voice by call (\"Charon, ...\"): the question heard before the call is answered by the chosen model"() {
    const t = await browser({ frage: "wie wird das Wetter?" });
    assert.strictEqual(t.fragen.length, 1);
    assert.strictEqual(t.fragen[0].text, "wie wird das Wetter?");
    t.fragen[0].ok("Morgen Nebel.");
    await warten();
    assert.ok(t.auftraege()[0].endsWith("Morgen Nebel."));
    assert.strictEqual(t.eintrag("live.zuruf.frage").zeichen, 20);
  },
  async "a second call for the same words right after the answer does not ask again; saying it again does"() {
    const t = await browser();
    await t.sagt("Was ist 17 mal 23?");
    await t.werkzeug("Was ist 17 mal 23?", "c1");
    t.fragen[0].ok("391."); await warten();
    await t.ton("391."); await t.fertig();
    t.vor(2000);
    await t.werkzeug("Was ist 17 mal 23?", "c2");
    assert.strictEqual(t.fragen.length, 1, "not asked twice");
    assert.deepStrictEqual(t.antworten().map((a) => a.response.result), ["391.", ""]);
    assert.ok(t.eintrag("live.mund.doppelt"));
    await t.fertig();
    await t.sagt("Was ist 17 mal 23?");                          // the user really says it again
    await t.werkzeug("Was ist 17 mal 23?", "c3");
    assert.strictEqual(t.fragen.length, 2);
  },
  async "an error of the chosen model is handed over as FEHLER"() {
    const t = await browser();
    await t.werkzeug("Mach was");
    t.fragen[0].nein(new Error("Bonsai antwortet nicht"));
    await warten();
    assert.strictEqual(t.antworten()[0].response.result, "FEHLER: Bonsai antwortet nicht");
    assert.strictEqual(t.eintrag("live.mund.fehler").text, "Bonsai antwortet nicht");
  },

  async "a cancelled tool call aborts the question, nothing is sent back"() {
    const t = await browser();
    await t.werkzeug("Erzähl was Langes", "c7");
    await t.server({ toolCallCancellation: { ids: ["c7"] } });
    assert.strictEqual(t.fragen[0].signal.aborted, true);
    await warten();
    assert.deepStrictEqual(t.antworten(), []);
  },

  async "the app's own hints (greeting, goodbye line) may be heard"() {
    const t = await browser();
    assert.strictEqual(t.L.sagen("Sag hallo."), true);
    await t.ton("Hallo!");
    await t.fertig();
    assert.strictEqual(t.quellen.length, 1);
    assert.strictEqual(t.fragen.length, 0);
    await t.ton("Noch was.");                                   // after that turn the gate is shut again
    assert.strictEqual(t.quellen.length, 1);
  },

  async "Gemini thinks itself: its audio plays and the chosen model is not asked"() {
    const t = await browser({ mund: false });
    assert.strictEqual(t.L.mund(), false);
    await t.sagt("Hallo");
    await t.ton("Hallo Boss.");
    await t.fertig();
    assert.strictEqual(t.quellen.length, 1);
    assert.strictEqual(t.fragen.length, 0);
  },

  async "without the chat panel (Live page) the chat path is asked directly, briefly, in one conversation"() {
    const t = await browser({ gehirn: false });
    await t.werkzeug("Schreib eine Notiz");
    assert.strictEqual(t.antworten()[0].response.result, "Lokal gedacht.");
    assert.deepStrictEqual(t.anfragen[0], { url: "/api/chat", body: { text: "Schreib eine Notiz", gesprochen: true } });
    assert.deepStrictEqual(t.ereignisse, [{ id: "c1", ereignis: { t: "aktion", typ: "freigabe", id: "f1", text: "Datei schreiben" } }]);
    await t.ton("Lokal gedacht."); await t.fertig();
    await t.werkzeug("Und noch eine", "c2");
    assert.deepStrictEqual(t.anfragen[1].body, { text: "Und noch eine", gesprochen: true, gespraech: "g1" });
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    await fall();
    console.log("ok: " + name);
  }
})().catch((e) => { console.error(e); process.exit(1); });
