/* Run by test_kette.py with node: the chain in the browser. The detector that tells the user's voice from Jarvis' echo
   (app/kette.js), the stopwatch per round and what it reports, the voice list and header (app/shell.js), the cost line
   (app/widgets.js), and that the recognition hears the words that interrupted Jarvis (app/hoeren-lokal.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.join(__dirname, "..");
const lesen = (d) => fs.readFileSync(path.join(WURZEL, d), "utf8");
const warten = async () => { for (let i = 0; i < 60; i++) await new Promise((r) => setImmediate(r)); };
const plain = (x) => JSON.parse(JSON.stringify(x));

function umgebung(werte) {
  const t = { api: [], zustaende: [], hoerer: {}, geladen: [] };
  const w = {
    console, setTimeout: (fn, ms) => (ms < 100 ? setImmediate(fn) : 0), clearTimeout: () => {}, Uint8Array, Float32Array,
    Math, Date, Promise,
    addEventListener: (n, fn) => (t.hoerer[n] = t.hoerer[n] || []).push(fn),
    dispatchEvent: (e) => (t.hoerer[e.type] || []).forEach((fn) => fn(e)),
    CustomEvent: class { constructor(type, o) { this.type = type; this.detail = (o || {}).detail; } },
    document: { addEventListener: (n, fn) => { if (n === "DOMContentLoaded") t.geladen.push(fn); } },
  };
  w.window = w;
  w.Jarvis = {
    api: async (pfad, daten) => { t.api.push([pfad, daten]); return pfad === "/api/einstellungen" ? { ok: true, werte } : { ok: true }; },
    zustand: (z) => { t.zustaende.push(z); w.dispatchEvent(new w.CustomEvent("jarvis-zustand", { detail: { zustand: z } })); },
  };
  vm.createContext(w);
  vm.runInContext(lesen("web/app/kette.js"), w, { filename: "kette.js" });
  t.w = w; t.K = w.Jarvis.kette;
  return t;
}

(async () => {
  // ------------------------------------------------------------------ the detector
  const { K } = umgebung({});
  const MS = 32;
  // Jarvis speaks with a changing loudness; the microphone hears 20 % of it 96 ms later, plus a little noise
  function lauf(w, bloecke, nutzer) {
    const aus = [];
    for (let i = 0; i < bloecke; i++) {
      const o = 0.05 + 0.25 * Math.abs(Math.sin(i / 7));
      aus.push(o);
      const echo = 0.2 * (aus[i - 3] || 0) + 0.002;
      const mikro = Math.sqrt(echo * echo + Math.pow(nutzer ? nutzer(i) : 0, 2));
      if (w.block(mikro, MS, o)) return i;
    }
    return -1;
  }
  assert.strictEqual(lauf(K.waechter(0.03), 300), -1, "Jarvis' own echo never interrupts him");
  const ab = 100;                                       // the user starts speaking at block 100 (3.2 s)
  const treffer = lauf(K.waechter(0.03), 300, (i) => (i >= ab ? 0.12 : 0));
  assert.ok(treffer >= ab && (treffer - ab) * MS <= 400, "the user interrupts within 0.4 s: " + (treffer - ab) * MS + " ms");
  assert.strictEqual(lauf(K.waechter(0.03), 300, (i) => (i >= ab ? 0.012 : 0)), -1, "a quiet murmur below the floor does not");
  assert.strictEqual(lauf(K.waechter(0.03), 300, (i) => (i === ab || i === ab + 5 ? 0.3 : 0)), -1, "a single knock does not");
  // a sensitive setting hears a softer voice where the echo is weak (headphones, quiet speakers)
  const leise = (boden) => { const x = K.waechter(boden); for (let i = 0; i < 200; i++) if (x.block(i < 100 ? 0.003 : 0.03, MS, null)) return i; return -1; };
  assert.ok(leise(0.012) > 0 && leise(0.03) === -1);
  // without the level of what plays (a local voice): the echo of the first moments sets the bar
  const ohne = K.waechter(0.03);
  let stoerung = -1;
  for (let i = 0; i < 200; i++) if (ohne.block(i < 13 ? 0.02 : 0.022, MS, null)) { stoerung = i; break; }
  assert.strictEqual(stoerung, -1, "steady echo stays below the learned bar");
  assert.ok(Math.abs(ohne.schwelle() - 0.04) < 1e-9, "bar = 2 x echo: " + ohne.schwelle());
  let rein = -1;
  for (let i = 0; i < 200; i++) if (ohne.block(i < 100 ? 0.02 : 0.09, MS, null)) { rein = i; break; }
  assert.ok(rein > 0, "and a voice above it interrupts");
  console.log("ok: interrupting tells the user's voice from Jarvis' echo");

  // ------------------------------------------------------------------ the stopwatch
  const t = umgebung({ sprachmodus: "kette", kette_modell: "gemini-4-hydrogen", kette_unterbrechen: true });
  for (const fn of t.geladen) await fn();
  assert.ok(t.K.an());
  assert.strictEqual(t.K.id(), null);
  t.K.sprechende(500);                                  // no conversation open: nothing measured
  t.K.oeffnen();
  const id = t.K.id();
  assert.ok(/^[0-9a-f]{32}$/.test(id), id);
  t.K.oeffnen();
  assert.strictEqual(t.K.id(), id, "the open conversation goes on");
  t.K.sprechende(800);
  t.K.marke("text"); t.K.marke("token"); t.K.marke("token");
  t.w.Jarvis.zustand("sprechen");                       // first sound
  t.K.marke("antwort");
  t.w.dispatchEvent(new t.w.CustomEvent("jarvis-vorlesen-ende"));
  await warten();
  const runden = t.api.filter(([p, d]) => p === "/api/kette" && d.runde).map(([, d]) => d);
  assert.strictEqual(runden.length, 1);
  const r = runden[0].runde;
  assert.deepStrictEqual(Object.keys(r), ["text", "token", "audio", "antwort", "fertig"]);
  assert.ok(r.text >= 800 && r.token >= r.text && r.audio >= r.token && r.fertig >= r.audio, JSON.stringify(r));
  assert.strictEqual(runden[0].kette, id);
  t.K.schliessen("stille");
  await warten();
  const ende = t.api.filter(([p, d]) => p === "/api/kette" && d.ende);
  assert.strictEqual(ende.length, 1);
  assert.strictEqual(t.K.id(), null);
  const live = umgebung({ sprachmodus: "gemini_live", kette_modell: "x" });
  for (const fn of live.geladen) await fn();
  live.K.oeffnen();
  assert.strictEqual(live.K.id(), null, "only in the chain mode");
  const alt = umgebung({ sprachmodus: "kette" });     // a server without module kette
  for (const fn of alt.geladen) await fn();
  assert.strictEqual(alt.K.an(), false);
  console.log("ok: each round is timed from the end of speech and reported");

  // ------------------------------------------------------------------ voice list and header
  const s = { Jarvis: {}, document: { addEventListener: () => {}, getElementById: () => null }, addEventListener: () => {} };
  s.window = s;
  vm.runInNewContext(lesen("web/app/shell.js"), s);
  const werte = { stimme: "gemini", phonon_stimme: "anton", ersatz_an: true, ersatz_stimme_lokal: true, sprachmodus: "kette",
    geminilive_stimme: "Charon", gemini_tts_stimme: "Charon", kette_modell: "gemini-4-hydrogen" };
  let l = plain(s.Jarvis.stimmEintraege(werte, { modus: "kette", bereit: true, grund: "" }));
  assert.deepStrictEqual(l.eintraege.map((e) => e.wert), ["live", "kette", "anton", "jette", "gemini", "browser"]);
  const k = l.eintraege[1];
  assert.strictEqual(k.text, "Kette (günstig) · gemini-4-hydrogen + Flash Charon");
  assert.deepStrictEqual(k.werte, { sprachmodus: "kette", stimme: "gemini", ersatz_stimme_lokal: true });
  assert.deepStrictEqual([l.gewaehlt, l.kette, l.mund], ["kette", "gemini-4-hydrogen", "Gemini Flash Charon"]);
  l = plain(s.Jarvis.stimmEintraege(werte, { modus: "klassisch", bereit: false, grund: "Kein Gemini-Schlüssel eingetragen." }));
  assert.ok(l.eintraege[1].gesperrt && l.eintraege[1].text.endsWith("nicht verfügbar"));
  assert.strictEqual(l.gewaehlt, "gemini");
  const ohneModul = Object.assign({}, werte); delete ohneModul.kette_modell;
  assert.ok(!s.Jarvis.stimmEintraege(ohneModul, { modus: "klassisch", bereit: true }).eintraege.some((e) => e.wert === "kette"));
  const kopf = s.Jarvis.werAnzeige({ gehirn: "Bonsai", mund: "Gemini Flash Charon", kette: "gemini-4-hydrogen" });
  assert.strictEqual(kopf.text, "gemini-4-hydrogen denkt · Gemini Flash Charon spricht");
  assert.ok(kopf.titel.includes("Geschriebene Nachrichten beantwortet Bonsai"));
  console.log("ok: the voice list offers the chain next to Live, the header says who thinks");

  // ------------------------------------------------------------------ cost line
  const wd = { Jarvis: {}, document: { addEventListener: () => {} }, addEventListener: () => {},
    matchMedia: () => ({ matches: false, addEventListener: () => {} }), ResizeObserver: class { observe() {} } };
  wd.window = wd;
  vm.runInNewContext(lesen("web/app/widgets.js"), wd);
  const geld = (v) => v.toFixed(2).replace(".", ",") + " €";
  assert.strictEqual(wd.Jarvis.ketteKosten(null, geld), null);
  assert.strictEqual(wd.Jarvis.ketteKosten({ anzahl: 0 }, geld), null);
  const zeile = wd.Jarvis.ketteKosten({ anzahl: 4, minuten: 9.5, eur: 0.05, ct_pro_minute: 0.53, eur_monat: 0.21, runden: 12,
    unterbrochen: 2, stufen_ms: { text: 350, token: 1100, audio: 1700, fertig: 7400 },
    teile: { text_ein: 12000, text_aus: 900, text_anfragen: 12, tts_zeichen: 2400, tts_aus: 5000, tts_sekunden: 200, tts_anfragen: 18 } }, geld);
  assert.strictEqual(zeile.text, "Kette, 7 Tage: 4 Gespräche · 9,5 min · 0,05 € · 0,53 ct/min");
  for (const teil of ["12.000 Token rein", "2.400 Zeichen", "18 Anfragen", "Median aus 12 Antworten", "erster Ton 1,70 s",
    "Unterbrochen: 2×", "≈ 0,21 €"]) assert.ok(zeile.titel.includes(teil), teil + " in " + zeile.titel);
  console.log("ok: the chain line of the cost widget");

  // ------------------------------------------------------------------ the words that interrupted are heard
  const h = { anfragen: [] };
  const hw = { console, btoa, Float32Array, setTimeout: (fn) => setImmediate(fn),
    addEventListener: () => {}, AudioWorkletNode: class { constructor() { this.port = {}; h.knoten = this; } },
    navigator: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) } } };
  hw.AudioContext = class { constructor() { this.sampleRate = 16000; this.state = "running"; this.audioWorklet = { addModule: async () => {} }; }
    createMediaStreamSource() { return { connect: () => {} }; } close() {} };
  hw.window = hw;
  hw.Jarvis = { api: async (pfad, d) => { h.anfragen.push([pfad, d]); return pfad === "/api/hoeren" ? { ok: true, text: "Stopp, anders" } : { ok: true }; } };
  vm.runInNewContext(lesen("web/app/hoeren-lokal.js"), hw);
  const laut = (v) => Float32Array.from({ length: 512 }, (_, i) => (i % 2 ? v : -v));
  const vorlauf = [laut(0)].concat(Array.from({ length: 12 }, () => laut(0.2)));
  let gefragt = 0, text = "", ruhe = null;
  const e = hw.Jarvis.lokalHoeren.erkennung({ fortlaufend: false, pause: 800,
    vorlauf: () => { gefragt++; return vorlauf; },
    onstart() {}, onpegel() {}, onsprache() {}, onverstehen: (x) => { ruhe = x; }, ontext: (x) => { text = x; }, onfehler() {}, onende() {} });
  await e.start();
  assert.strictEqual(gefragt, 1, "asked once the microphone is open");
  for (let i = 0; i < 30; i++) h.knoten.port.onmessage({ data: laut(0) });       // then silence ends it
  await warten();
  const aufnahme = h.anfragen.filter(([p, d]) => p === "/api/hoeren" && d && d.audio);
  assert.ok(aufnahme.length >= 1);
  const bytes = Buffer.from(aufnahme[aufnahme.length - 1][1].audio, "base64").length - 44;
  assert.ok(bytes >= 12 * 512 * 2, "the recording starts with the words from before: " + bytes);
  assert.strictEqual(text, "Stopp, anders");
  assert.ok(ruhe >= 800, "the pause that ended it: " + ruhe);
  console.log("ok: the recognition hears the words that interrupted Jarvis, and when speech ended");
})().catch((e) => { console.error(e); process.exit(1); });
