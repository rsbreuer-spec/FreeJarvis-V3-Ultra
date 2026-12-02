/* Run by test_zentrale.py with node: where the widget windows of the Zentrale stand (app/widgets.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {} }, addEventListener: () => {},
  matchMedia: () => ({ matches: false, addEventListener: () => {} }), ResizeObserver: class { observe() {} } };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "widgets.js"), "utf8"), w);
// values come from another realm: compare plain copies
const plaetze = (liste, fl) => JSON.parse(JSON.stringify(w.Jarvis.fensterPlaetze(liste, fl)));

// KI-Schalter: the cloud target is named like the favourite, otherwise by its model id
const favoriten = [{ namen: " , Gemini Hydrogen, Hydrogen", anbieter: "gemini", modell: "gemini-4-hydrogen" }];
const ziel = (anbieter, modell) => w.Jarvis.cloudZiel({ anbieter, modell }, favoriten);
assert.strictEqual(ziel("gemini", "gemini-4-hydrogen"), "Gemini Hydrogen");
assert.strictEqual(ziel("openrouter", "gemini-4-hydrogen"), "gemini-4-hydrogen");
assert.strictEqual(ziel("gemini", ""), "Cloud");
assert.strictEqual(w.Jarvis.cloudZiel({ anbieter: "claude", modell: "claude-x" }, undefined), "claude-x");
console.log("ok: cloud target by favourite name");

// costs: the line under the big number says where it comes from, the provider's dollars behind it
const eur = (v) => v.toFixed(2).replace(".", ",") + " €";
const quelle = (s) => w.Jarvis.kostenQuelle(s, eur);
assert.strictEqual(quelle({ abrechnung: false, usd: null }), "gesamt · von Jarvis geschätzt");
assert.strictEqual(quelle({ abrechnung: true, usd: 0.043354, rest_geschaetzt: 0 }), "gesamt · OpenRouter laut Abrechnung (0,04 $)");
assert.strictEqual(quelle({ abrechnung: true, usd: 0.001, rest_geschaetzt: 0.5 }),
  "gesamt · OpenRouter laut Abrechnung (< 0,01 $) · davon 0,50 € geschätzt");
console.log("ok: source of the cost total");

// Gemini Live in the cost widget: seven days, per minute, per call, a month at this pace
const geld = (v) => v.toFixed(2).replace(".", ",") + " €";
assert.strictEqual(w.Jarvis.liveKosten(null, geld), null);
assert.strictEqual(w.Jarvis.liveKosten({ anzahl: 0 }, geld), null, "no call yet: no line");
const lk = w.Jarvis.liveKosten({ anzahl: 3, minuten: 12.5, eur: 0.31, eur_pro_minute: 0.0248, eur_pro_gespraech: 0.1033,
  eur_monat: 1.33, gratis: false, letztes: { minuten: 4, eur: 0.09 },
  tage: [{ tag: "2026-11-30", anzahl: 1, minuten: 2.5, eur: 0.06 }, { tag: "2026-12-01", anzahl: 2, minuten: 10, eur: 0.25 },
    { tag: "2026-11-29", anzahl: 0, minuten: 0, eur: 0 }] }, geld);
assert.strictEqual(lk.text, "Gemini Live, 7 Tage: 3 Gespräche · 12,5 min · 0,31 € · 2,5 ct/min");
for (const teil of ["Je Gespräch 0,10 €", "je Minute 2,5 ct", "≈ 1,33 €", "Zuletzt: 4,0 min für 9,0 ct", "2 × · 10,0 min · 0,25 €"]) {
  assert.ok(lk.titel.includes(teil), teil + " in " + lk.titel);
}
assert.strictEqual(lk.titel.split("\n").filter((z) => / × /.test(z)).length, 2, "only days with calls");
const gratis = w.Jarvis.liveKosten({ anzahl: 1, minuten: 1, eur: 0.02, eur_pro_minute: 0.02, eur_pro_gespraech: 0.02,
  eur_monat: 0.09, gratis: true, tage: [] }, geld);
assert.ok(gratis.text.endsWith(" · gratis") && gratis.titel.includes("nichts gebucht"));
console.log("ok: Gemini Live line of the cost widget");

const HOEHEN = { uhr: 100, ki: 230, kosten: 230, system: 320, wetter: 110, gedaechtnis: 140 };
const alle = (orte) => Object.keys(HOEHEN).map((id) => ({ id, voll: HOEHEN[id], kurz: 40, ort: (orte || {})[id] }));
const flaeche = (breite, hoehe, spalten) => ({ breite, hoehe, oben: 80, fenster: 232, spalten });

function pruefen(r, fl, rechts) {
  const kasten = Object.entries(r).map(([id, p]) => ({ id, x: p.x, y: p.y, h: p.zu ? 40 : HOEHEN[id] }));
  for (const a of kasten) {
    assert.ok(a.x >= 8 && a.x + 232 <= fl.breite - 8 && a.y >= fl.oben && a.y + a.h <= fl.hoehe - 8, a.id + " is off screen");
    if (rechts) assert.ok(a.x + 232 <= rechts, a.id + " lies over the chat panel");
    for (const b of kasten) {
      if (a === b) continue;
      assert.ok(a.x + 232 <= b.x || b.x + 232 <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y, a.id + " overlaps " + b.id);
    }
  }
}

// big monitor: two columns, everything open
let fl = flaeche(1920, 1080, 2), r = plaetze(alle(), fl);
pruefen(r, fl, 1920 - 464);
assert.ok(Object.values(r).every((p) => !p.zu));
assert.deepStrictEqual([...new Set(Object.values(r).map((p) => p.x))].sort((a, b) => a - b), [12, 254]);
console.log("ok: two columns on a wide screen, nothing overlaps");

// laptop: one column, the less important windows start collapsed, the system window stays open
fl = flaeche(1536, 864, 1); r = plaetze(alle(), fl);
pruefen(r, fl, 1536 - 377);
assert.ok(Object.values(r).every((p) => p.x === 12));
assert.deepStrictEqual([r.system.zu, r.uhr.zu, r.gedaechtnis.zu, r.kosten.zu], [false, false, true, true]);
console.log("ok: one column collapses from the unimportant end");

// saved positions stay, and what does not fit any more is pulled back onto the screen without changing the saved value
const orte = { system: { x: 700, y: 400, zu: false }, uhr: { x: 5000, y: -50, zu: true } };
fl = flaeche(1920, 1080, 2); r = plaetze(alle(orte), fl);
assert.deepStrictEqual([r.system.x, r.system.y, r.system.zu], [700, 400, false]);
assert.deepStrictEqual([r.uhr.x, r.uhr.y, r.uhr.zu], [1920 - 232 - 8, 80, true]);
r = plaetze(alle(orte), flaeche(1000, 600, 1));
assert.deepStrictEqual([r.system.x, r.system.y], [700, 600 - 320 - 8]);
assert.deepStrictEqual(orte.uhr, { x: 5000, y: -50, zu: true });
console.log("ok: saved positions are kept and clamped to the window");

// a newly shown window takes a free place instead of covering a saved one
r = plaetze(alle({ uhr: { x: 12, y: 80, zu: false } }), flaeche(1920, 1080, 2));
pruefen(r, flaeche(1920, 1080, 2));
console.log("ok: new windows avoid the saved ones");

// sizes chosen by the user are kept, clamped to the screen, and respected by the free windows; automatic ones stay free
const gross = { system: { x: 12, y: 80, zu: false, b: 480, h: 600 }, wetter: { x: 900, y: 80, zu: true, b: 400, h: 300 } };
r = plaetze(alle(gross), flaeche(1920, 1080, 2));
assert.deepStrictEqual(r.system, { x: 12, y: 80, zu: false, b: 480, h: 600 });
assert.deepStrictEqual(r.wetter, { x: 900, y: 80, zu: true, b: 400, h: 300 }, "a collapsed window remembers its height");
assert.deepStrictEqual(Object.keys(r.uhr).sort(), ["x", "y", "zu"], "no size for windows the user never resized");
for (const id of ["uhr", "ki", "kosten", "gedaechtnis"]) {
  const p = r[id], h = p.zu ? 40 : HOEHEN[id];
  assert.ok(p.x >= 12 + 480 || p.x + 232 <= 12 || p.y >= 80 + 600 || p.y + h <= 80, id + " lies over the wide window");
}
r = plaetze(alle({ system: { x: 700, y: 400, zu: false, b: 5000, h: 5000 }, uhr: { x: 12, y: 80, zu: false, b: 10, h: 10 } }), flaeche(1000, 700, 1));
assert.deepStrictEqual(r.system, { x: 8, y: 80, zu: false, b: 984, h: 612 });
assert.deepStrictEqual([r.uhr.b, r.uhr.h], [190, 96]);
assert.deepStrictEqual(gross.system.b, 480, "saved values are not changed");
console.log("ok: user sizes are kept within limits");

// windows opened by a click: which ones are open is kept over a reload until they are closed
const ablage = new Map(), speicher = { getItem: (k) => (ablage.has(k) ? ablage.get(k) : null), setItem: (k, v) => ablage.set(k, v) };
const auf = w.Jarvis.offeneFenster(speicher);
assert.deepStrictEqual([...auf.liste()], [], "nothing open at first");
auf.setzen("leitstand", true); auf.setzen("mailbot", true); auf.setzen("leitstand", true);
assert.deepStrictEqual([...w.Jarvis.offeneFenster(speicher).liste()], ["mailbot", "leitstand"], "after a reload: the same, each once");
auf.setzen("mailbot", false);
assert.deepStrictEqual([...auf.liste()], ["leitstand"], "closed stays closed");
ablage.set("jarvis-fenster-auf", "kaputt");
assert.deepStrictEqual([...auf.liste()], [], "a broken value counts as none");
const voll = w.Jarvis.offeneFenster({ getItem: () => null, setItem: () => { throw new Error("voll"); } });
voll.setzen("leitstand", true);                         // a full or private storage must not break the click
console.log("ok: windows opened by a click stay open over a reload");
