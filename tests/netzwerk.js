/* Run by test_netzwerk.py with node: the history chart of the widget „Netzwerk“ (app/widgets.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {} }, addEventListener: () => {},
  matchMedia: () => ({ matches: false, addEventListener: () => {} }), ResizeObserver: class { observe() {} } };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "widgets.js"), "utf8"), w);
const punkte = w.Jarvis.netzPunkte;

// [age in s, rx, tx]: now is at the right edge, 300 s ago at the left, the maximum at the top
const verlauf = [[300, 0, 10], [150, 5, 0], [0, 10, 0]];
assert.strictEqual(punkte(verlauf, 1, 300, 10), "0.00,39.00 50.00,20.00 100.00,1.00");
assert.strictEqual(punkte(verlauf, 2, 300, 10), "0.00,1.00 50.00,39.00 100.00,39.00");
console.log("ok: age to the left, rate upwards");

// values outside the chart stay at its edges, nothing recorded draws nothing
assert.strictEqual(punkte([[400, 99, 0]], 1, 300, 10), "0.00,1.00");
assert.strictEqual(punkte([], 1, 300, 10), "");
assert.strictEqual(punkte(undefined, 1, 300, 10), "");
console.log("ok: limits of the chart");
