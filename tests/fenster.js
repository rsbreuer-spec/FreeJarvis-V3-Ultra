/* Run by test_zentrale.py with node: where the widget windows of the Zentrale stand (app/widgets.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {} }, addEventListener: () => {},
  matchMedia: () => ({ matches: false, addEventListener: () => {} }), ResizeObserver: class { observe() {} } };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "widgets.js"), "utf8"), w);
// values come from another realm: compare plain copies
const plaetze = (liste, fl) => JSON.parse(JSON.stringify(w.Jarvis.fensterPlaetze(liste, fl)));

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
