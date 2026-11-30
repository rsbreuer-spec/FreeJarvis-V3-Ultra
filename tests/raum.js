/* Run by test_zentrale.py with node: geometry and window state of the workspace (app/fenster.js), the weather picture
   (app/wetterbild.js) and what Gemini's window tools do (plugins/geminilive/web/leinwand.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const WURZEL = path.join(__dirname, "..");

const w = { Jarvis: {}, document: { addEventListener: () => {} }, addEventListener: () => {} };
w.window = w;
vm.createContext(w);
for (const s of ["web/app/fenster.js", "web/app/wetterbild.js", "plugins/geminilive/web/leinwand.js"]) {
  vm.runInContext(fs.readFileSync(path.join(WURZEL, s), "utf8"), w, { filename: s });
}
const R = w.Jarvis.raum;
// values come from another realm: compare plain copies
const gleich = (a, b, text) => assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b, text);
const fl = { breite: 1920, hoehe: 1080, oben: 80 };
const G = { minB: 200, minH: 100, maxB: 700 };

// ------------------------------------------------------------ windows: limits
gleich(R.klemmen({ x: 100, y: 200, b: 300, h: 250 }, fl, G), { x: 100, y: 200, b: 300, h: 250 });
gleich(R.klemmen({ x: -50, y: 0, b: 20, h: 20 }, fl, G), { x: 8, y: 80, b: 200, h: 100 }, "never under the header, never tiny");
gleich(R.klemmen({ x: 5000, y: 5000, b: 5000, h: 5000 }, fl, G), { x: 1920 - 8 - 700, y: 80, b: 700, h: 992 });
gleich(R.klemmen({ x: 900, y: 400, b: 600, h: 500 }, { breite: 360, hoehe: 400, oben: 80 }, G),
  { x: 8, y: 80, b: 344, h: 312 }, "a window larger than the screen shrinks to it");
console.log("ok: windows stay on the screen within their limits");

// ------------------------------------------------------------ resizing: the opposite side stays
const s = { x: 400, y: 300, b: 300, h: 200 };
gleich(R.groesse(s, "se", 50, 40, fl, G), { x: 400, y: 300, b: 350, h: 240 });
gleich(R.groesse(s, "nw", -50, -40, fl, G), { x: 350, y: 260, b: 350, h: 240 });
gleich(R.groesse(s, "e", 50, 999, fl, G), { x: 400, y: 300, b: 350, h: 200 }, "an edge changes one direction only");
gleich(R.groesse(s, "n", 999, 50, fl, G), { x: 400, y: 350, b: 300, h: 150 });
gleich(R.groesse(s, "w", 900, 0, fl, G), { x: 500, y: 300, b: 200, h: 200 }, "minimum width, right side stays");
gleich(R.groesse(s, "se", 9999, 9999, fl, G), { x: 400, y: 300, b: 700, h: 772 }, "maximum and screen edge");
gleich(R.groesse(s, "nw", -9999, -9999, fl, G), { x: 8, y: 80, b: 692, h: 420 });
console.log("ok: resizing by edges and corners");

// ------------------------------------------------------------ orb
const frei = R.frei(fl, 498, { x: 1468, y: 80, b: 440, h: 988 });
gleich(frei, { x: 498, y: 80, b: 958, h: 966 });
const heim = R.orbHeim(frei), seite = R.orbSeite(frei);
assert.ok(heim.d >= 250 && heim.d <= 440, "smaller than the old stage");
assert.ok(Math.abs(heim.x + heim.d / 2 - (frei.x + frei.b / 2)) <= 1, "in the middle");
assert.ok(seite.d < heim.d && seite.d >= 150, "aside: smaller");
assert.strictEqual(seite.x + seite.d, frei.x + frei.b, "aside: top right");
assert.strictEqual(seite.y, frei.y);
// chat on the left, or closed
gleich(R.frei(fl, 12, { x: 8, y: 80, b: 400, h: 900 }), { x: 420, y: 80, b: 1488, h: 966 });
assert.strictEqual(R.frei(fl, 256, null).b, 1920 - 12 - 256);
assert.strictEqual(R.frei(Object.assign({ unten: 100 }, fl), 256, null).h, fl.hoehe - fl.oben - 100, "above the dock");
assert.ok(R.frei({ breite: 900, hoehe: 700, oben: 80 }, 256, { x: 270, y: 80, b: 620, h: 600 }).b >= 240, "never vanishes");
gleich(R.orbKlemmen({ x: 5000, y: -100, d: 20 }, fl), { x: 1920 - 8 - 150, y: 80, d: 150 });
gleich(R.orbGroesse({ x: 600, y: 400, d: 300 }, 50, fl), { x: 550, y: 350, d: 400 }, "grows around its centre");
assert.strictEqual(R.orbGroesse({ x: 600, y: 400, d: 300 }, -999, fl).d, 150);
console.log("ok: orb home, aside, limits");

// ------------------------------------------------------------ dock
const dm = { b: 400, h: 66 };
gleich(R.dockHeim(frei, dm, fl), { x: 498 + (958 - 400) / 2, y: 1080 - 24 - 66 }, "bottom, in the middle of the free area");
gleich(R.dockHeim(R.frei(fl, 12, null), dm, fl).x, 760, "no windows: the middle of the screen");
assert.strictEqual(R.dockHeim({ x: 1700, y: 80, b: 240, h: 600 }, dm, fl).x, 1920 - 8 - 400, "never off the screen");
gleich(R.dockPlatz({ x: 0, y: 0 }, dm, fl), { x: 8, y: 80 }, "top left: below the header");
gleich(R.dockPlatz({ x: 1, y: 1 }, dm, fl), { x: 1920 - 8 - 400, y: 1080 - 8 - 66 });
gleich(R.dockPlatz({ x: 7, y: -3 }, dm, fl), { x: 1512, y: 80 }, "a broken memory stays on the screen");
const gezogen = R.dockAnteil({ x: 300, y: 500 }, dm, fl);
gleich(R.dockPlatz(gezogen, dm, fl), { x: 300, y: 500 }, "remembered where it was dropped");
gleich(R.dockPlatz(R.dockAnteil({ x: -999, y: 9999 }, dm, fl), dm, fl), { x: 8, y: 1006 }, "cannot be dragged out");
const klein = { breite: 1000, hoehe: 600, oben: 80 };
gleich(R.dockPlatz(R.dockAnteil({ x: 1512, y: 1006 }, dm, fl), dm, klein), { x: 592, y: 526 }, "an edge stays an edge");
const mitte = R.dockPlatz({ x: 0.5, y: 0.5 }, dm, klein);
assert.ok(Math.abs(mitte.x + 200 - 500) <= 1, "the middle stays the middle");
gleich(R.dockPlatz({ x: 1, y: 1 }, dm, { breite: 360, hoehe: 120, oben: 80 }), { x: 8, y: 80 }, "wider than the window");
console.log("ok: the dock keeps its place relative to the window and stays visible");

// ------------------------------------------------------------ where new windows of Jarvis go
const ueberlappt = (a, b) => a.x < b.x + b.b && b.x < a.x + a.b && a.y < b.y + b.h && b.y < a.y + a.h;
const belegt = [{ x: seite.x, y: seite.y, b: seite.d, h: seite.d }];
for (let i = 0; i < 3; i++) {
  const p = R.platz({ b: 440, h: 400 }, belegt, frei);
  assert.ok(p.x >= frei.x && p.x + p.b <= frei.x + frei.b && p.y >= frei.y && p.y + p.h <= frei.y + frei.h, "inside the free area");
  for (const o of belegt) assert.ok(!ueberlappt(p, o), "window " + i + " covers another one or the orb");
  belegt.push(p);
}
// narrow free area (1024 px screen): below the orb, lower if needed
const eng = { x: 256, y: 80, b: 404, h: 654 };
const orbEng = { x: 510, y: 80, b: 150, h: 150 };
const p = R.platz({ b: 480, h: 600 }, [orbEng], eng);
assert.strictEqual(p.b, 404);
assert.ok(!ueberlappt(p, orbEng) && p.y + p.h <= 734);
// no free place left: cascade, still inside
const voll = R.platz({ b: 404, h: 600 }, [{ x: 256, y: 80, b: 404, h: 654 }], eng);
assert.ok(voll.x >= 256 && voll.y >= 80 && voll.y + voll.h <= 734);
assert.strictEqual(R.platz({ b: 404, h: 600 }, [{ x: 256, y: 80, b: 404, h: 654 }], eng, true), null, "strict: no free place");
console.log("ok: new windows take free places beside the orb");

// ------------------------------------------------------------ which window is meant
assert.strictEqual(R.kennung("Wochenplan: Küche & Bar!"), "wochenplan-küche-bar");
assert.strictEqual(R.kennung("  "), "fenster");
assert.ok(R.kennung("x".repeat(90)).length <= 40);
const liste = [{ id: "plan", titel: "Wochenplan", z: 11 }, { id: "preise", titel: "Preise im Vergleich", z: 13 },
  { id: "wetterlage", titel: "Wetterlage", z: 12 }];
const zu = (a) => R.zuSchliessen(liste, a);
gleich(zu({}), ["preise"], "without a name: the window in front");
gleich(zu(undefined), ["preise"]);
gleich(zu({ fenster: "plan" }), ["plan"]);
gleich(zu({ fenster: "Wochenplan" }), ["plan"], "by title");
gleich(zu({ fenster: "vergleich" }), ["preise"], "by a part of the title");
gleich(zu({ fenster: "gibtsnicht" }), [], "an unknown name closes nothing");
gleich(zu({ alle: true }), ["plan", "preise", "wetterlage"]);
gleich(zu({ fenster: "alle" }), ["plan", "preise", "wetterlage"]);
gleich(R.zuSchliessen([], {}), []);
console.log("ok: closing by id, title, front window or all");

// ------------------------------------------------------------ Gemini's tools in the Zentrale (simulated call)
const aufrufe = [];
let fenster = [];
w.Jarvis.jarvisFenster = {
  zeigen: (o) => { aufrufe.push(o); const id = R.kennung(o.id || o.titel); fenster = fenster.filter((f) => f.id !== id).concat({ id, titel: o.titel }); return id; },
  schliessen: (a) => {
    const ids = R.zuSchliessen(fenster.map((f, i) => Object.assign({ z: i }, f)), a);
    const weg = fenster.filter((f) => ids.includes(f.id)).map((f) => f.titel);
    fenster = fenster.filter((f) => !ids.includes(f.id));
    return { zu: weg, offen: fenster };
  },
  liste: () => fenster,
};
let antwort = w.Leinwand.zeigen({ titel: "Wochenplan", art: "plan", fenster: "plan", punkte: ["a"] });
assert.ok(antwort.includes("(fenster: plan)"), antwort);
assert.deepStrictEqual([aufrufe[0].id, aufrufe[0].titel, aufrufe[0].art, typeof aufrufe[0].fuellen], ["plan", "Wochenplan", "plan", "function"]);
antwort = w.Leinwand.zeigen({ titel: "Preise", art: "tabelle" });
assert.ok(antwort.includes("„Wochenplan“") && antwort.includes("fenster: preise"), "Gemini learns which windows are open");
assert.ok(w.Leinwand.schliessen({ fenster: "gibtsnicht" }).startsWith("Kein Fenster namens"));
antwort = w.Leinwand.schliessen({});
assert.ok(antwort.startsWith("Geschlossen: „Preise“."), antwort);
antwort = w.Leinwand.schliessen({ alle: true });
assert.ok(antwort.includes("Es ist kein Fenster mehr offen."), antwort);
assert.strictEqual(w.Leinwand.schliessen({}), "Es war kein Fenster offen. Es ist kein Fenster mehr offen.");
console.log("ok: leinwand_zeigen and leinwand_schliessen");

// ------------------------------------------------------------ weather pictures
const teile = (symbol, hell) => w.Jarvis.wetterTeile(symbol, hell);
gleich(teile("sonne", true), ["sonne"]);
gleich(teile("sonne", false), ["mond"]);
gleich(teile("mond", false), ["mond"]);
gleich(teile("wolkig", true), ["sonne-hinten", "wolke"]);
gleich(teile("wolkig", false), ["mond-hinten", "wolke"]);
for (const [symbol, teil] of [["regen", "regen"], ["schnee", "schnee"], ["gewitter", "blitz"], ["nebel", "nebel"], ["bedeckt", "wolke"]]) {
  assert.ok(teile(symbol, true).includes(teil), symbol);
}
gleich(teile("unbekannt", true), ["wolke"]);
console.log("ok: weather pictures for every symbol");
