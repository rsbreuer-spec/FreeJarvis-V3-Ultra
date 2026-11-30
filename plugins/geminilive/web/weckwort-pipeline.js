/* Gemini Live plugin: openWakeWord's streaming pipeline in JavaScript (no browser APIs, also run by the tests).
   Same steps as openwakeword/utils.py (AudioFeatures) and model.py: every 80 ms of 16 kHz audio
     1. melspectrogram model over the new 1280 samples plus 480 samples of context -> 8 frames of 32 mel bands
     2. embedding model over the newest 76 mel frames -> 96 numbers
     3. wake word model over the newest 16 embeddings (about 1.3 s) -> score 0..1
   Samples are 16 bit values (not scaled to -1..1), as the models were trained with them. */
export const BLOCK = 1280;
const KONTEXT = 480, BAENDER = 32, FENSTER = 76, MERKMALE = 96, SCHRITTE = 16;
const ANLAUF = SCHRITTE + 9;      // no score before: until then a window still sees the filler of reset() (about 2 s)

/* ort: the onnxruntime module (only ort.Tensor is used); modelle: {mel, einbettung, wort} inference sessions. */
export function erkenner(ort, modelle) {
  let roh, mel, merkmale, anzahl, warm = null, beobachter = null;

  function reset() {
    if (warm) {
      roh = warm.roh.slice(); mel = warm.mel.slice(); merkmale = warm.merkmale.slice(); anzahl = warm.anzahl;
      return;
    }
    roh = new Float32Array(0);
    mel = new Float32Array(FENSTER * BAENDER).fill(1);          // the reference starts with ones, too
    merkmale = new Float32Array(SCHRITTE * MERKMALE);
    anzahl = 0;
  }

  async function lauf(sitzung, daten, form) {
    const r = await sitzung.run({ [sitzung.inputNames[0]]: new ort.Tensor("float32", daten, form) });
    return r[sitzung.outputNames[0]].data;
  }

  function anhaengen(puffer, neu) {                             // sliding window: drop the oldest, append the newest
    puffer.copyWithin(0, neu.length);
    puffer.set(neu, puffer.length - neu.length);
  }

  /* block: exactly BLOCK samples (Int16Array or numbers). Returns the score, or null while still warming up.
     Calls must not overlap. */
  async function verarbeiten(block) {
    const alles = new Float32Array(Math.min(roh.length + block.length, BLOCK + KONTEXT));
    const rest = alles.length - block.length;
    alles.set(roh.subarray(roh.length - rest));
    alles.set(block, rest);
    roh = alles;

    const spek = await lauf(modelle.mel, roh, [1, roh.length]);
    const frames = new Float32Array(spek.length);
    for (let i = 0; i < spek.length; i++) frames[i] = spek[i] / 10 + 2;       // openWakeWord's transform
    anhaengen(mel, frames.subarray(Math.max(0, frames.length - mel.length)));

    anhaengen(merkmale, await lauf(modelle.einbettung, mel.slice(), [1, FENSTER, BAENDER, 1]));
    if (++anzahl < ANLAUF) return null;
    const wert = (await lauf(modelle.wort, merkmale.slice(), [1, SCHRITTE, MERKMALE]))[0];
    if (beobachter) beobachter(wert);
    return wert;
  }

  /* Runs the warm-up once on silence. From then on reset() starts warm, as after a quiet room: the very first block is
     scored, instead of about 2 s of deafness at every start of listening. */
  async function vorwaermen() {
    warm = null;
    reset();
    const ruhe = new Int16Array(BLOCK);
    while (anzahl < ANLAUF) await verarbeiten(ruhe);
    warm = { roh: roh.slice(), mel: mel.slice(), merkmale: merkmale.slice(), anzahl };
  }

  reset();
  /* merkmale(): the 16 embeddings behind the latest score (16 x 96 numbers), what the voice check looks at.
     beobachten(fn): fn(score) for every scored block, also while sparsam() replays its history. */
  return { verarbeiten, reset, vorwaermen, merkmale: () => merkmale.slice(), beobachten: (fn) => { beobachter = fn; } };
}

// Loudness of a block (root mean square in 16 bit units).
export function lautstaerke(block) {
  let summe = 0;
  for (let i = 0; i < block.length; i++) summe += block[i] * block[i];
  return Math.sqrt(summe / block.length);
}

export const LEISE = 60;  // about -55 dBFS: a quiet room
const NACHLAUF = 25;    // keep computing for 2 s after the last sound
const VORLAUF = 26;     // blocks that fill both windows of erkenner() completely (about 2 s)

const MERKEN = 0.3;     // diagnostic log: every score from here on is written down
const PHASE_ENDE = 10;  // quiet blocks (0.8 s) that end a stretch of sound
const PHASE_MAX = 62;   // a noisy room: report at least every 5 s
const PULS = 125;       // blocks (10 s)

/* Diagnostic log of the listener (see weckwort-log.js): what arrived and how close it came to the wake word. Gets only
   numbers per block (loudness, score or null), never audio.
     ton.phase  one stretch of sound: length, loudest block, best score
     score      every block that scored at least MERKEN
     ton.puls   every 10 s: are blocks arriving, and how fast is this PC */
export function messung(melden, leise = LEISE) {
  let phase = null, puls;
  const rund = (x) => Math.round(x * 1000) / 1000;
  const leer = () => ({ bloecke: 0, pegel_max: 0, score_max: 0, ms: 0, gerechnet: 0, verworfen: 0 });
  function phaseEnde() {
    if (!phase) return;
    melden("ton.phase", { dauer_ms: (phase.n - phase.still) * 80, pegel_max: Math.round(phase.pegel),
      score_max: rund(phase.score), schwelle: phase.schwelle });
    phase = null;
  }
  /* b: {pegel, wert, ms, ruht, verworfen, schwelle} */
  function block(b) {
    puls.bloecke++; puls.ms += b.ms; puls.verworfen += b.verworfen;
    if (!b.ruht) puls.gerechnet++;
    puls.pegel_max = Math.max(puls.pegel_max, b.pegel);
    puls.score_max = Math.max(puls.score_max, b.wert || 0);
    if (!phase && b.pegel >= leise) phase = { n: 0, still: 0, pegel: 0, score: 0, schwelle: b.schwelle };
    if (b.wert !== null && b.wert >= MERKEN) {
      melden("score", { score: rund(b.wert), schwelle: b.schwelle, pegel: Math.round(b.pegel) });
    }
    if (phase) {
      phase.n++;
      phase.still = b.pegel < leise ? phase.still + 1 : 0;
      phase.pegel = Math.max(phase.pegel, b.pegel);
      phase.score = Math.max(phase.score, b.wert || 0);
      if (phase.still >= PHASE_ENDE || phase.n >= PHASE_MAX) phaseEnde();
    }
    if (puls.bloecke >= PULS) {
      melden("ton.puls", { bloecke: puls.bloecke, pegel_max: Math.round(puls.pegel_max), score_max: rund(puls.score_max),
        ms_pro_block: rund(puls.ms / puls.bloecke), gerechnet: puls.gerechnet, verworfen: puls.verworfen });
      puls = leer();
    }
  }
  // end of a listening phase (hit or stop): report the sound that is still open
  function ende() { phaseEnde(); puls = leer(); }
  puls = leer();
  return { block, ende };
}

/* Saves the CPU while the room is quiet: the models are skipped, the last blocks are kept and replayed as soon as there
   is sound again, so the recogniser sees the same history as without the pause. */
export function sparsam(e, leise = LEISE) {
  let verlauf = [], still = 0, ruht = false;
  async function verarbeiten(block) {
    verlauf.push(block.slice());
    if (verlauf.length > VORLAUF) verlauf.shift();
    still = lautstaerke(block) < leise ? still + 1 : 0;
    if (still > NACHLAUF) { ruht = true; return null; }
    if (!ruht) return e.verarbeiten(block);
    ruht = false;
    e.reset();
    let bester = null;
    for (const b of verlauf) {
      const w = await e.verarbeiten(b);
      if (w !== null && (bester === null || w > bester)) bester = w;
    }
    return bester;
  }
  function reset() { verlauf = []; still = 0; ruht = false; e.reset(); }
  return { verarbeiten, reset, ruht: () => ruht };
}
