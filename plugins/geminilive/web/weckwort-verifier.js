/* Gemini Live plugin: "only react to my voice", the check behind the wake word model. Pure functions: used by the
   listener, by the enrollment (both in a worker) and by the tests.

   What is compared: the last 12 of the 16 embeddings (96 numbers each) behind a wake word score, i.e. the word itself.
   A hit counts if it is close enough (cosine similarity) to at least one stored example of the owner saying "Hey
   Jarvis". Before comparing, the average of the other sound recorded during enrollment is subtracted, and every one of
   the 96 numbers is weighted by how little it varies there. The threshold comes from the owner's own recordings: how
   similar each one is to the others.

   openWakeWord's "custom verifier" (a logistic regression on the same embeddings against other speech) was measured
   with seven synthetic voices and let most other voices saying "Hey Jarvis" through; this comparison did not. */
const SCHRITTE = 16, MERKMALE = 96, GENUTZT = 12;
export const FENSTER = SCHRITTE * MERKMALE;       // numbers per window (erkenner().merkmale())
export const LAENGE = GENUTZT * MERKMALE;         // numbers per stored example
const AB = FENSTER - LAENGE;
export const JE_AUFNAHME = 6;                     // stored examples per recorded "Hey Jarvis"
export const MIN_AUFNAHMEN = 5;
// threshold = a low value of "recording against the other recordings" minus a margin, inside these limits
const QUANTIL = 0.2, ABSTAND = 0.1, SCHWELLE_MIN = 0.72, SCHWELLE_MAX = 0.84;

// Centred, weighted and scaled to length 1
function richtung(merkmale, mitte, streuung) {
  const y = new Float64Array(LAENGE);
  let s = 0;
  for (let j = 0; j < LAENGE; j++) {
    const k = j % MERKMALE;
    y[j] = (merkmale[AB + j] - mitte[k]) / streuung[k];
    s += y[j] * y[j];
  }
  s = Math.sqrt(s) || 1;
  for (let j = 0; j < LAENGE; j++) y[j] /= s;
  return y;
}

// Stored examples are bytes (-127..127, largest value of each example = 127), as base64 text
function packen(vektoren) {
  let text = "";
  for (const v of vektoren) {
    let groesst = 0;
    for (const x of v) groesst = Math.max(groesst, Math.abs(x));
    for (const x of v) text += String.fromCharCode(Math.round((x / (groesst || 1)) * 127) & 255);
  }
  return btoa(text);
}
function auspacken(base64) {
  const roh = atob(base64), raus = [];
  for (let ab = 0; ab + LAENGE <= roh.length; ab += LAENGE) {
    const v = new Float64Array(LAENGE);
    let s = 0;
    for (let j = 0; j < LAENGE; j++) {
      v[j] = (roh.charCodeAt(ab + j) << 24) >> 24;
      s += v[j] * v[j];
    }
    s = Math.sqrt(s) || 1;
    for (let j = 0; j < LAENGE; j++) v[j] /= s;
    raus.push(v);
  }
  return raus;
}

function naechstes(v, vorlagen) {
  let best = -1;
  for (const p of vorlagen) {
    let s = 0;
    for (let j = 0; j < LAENGE; j++) s += v[j] * p[j];
    if (s > best) best = s;
  }
  return best;
}

/* The function window -> similarity (-1..1) of a profile {mitte, streuung, vorlagen}. */
export function bewerter(profil) {
  const vorlagen = auspacken(profil.vorlagen);
  return (merkmale) => naechstes(richtung(merkmale, profil.mitte, profil.streuung), vorlagen);
}

/* aufnahmen: per recorded "Hey Jarvis" the list of its windows; negative: windows of other sound.
   Returns the profile {mitte[96], streuung[96], vorlagen, schwelle}. */
export function trainieren(aufnahmen, negative) {
  const gute = aufnahmen.filter((a) => a.length);
  if (gute.length < MIN_AUFNAHMEN || negative.length < 2) throw new Error("Zum Lernen fehlen Beispiele.");
  const mitte = new Float64Array(MERKMALE), streuung = new Float64Array(MERKMALE), n = negative.length * SCHRITTE;
  for (const x of negative) for (let j = 0; j < FENSTER; j++) mitte[j % MERKMALE] += x[j] / n;
  for (const x of negative) for (let j = 0; j < FENSTER; j++) streuung[j % MERKMALE] += (x[j] - mitte[j % MERKMALE]) ** 2 / n;
  const kurz = (v) => +v.toPrecision(7);
  const profil = { mitte: Array.from(mitte, kurz), streuung: Array.from(streuung, (v) => kurz(v) || 1) };

  // a few windows of every recording, spread evenly over all of them
  const wahl = gute.map((a) => (a.length <= JE_AUFNAHME ? a
    : Array.from({ length: JE_AUFNAHME }, (_, i) => a[Math.floor(((i + 0.5) * a.length) / JE_AUFNAHME)]))
    .map((x) => richtung(x, profil.mitte, profil.streuung)));
  const gepackt = wahl.map(packen), gespeichert = gepackt.map(auspacken);
  profil.vorlagen = btoa(gepackt.map((t) => atob(t)).join(""));

  // every recording against all the others
  const selbst = gespeichert.map((eigene, i) => {
    const andere = gespeichert.filter((_, k) => k !== i).flat();
    return Math.max(...eigene.map((v) => naechstes(v, andere)));
  }).sort((a, b) => a - b);
  const tief = selbst[Math.floor(QUANTIL * (selbst.length - 1))];
  profil.schwelle = Math.round(Math.min(SCHWELLE_MAX, Math.max(SCHWELLE_MIN, tief - ABSTAND)) * 1000) / 1000;
  return profil;
}

/* The gate behind the wake word model. gesehen() for every scored frame (the pipeline's observer), block() after each
   audio block with that block's best wake word score: treffer = the hit counts. Without a profile every hit of the
   wake word model counts. A refused "Hey Jarvis" is reported once, with its best similarity, when it is over.
   melden(facts): the diagnostic log entry "weckwort.verifier". */
export function stimmwache(melden = () => {}) {
  let profil = null, aehnlich = null, jetzt = -1, abgelehnt = null;
  const rund = (x) => Math.round(x * 1000) / 1000;
  const eintrag = (stimme, wort, ergebnis) =>
    ({ score: rund(stimme), schwelle: profil.schwelle, wort: rund(wort), ergebnis });
  function ende() {
    if (abgelehnt) melden(eintrag(abgelehnt.stimme, abgelehnt.wort, "abgelehnt"));
    abgelehnt = null;
    jetzt = -1;
  }
  return {
    setzen(neu) {
      ende();
      profil = neu || null;
      aehnlich = profil && bewerter(profil);
    },
    gesehen(wert, schwelle, merkmale) {
      if (profil && wert >= schwelle) jetzt = Math.max(jetzt, aehnlich(merkmale()));
    },
    block(wert, schwelle) {
      const stimme = jetzt;
      jetzt = -1;
      if (wert === null || wert < schwelle) { ende(); return { treffer: false }; }
      if (!profil) return { treffer: true };
      if (stimme >= profil.schwelle) {
        abgelehnt = null;
        melden(eintrag(stimme, wert, "angenommen"));
        return { treffer: true, stimme: rund(stimme) };
      }
      if (!abgelehnt || stimme > abgelehnt.stimme) abgelehnt = { stimme, wort: wert };
      return { treffer: false, stimme: rund(stimme) };
    },
    // listening stops: write down what is still open
    ende,
  };
}
