/* Run by test_stimmprofil.py with node: the voice check behind the wake word (weckwort-verifier.js) with made-up
   features, and the whole way (teach, try, listen) with the real models and two Windows voices
   (JARVIS_STIMMEN: folder with <voice>-<what><number>.wav). */
"use strict";
const fs = require("fs"), path = require("path"), assert = require("assert");
const { pathToFileURL } = require("url");
const WEB = path.join(path.dirname(__dirname), "plugins", "geminilive", "web");
const url = (p) => pathToFileURL(path.join(WEB, p)).href;

let saat = 1;
const zufall = () => { saat = (saat * 48271) % 2147483647; return saat / 2147483647 - 0.5; };

async function main() {
  const V = await import(url("weckwort-verifier.js"));
  const P = await import(url("weckwort-pipeline.js"));
  const L = await import(url("weckwort-lernen.js"));

  // ------------------------------------------------------------------ made-up features
  const grund = () => Float32Array.from({ length: V.FENSTER }, () => zufall() * 10);
  const nahe = (g, streu) => g.map((v) => v + zufall() * streu);
  const ich = grund(), fremd = grund();
  const aufnahmen = Array.from({ length: 15 }, () => Array.from({ length: 20 }, () => nahe(ich, 3)));
  const negative = Array.from({ length: 100 }, grund);
  const profil = V.trainieren(aufnahmen, negative);
  assert.deepStrictEqual(Object.keys(profil).sort(), ["mitte", "schwelle", "streuung", "vorlagen"]);
  assert.deepStrictEqual([profil.mitte.length, profil.streuung.length], [96, 96]);
  assert.strictEqual(atob(profil.vorlagen).length, 15 * V.JE_AUFNAHME * V.LAENGE);
  assert.ok(profil.schwelle >= 0.72 && profil.schwelle <= 0.84, "threshold " + profil.schwelle);
  const aehnlich = V.bewerter(JSON.parse(JSON.stringify(profil)));
  assert.ok(aehnlich(nahe(ich, 3)) > profil.schwelle, "the owner: " + aehnlich(nahe(ich, 3)));
  for (const x of [fremd, nahe(fremd, 3), grund()]) assert.ok(aehnlich(x) < 0.4, "somebody else: " + aehnlich(x));
  assert.throws(() => V.trainieren(aufnahmen.slice(0, 4), negative), /fehlen/);
  assert.throws(() => V.trainieren(aufnahmen, []), /fehlen/);
  assert.throws(() => V.trainieren([[], [], [], [], [], []], negative), /fehlen/);
  console.log("ok: profile from examples: the owner passes, others do not");

  const gemeldet = [], wache = V.stimmwache((d) => gemeldet.push(d));
  const rahmen = (x, wert) => wache.gesehen(wert, 0.5, () => x);
  rahmen(fremd, 0.9);
  assert.deepStrictEqual(wache.block(0.9, 0.5), { treffer: true }, "without a profile every hit counts");
  assert.deepStrictEqual(wache.block(0.4, 0.5), { treffer: false });
  assert.deepStrictEqual(wache.block(null, 0.5), { treffer: false });
  wache.setzen(profil);
  for (const wert of [0.6, 0.95, 0.7]) { rahmen(nahe(fremd, 3), wert); assert.strictEqual(wache.block(wert, 0.5).treffer, false); }
  assert.strictEqual(gemeldet.length, 0, "reported when the word is over");
  assert.strictEqual(wache.block(0.1, 0.5).treffer, false);
  assert.strictEqual(gemeldet.length, 1);
  assert.deepStrictEqual([gemeldet[0].ergebnis, gemeldet[0].schwelle, gemeldet[0].wort <= 0.95], ["abgelehnt", profil.schwelle, true]);
  assert.ok(gemeldet[0].score < profil.schwelle);
  rahmen(fremd, 0.6); wache.block(0.6, 0.5);                    // a later frame of the same word may still pass
  rahmen(nahe(ich, 3), 0.9);
  const u = wache.block(0.9, 0.5);
  assert.strictEqual(u.treffer, true);
  assert.deepStrictEqual([gemeldet.length, gemeldet[1].ergebnis, gemeldet[1].score], [2, "angenommen", u.stimme]);
  rahmen(nahe(ich, 3), 0.3);                                    // below the wake word threshold nothing is compared
  assert.strictEqual(wache.block(0.3, 0.5).treffer, false);
  rahmen(fremd, 0.9); wache.block(0.9, 0.5); wache.ende();
  assert.strictEqual(gemeldet.length, 3, "listening stops: what is open is written down");
  wache.setzen(null);
  assert.strictEqual(wache.block(0.9, 0.5).treffer, true);
  console.log("ok: the gate: only the owner counts, every decision is logged once");

  // ------------------------------------------------------------------ real models, real sound
  const ordner = process.env.JARVIS_STIMMEN;
  if (!ordner) return;
  const dir = path.join(WEB, "vendor");
  const ort = await import(url("vendor/onnxruntime/ort.wasm.bundle.min.js"));
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.wasmBinary = fs.readFileSync(path.join(dir, "onnxruntime", "ort-wasm-simd-threaded.wasm"));
  const modell = (n) => ort.InferenceSession.create(new Uint8Array(fs.readFileSync(path.join(dir, "openwakeword", n))));
  const kern = P.erkenner(ort, { mel: await modell("melspectrogram.onnx"), einbettung: await modell("embedding_model.onnx"),
    wort: await modell("hey_jarvis_v0.1.onnx") });
  await kern.vorwaermen();

  const wav = (name) => {
    const b = fs.readFileSync(path.join(ordner, name + ".wav")), ab = b.indexOf("data", 12) + 8;
    return Int16Array.from({ length: (b.length - ab) >> 1 }, (_, i) => b.readInt16LE(ab + 2 * i));
  };
  // blocks of a clip with a bit of quiet room around it
  const bloecke = (pcm, vor = 8000, nach = 24000) => {
    const x = Int16Array.from({ length: Math.ceil((vor + pcm.length + nach) / P.BLOCK) * P.BLOCK },
      (_, i) => (i >= vor && i - vor < pcm.length ? pcm[i - vor] : Math.round(zufall() * 40)));
    return Array.from({ length: x.length / P.BLOCK }, (_, i) => x.subarray(i * P.BLOCK, (i + 1) * P.BLOCK));
  };

  const lern = L.lerner(kern);
  async function aufnahme(art, liste) {
    lern.start(art, 0.5);
    const reste = [];
    for (const b of liste) {
      const e = await lern.block(b);
      if (e && e.fertig) return Object.assign(e, { reste });
      if (e) reste.push(e.rest);
    }
    return null;
  }
  assert.throws(() => lern.start("probe", 0.5), /nichts gelernt/);
  assert.throws(() => lern.lernen(), /fehlen/);
  const still = Array.from({ length: 120 }, () => new Int16Array(P.BLOCK));
  assert.deepStrictEqual([(await aufnahme("weck", still)).grund, (await aufnahme("reden", still.concat(still, still))).grund], ["still", "still"]);
  const reden = wav("zira-reden");
  const falsch = await aufnahme("weck", bloecke(reden));
  assert.deepStrictEqual([falsch.ok, falsch.grund], [false, "wort"], "talking is no Hey Jarvis");

  let gelernt = 0;
  for (let i = 0; i < 18 && gelernt < 15; i++) {
    const e = await aufnahme("weck", bloecke(wav("zira-weck" + i)));
    assert.ok(e, "take " + i + " ends");
    if (e.ok) assert.strictEqual(e.anzahl, ++gelernt);
  }
  assert.strictEqual(gelernt, 15);
  assert.strictEqual(lern.zurueck(), 14);
  assert.strictEqual((await aufnahme("weck", bloecke(wav("zira-weck0")))).anzahl, 15);
  const zwanzig = new Int16Array(16000 * 21);
  for (let i = 0; i < zwanzig.length; i++) zwanzig[i] = reden[i % reden.length];
  const rede = await aufnahme("reden", bloecke(zwanzig, 0, 0));
  assert.strictEqual(rede.ok, true);
  assert.ok(rede.reste.length > 10 && rede.reste[0] > rede.reste[rede.reste.length - 1], "counts down");
  const meins = lern.lernen();
  assert.deepStrictEqual([meins.aufnahmen, meins.reden_sekunden], [15, 20]);
  console.log("ok: taught with the real models (threshold " + meins.schwelle + ")");

  const probe = await aufnahme("probe", bloecke(wav("zira-weck18")));
  assert.deepStrictEqual([probe.ok, probe.stimme >= meins.schwelle], [true, true], JSON.stringify(probe));
  const andere = await aufnahme("probe", bloecke(wav("hedda-weck0")));
  assert.strictEqual(andere.ok, false, JSON.stringify(andere));
  console.log("ok: trial: own voice " + probe.stimme + ", other voice " + (andere.stimme || 0) + " (" + andere.grund + ")");

  // like the listener: pipeline, quiet gate and voice gate together
  const hoeren = async (name, tor) => {
    const suche = P.sparsam(kern);
    kern.beobachten((wert) => tor.gesehen(wert, 0.5, kern.merkmale));
    suche.reset();
    let wort = false, treffer = false;
    for (const b of bloecke(wav(name))) {
      const wert = await suche.verarbeiten(b);
      if (wert !== null && wert >= 0.5) wort = true;
      if (tor.block(wert, 0.5).treffer) { treffer = true; break; }
    }
    tor.ende();
    kern.beobachten(null);
    return { wort, treffer };
  };
  const zaehlen = async (namen, tor) => {
    let wort = 0, treffer = 0;
    for (const n of namen) { const e = await hoeren(n, tor); wort += e.wort; treffer += e.treffer; }
    return { wort, treffer };
  };
  const liste = (stimme, von, bis) => Array.from({ length: bis - von }, (_, i) => stimme + "-weck" + (von + i));
  const log = [], tor = V.stimmwache((d) => log.push(d));
  const ohne = await zaehlen(liste("hedda", 0, 12), tor);
  tor.setzen(meins);
  const fremde = await zaehlen(liste("hedda", 0, 12), tor), eigene = await zaehlen(liste("zira", 18, 24), tor);
  console.log("without profile: other voice " + ohne.treffer + " hits; with profile: other voice " + fremde.treffer + "/"
    + fremde.wort + " recognised words, own voice " + eigene.treffer + "/" + eigene.wort);
  assert.ok(ohne.treffer >= 4, "the other voice wakes Jarvis without a profile");
  assert.ok(eigene.wort >= 5 && eigene.treffer >= eigene.wort - 1, "the owner gets through");
  assert.ok(fremde.treffer <= 1, "the other voice is refused");
  assert.ok(log.some((x) => x.ergebnis === "abgelehnt") && log.some((x) => x.ergebnis === "angenommen"));
  console.log("ok: listening with the profile");
}

main().then(() => process.exit(0), (e) => { console.error("FAILED: " + e.stack); process.exit(1); });
