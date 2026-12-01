/* Run by test_geminilive_mund.py with node: Gemini Live as the voice only. The real live-kern.js in a stand-in browser
   with a fake socket; Google and the chosen model are never called. Every case prints "ok: <name>". */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const warten = async () => { for (let i = 0; i < 30; i++) await new Promise((r) => setImmediate(r)); };
const plain = (x) => JSON.parse(JSON.stringify(x));

async function browser(opt) {
  opt = opt || {};
  const t = { sockets: [], quellen: [], log: [], fragen: [], anfragen: [], uhren: [], api: [], mikros: 0 };
  let uhr = 1000000;
  const w = {
    console: { log: () => {}, warn: () => {}, debug: () => {}, error: console.error },
    btoa, atob, Blob, AbortController, TextDecoder, TextEncoder,
    Date: { now: () => uhr },
    setTimeout: (fn, ms) => t.uhren.push({ fn, ms }), setInterval: () => 0,
    clearTimeout: (nr) => { if (t.uhren[nr - 1]) t.uhren[nr - 1].weg = true; }, clearInterval: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    addEventListener: () => {}, localStorage: { getItem: () => null },
    navigator: { mediaDevices: { getUserMedia: async () => { t.mikros++; return { getTracks: () => [{ label: "Testmikrofon", stop() {} }] }; } } },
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
    api: async (pfad, daten) => (t.api.push([pfad, plain(daten || {})]), pfad === "/api/plugin/geminilive/start"
      ? (opt.abgelehnt ? { ok: false, fehler: opt.abgelehnt }
        : { ok: true, token: "t", sitzung: "s", modell: "m", stimme: "Charon", anweisung: "MUND", mund: opt.mund !== false,
            aussprache: [["Ralph", "Ralf"], ["Lumora", "Lu-mora"]],
            werkzeuge: [{ name: "antwort_holen" }] })
      : { ok: true }),
  };
  w.JarvisWeckLog = { an: () => {}, log: (e, d) => t.log.push([e, plain(d || {})]) };
  vm.createContext(w);
  vm.runInContext(fs.readFileSync(path.join(WEB, "live-kern.js"), "utf8"), w, { filename: "live-kern.js" });
  const L = w.JarvisLive;
  if (opt.gehirn !== false) {
    L.gehirn = (text, signal, id, zwischen) => new Promise((ok, nein) => {
      const f = { text, signal, ok, nein, zwischen };
      t.fragen.push(f);
      signal.addEventListener("abort", () => nein(new Error("abgebrochen")));
    });
  }
  t.ereignisse = [];
  L.on("ereignis", (e) => t.ereignisse.push(plain(e)));
  t.werkzeuge = [];
  L.on("werkzeug", (x) => t.werkzeuge.push(x.name));
  Object.assign(t, { L, sock: () => t.sockets[t.sockets.length - 1],
    server: async (m) => { await t.sock().onmessage({ data: JSON.stringify(m) }); await warten(); },
    eintrag: (name) => (t.log.find((e) => e[0] === name) || [null, null])[1] });
  if (opt.ohneAnruf) return t;
  L.start(opt.frage ? { frage: opt.frage } : undefined);
  await warten();
  const { sock, server } = t;
  sock().onopen();
  await server({ setupComplete: {} });
  Object.assign(t, {
    vor: (ms) => { uhr += ms; },
    sagt: (text) => server({ serverContent: { inputTranscription: { text } } }),
    ton: (text) => server({ serverContent: { modelTurn: { parts: [{ inlineData: { mimeType: "audio/pcm;rate=24000", data: "A".repeat(6400) } }] },
      outputTranscription: text ? { text } : undefined } }),
    fertig: () => server({ serverContent: { turnComplete: true } }),
    werkzeug: (text, id) => server({ toolCall: { functionCalls: [{ id: id || "c1", name: "antwort_holen", args: { text } }] } }),
    antworten: () => sock().gesendet.filter((m) => m.toolResponse).map((m) => m.toolResponse.functionResponses[0]),
    auftraege: () => sock().gesendet.filter((m) => m.clientContent).map((m) => m.clientContent.turns[0].parts[0].text),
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
  async "spoken form: Ralph is read as Ralf, also Ralphs; the chat keeps the written form"() {
    const t = await browser();
    await t.werkzeug("Wer bin ich?");
    t.fragen[0].ok("Du bist Ralph. Ralphs Projekt RALPH-frei.");
    await warten();
    assert.strictEqual(t.antworten()[0].response.result, "Du bist Ralf. Ralfs Projekt Ralf-frei.");
  },
  async "a tool takes a moment: Gemini reads the filler sentence at once, the answer after it"() {
    const t = await browser();
    await t.sagt("Welche Aufgaben sind bei Lumora offen?");
    await t.werkzeug("Welche Aufgaben sind bei Lumora offen?");
    t.fragen[0].zwischen("Ich schau kurz in Lumora nach.");
    await warten();
    assert.deepStrictEqual(t.antworten().map((a) => a.response.result), ["Ich schau kurz in Lu-mora nach."]);
    assert.ok(t.eintrag("live.mund.zwischen"));
    t.fragen[0].ok("Offen sind drei Aufgaben, Ralph.");
    await warten();
    assert.deepStrictEqual(t.auftraege(), [], "not while the filler is still being said");
    await t.ton("Ich schau kurz in Lu-mora nach.");
    await t.fertig();
    const [auftrag] = t.auftraege();
    assert.ok(auftrag && auftrag.endsWith("Offen sind drei Aufgaben, Ralf."), auftrag);
    await t.ton("Offen sind drei Aufgaben, Ralf.");
    assert.strictEqual(t.quellen.length, 2, "both are heard");
  },
  async "real order at Google: toolCall and its turnComplete come before a fast answer, the answer is still heard"() {
    const t = await browser();
    await t.sagt("Wie wird das Wetter morgen?");
    await t.werkzeug("Wie wird das Wetter morgen?");
    t.fragen[0].ok("Morgen Nebel.");                            // answered at once (no AI needed)
    await warten();
    await t.fertig();                                          // the turnComplete that came with the toolCall
    assert.ok(t.eintrag("live.mund.tor-bleibt"), "the gate stays open");
    await t.ton("Morgen Nebel.");
    assert.strictEqual(t.quellen.length, 1, "heard");
    await t.fertig();
    assert.strictEqual(t.eintrag("live.mund.tor-zu").warum, "Gemini hat gesprochen");
  },
  async "duplicate call before reading: both calls get the same answer, in order, and it is heard once"() {
    const t = await browser();
    await t.sagt("Wie geht's dir heute?");
    await t.werkzeug("Wie geht's dir heute?", "c1");
    await t.fertig();
    t.fragen[0].ok("Gut, danke.");
    await warten();
    await t.werkzeug("Wie geht's dir heute?", "c2");          // Gemini asks again instead of reading
    await t.fertig();
    assert.strictEqual(t.fragen.length, 1, "the model is asked once");
    assert.deepStrictEqual(t.antworten().map((a) => [a.id, a.response.result]), [["c1", "Gut, danke."], ["c2", "Gut, danke."]]);
    assert.deepStrictEqual(t.eintrag("live.mund.doppelt").gleiche_antwort, true);
    await t.ton("Gut, danke.");
    assert.strictEqual(t.quellen.length, 1, "not silent");
  },
  async "duplicate call while the first is still running: answers leave in the order of the calls"() {
    const t = await browser();
    await t.sagt("Was ist 17 mal 23?");
    await t.werkzeug("Was ist 17 mal 23?", "c1");
    await t.werkzeug("Was ist 17 mal 23?", "c2");
    assert.deepStrictEqual(t.antworten(), [], "nothing before the first answer is there");
    t.fragen[0].ok("391.");
    await warten();
    assert.deepStrictEqual(t.antworten().map((a) => a.id), ["c1", "c2"]);
    assert.strictEqual(t.fragen.length, 1);
  },
  async "every dropped sound is logged with its reason; a new turn of the user closes a gate that waited in vain"() {
    const t = await browser();
    await t.sagt("Hallo");
    await t.werkzeug("Hallo");
    t.fragen[0].ok("Hallo Ralph.");
    await warten();
    await t.fertig();                                          // Gemini ends the turn without reading
    await t.sagt("Bist du da?");                               // the user starts a new turn
    assert.strictEqual(t.eintrag("live.mund.tor-zu").warum, "neuer Turn des Nutzers");
    await t.ton("Ja, bin ich.");                               // Gemini answers itself
    assert.strictEqual(t.quellen.length, 0);
    assert.ok(/Tor zu/.test(t.eintrag("live.mund.ton-verworfen").grund));
  },
  async "the same words again while the first answer is still on its way share it, also with new words heard meanwhile"() {
    const t = await browser();
    await t.sagt("Hey Jarvis. Siehst du mich?");
    await t.werkzeug("Hey Jarvis. Siehst du mich?", "c1");
    t.vor(6000);                                               // Bonsai wakes up, Gemini asks again
    await t.sagt("Warum");
    await t.werkzeug("Hey Jarvis. Siehst du mich?", "c2");
    assert.strictEqual(t.fragen.length, 1, "asked once");
    assert.strictEqual(t.fragen[0].signal.aborted, false, "the first question is not cancelled");
    t.fragen[0].ok("Ja, ich sehe dich.");
    await warten();
    assert.deepStrictEqual(t.antworten().map((a) => [a.id, a.response.result]), [["c1", "Ja, ich sehe dich."], ["c2", "Ja, ich sehe dich."]]);
  },
  async "hung up while the chosen model still thinks: the question goes on and its late answer is handed to the page"() {
    const t = await browser();
    const spaet = [];
    t.L.on("spaet", (x) => spaet.push(x.text));
    await t.sagt("Siehst du mich?");
    await t.werkzeug("Siehst du mich?");
    t.L.stop("Aufgelegt.");
    assert.strictEqual(t.fragen[0].signal.aborted, false);
    assert.deepStrictEqual(t.eintrag("live.ende.antwort-offen").fragen, 1);
    t.fragen[0].ok("Ja, ich sehe dich sehr gut.");
    await warten();
    assert.deepStrictEqual(spaet, ["Ja, ich sehe dich sehr gut."]);
    assert.deepStrictEqual(t.antworten(), [], "nothing on the closed connection");
    // after a filler sentence the real answer comes late too; an error is never said
    const u = await browser();
    const spaeter = [];
    u.L.on("spaet", (x) => spaeter.push(x.text));
    await u.werkzeug("Und jetzt?");
    u.fragen[0].zwischen("Moment, ich werd grad wach …");
    await warten();
    u.L.stop("Aufgelegt.");
    u.fragen[0].ok("Jetzt bin ich da.");
    await warten();
    assert.deepStrictEqual(spaeter, ["Jetzt bin ich da."]);
    const v = await browser();
    const fehler = [];
    v.L.on("spaet", (x) => fehler.push(x.text));
    await v.werkzeug("Und?");
    v.L.stop("Aufgelegt.");
    v.fragen[0].nein(new Error("Bonsai weg"));
    await warten();
    assert.deepStrictEqual(fehler, []);
    assert.ok(v.eintrag("live.mund.spaet-verworfen"));
  },
  async "the page may say something during a call only while Gemini waits for nothing else"() {
    const t = await browser();
    assert.strictEqual(t.L.vorlesen("So, bin da – schieß los."), true);
    assert.ok(t.auftraege()[0].endsWith("So, bin da – schieß los."));
    await t.fertig();
    await t.werkzeug("Hallo");
    assert.strictEqual(t.L.vorlesen("So, bin da – schieß los."), false, "a question is being answered");
    assert.strictEqual(t.auftraege().length, 1);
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
    assert.deepStrictEqual(t.anfragen[0], { url: "/api/chat", body: { text: "Schreib eine Notiz", gesprochen: true, mund: "Gemini Live, Stimme Charon" } });
    assert.deepStrictEqual(t.ereignisse, [{ id: "c1", ereignis: { t: "aktion", typ: "freigabe", id: "f1", text: "Datei schreiben" } }]);
    await t.ton("Lokal gedacht."); await t.fertig();
    await t.werkzeug("Und noch eine", "c2");
    assert.deepStrictEqual(t.anfragen[1].body, { text: "Und noch eine", gesprochen: true, mund: "Gemini Live, Stimme Charon", gespraech: "g1" });
  },

  async "Live use is counted from usageMetadata: per turn the last report, sorted by price class"() {
    const t = await browser();
    const kosten = () => t.api.filter((a) => a[0].endsWith("/kosten")).map((a) => a[1]);
    const bericht = (ein, aus) => ({ promptTokenCount: ein + 100, responseTokenCount: aus, thoughtsTokenCount: 7,
      promptTokensDetails: [{ modality: "AUDIO", tokenCount: ein }, { modality: "TEXT", tokenCount: 60 },
        { modality: "IMAGE", tokenCount: 40 }], responseTokensDetails: [{ modality: "AUDIO", tokenCount: aus }] });
    await t.server({ usageMetadata: bericht(10, 5) });             // an earlier report of the same turn
    await t.server({ usageMetadata: bericht(500, 200), serverContent: { turnComplete: true } });
    await t.sagt("Noch was");
    await t.server({ serverContent: { turnComplete: true } });
    await t.server({ usageMetadata: { promptTokenCount: 1000, responseTokenCount: 30 } });     // after the turn
    await t.sagt("Und noch was");
    await t.server({ usageMetadata: { promptTokenCount: 5, toolUsePromptTokenCount: 3 } });    // turn never completes
    t.L.stop("fertig");
    await warten();
    const k = kosten();
    assert.strictEqual(k.length, 1);
    assert.match(k[0].anruf, /^[0-9a-f]{32}$/, "the id of this call for the cost book");
    assert.ok(Number.isInteger(k[0].dauer) && k[0].dauer >= 0);
    assert.deepStrictEqual(k.map((x) => ({ token: x.token, ende: x.ende })), [{ token: { audio_ein: 500 + 1000 + 5,
      text_ein: 60 + 3, bild_ein: 40, audio_aus: 200 + 30, text_aus: 7 }, ende: true }]);
  },

  async "announcement without a call: own connection, no microphone, no tools, read verbatim, then closed"() {
    const t = await browser({ ohneAnruf: true });
    let fertig = null;
    t.L.ansage("Guten Abend, Ralph.").then((x) => (fertig = x));
    await warten();
    t.sock().onopen();
    const setup = t.sock().gesendet[0].setup;
    assert.strictEqual(setup.generationConfig.speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName, "Charon");
    assert.strictEqual(setup.tools, undefined);
    await t.server({ setupComplete: {} });
    const auftrag = t.sock().gesendet[1].clientContent.turns[0].parts[0].text;
    assert.ok(/wörtlich/.test(auftrag) && auftrag.endsWith("Guten Abend, Ralf."), "spoken form: " + auftrag);
    await t.server({ serverContent: { modelTurn: { parts: [{ inlineData: { mimeType: "audio/pcm;rate=24000", data: "A".repeat(6400) } }] } } });
    await t.server({ serverContent: { turnComplete: true } });
    t.sock().onclose({});                                        // our own close must not end the playback
    assert.deepStrictEqual([t.quellen.length, t.sock().readyState, fertig], [1, 3, null]);
    t.uhren.filter((u) => !u.weg).pop().fn();                    // the sound has been played
    await warten();
    assert.deepStrictEqual([fertig, t.mikros, t.L.aktiv()], [true, 0, false]);
    assert.deepStrictEqual(t.api.map((a) => a[0].split("/").pop()), ["start", "kosten"]);
    assert.ok(t.api[1][1].aus > 0);
    assert.strictEqual(t.eintrag("live.ansage.ende").grund, "");
  },

  async "announcement: refused, silent or cut off is reported as not spoken"() {
    const abgelehnt = await browser({ ohneAnruf: true, abgelehnt: "Kostenlimit erreicht." });
    assert.strictEqual(await abgelehnt.L.ansage("Hallo."), false);
    assert.strictEqual(abgelehnt.sockets.length, 0);
    for (const aus of [(t) => t.uhren.find((u) => u.ms === 8000).fn(), (t) => t.sock().onclose({ reason: "quota" })]) {
      const t = await browser({ ohneAnruf: true });
      const p = t.L.ansage("Hallo.");
      await warten();
      aus(t);
      assert.strictEqual(await p, false);
      assert.strictEqual(t.sock().readyState, 3);
    }
  },

  async "announcement: a call ends it, and none is made during a call"() {
    const t = await browser({ ohneAnruf: true });
    const p = t.L.ansage("Hallo.");
    await warten();
    const eigene = t.sock();
    t.L.start();
    assert.strictEqual(await p, true, "the caller does not say it another way over the call");
    await warten();
    assert.deepStrictEqual([eigene.readyState, t.sockets.length], [3, 2]);
    assert.strictEqual(await t.L.ansage("Noch was."), false);
    assert.strictEqual(t.sockets.length, 2);
  },
};

(async () => {
  for (const [name, fall] of Object.entries(FAELLE)) {
    await fall();
    console.log("ok: " + name);
  }
})().catch((e) => { console.error(e); process.exit(1); });
