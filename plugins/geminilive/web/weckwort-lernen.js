/* Gemini Live plugin: teaching the own voice for "Hey Jarvis" (setup assistant). Runs inside weckwort-worker.js, no
   browser APIs, also run by the tests. The sound of a take stays in memory only until its features are computed; what
   remains are numbers, and in the end only the small voice profile (weckwort-verifier.js).
   Takes, one after the other:
     weck   one "Hey Jarvis" (positive examples)
     reden  20 s of talking or a running video without the wake word (negative examples)
     probe  "Hey Jarvis" again, judged by the new profile exactly like the listener would */
import { BLOCK, LEISE, sparsam, lautstaerke } from "./weckwort-pipeline.js";
import { trainieren, stimmwache } from "./weckwort-verifier.js";

export const REDEN = 250;            // blocks of 80 ms: 20 s
const WARTEN = 100;                  // 8 s for a "Hey Jarvis"
const NACH = 10;                     // 0.8 s more after it was recognised
const HOERBAR = 0.2;                 // share of the talking part that must not be silent
const VERSATZ = [0, 256, 512, 768, 1024];      // every example five times, shifted a little (as openWakeWord does)

export function lerner(kern) {
  const suche = sparsam(kern), wache = stimmwache();
  let positive = [], negative = [], modell = null, take = null;

  /* The windows of pcm that score at least `grenze`, once per offset. */
  async function fenster(bloecke, grenze, versaetze) {
    const pcm = new Int16Array(bloecke.length * BLOCK);
    bloecke.forEach((b, i) => pcm.set(b, i * BLOCK));
    const raus = [];
    for (const ab of versaetze) {
      kern.reset();
      for (let i = ab; i + BLOCK <= pcm.length; i += BLOCK) {
        const wert = await kern.verarbeiten(pcm.subarray(i, i + BLOCK));
        if (wert !== null && wert >= grenze) raus.push(kern.merkmale());
      }
    }
    return raus;
  }

  // schwelle: the wake word threshold of the settings
  function start(art, schwelle) {
    if (art === "probe" && !modell) throw new Error("Es ist noch nichts gelernt.");
    take = { art, schwelle, bloecke: [], laut: 0, seit: -1, wort: 0, stimme: 0 };
    kern.beobachten(art === "probe" ? (wert) => wache.gesehen(wert, schwelle, kern.merkmale) : null);
    wache.setzen(art === "probe" ? modell : null);
    suche.reset();
  }

  function ende(ergebnis) {
    const art = take.art;
    take = null;
    kern.beobachten(null);
    return Object.assign({ art, fertig: true }, ergebnis);
  }

  /* One block of BLOCK samples. Returns null, {art, rest} while the talking part runs, or the result of the take.
     Calls must not overlap. */
  async function block(b) {
    if (!take) return null;
    const t = take;
    t.bloecke.push(b.slice());
    if (lautstaerke(b) >= LEISE) t.laut++;
    const n = t.bloecke.length;

    if (t.art === "reden") {
      if (n < REDEN) return n % 12 === 0 ? { art: t.art, rest: Math.ceil(((REDEN - n) * BLOCK) / 16000) } : null;
      if (t.laut < REDEN * HOERBAR) return ende({ ok: false, grund: "still" });
      const alle = await fenster(t.bloecke, 0, [0]);
      if (take !== t) return null;
      negative = alle;
      modell = null;
      return ende({ ok: true });
    }

    const wert = await suche.verarbeiten(b);
    if (take !== t) return null;                               // given up meanwhile
    t.wort = Math.max(t.wort, wert || 0);

    if (t.art === "probe") {
      const u = wache.block(wert, t.schwelle);
      if (u.stimme !== undefined) t.stimme = Math.max(t.stimme, u.stimme);
      if (u.treffer) return ende({ ok: true, wort: t.wort, stimme: t.stimme });
      if (t.seit < 0 && wert !== null && wert >= t.schwelle) t.seit = n;
      if (t.seit >= 0 && n >= t.seit + NACH) return ende({ ok: false, grund: "stimme", wort: t.wort, stimme: t.stimme });
      return n >= WARTEN ? ende({ ok: false, grund: "wort", wort: t.wort }) : null;
    }

    const grenze = Math.min(0.5, t.schwelle);
    if (t.seit < 0 && wert !== null && wert >= grenze) t.seit = n;
    if (t.seit >= 0 && n >= t.seit + NACH) {
      const neu = await fenster(t.bloecke, grenze, VERSATZ);
      if (take !== t) return null;
      if (!neu.length) return ende({ ok: false, grund: "wort", wort: t.wort });
      positive.push(neu);
      modell = null;
      return ende({ ok: true, anzahl: positive.length, wort: t.wort });
    }
    if (n >= WARTEN) return ende({ ok: false, grund: t.laut ? "wort" : "still", wort: t.wort });
    return null;
  }

  // Gives up the running take
  function abbrechen() { take = null; kern.beobachten(null); }
  // "Nochmal": forget the last "Hey Jarvis"
  function zurueck() { abbrechen(); positive.pop(); modell = null; return positive.length; }

  // The profile of what was said so far: {mitte, streuung, vorlagen, schwelle, aufnahmen, reden_sekunden}
  function lernen() {
    abbrechen();
    modell = Object.assign(trainieren(positive, negative),
      { aufnahmen: positive.length, reden_sekunden: Math.round((REDEN * BLOCK) / 16000) });
    return modell;
  }

  return { start, block, abbrechen, zurueck, lernen };
}
