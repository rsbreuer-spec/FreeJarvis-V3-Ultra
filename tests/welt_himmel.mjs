// Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
// World map helpers: sun, day and night, tile positions, flight tracks (run by tests/test_welt_globus.py)
import assert from "node:assert/strict";
import * as H from "../web/app/welt-himmel.js";

const nah = (ist, soll, toleranz, was) => assert.ok(Math.abs(ist - soll) <= toleranz, `${was}: ${ist} statt ${soll}`);
const am = (t) => H.sonne(new Date(t));

nah(am("2026-03-20T14:46:00Z").lat, 0, 0.05, "equinox");
nah(am("2026-06-21T08:25:00Z").lat, 23.44, 0.05, "june solstice");
nah(am("2026-12-21T20:50:00Z").lat, -23.44, 0.05, "december solstice");
// noon: the sun stands near the zero meridian, off by the equation of time (about -14 min in February, +16 in November)
nah(am("2026-02-11T12:00:00Z").lon, 3.55, 0.3, "february");
nah(am("2026-11-03T12:00:00Z").lon, -4.1, 0.3, "november");

const s = am("2026-12-01T12:00:00Z");
nah(H.sonnenhoehe(s.lat, s.lon, s), 90, 0.001, "zenith");
nah(H.sonnenhoehe(-s.lat, s.lon + 180, s), -90, 0.001, "nadir");
for (const [lon, lat] of H.daemmerungslinie(s)) nah(H.sonnenhoehe(lat, lon, s), 0, 0.001, "terminator " + lon);
assert.equal(H.nachtanteil(10), 0);
assert.equal(H.nachtanteil(-20), 1);
assert.ok(H.nachtanteil(-6) > 0.4 && H.nachtanteil(-6) < 0.6);

nah(H.kachelPunkt(0, 0, 0, 0, 0).lat, 85.0511, 0.001, "top of the map");
assert.deepEqual(H.kachelPunkt(1, 1, 1, 0, 0), { lon: 0, lat: 0 });

assert.equal(H.entrollen(179, -179), 181);
assert.equal(H.entrollen(-179, 179), -181);
assert.deepEqual([H.hoehenband(0), H.hoehenband(5000), H.hoehenband(36000), H.hoehenband(null)], [0, 1, 4, 5]);

const spuren = new Map();
const f = (lon, lat = 0) => ({ id: "a", lon, lat, hoehe: 36000 });
H.spurenFortschreiben(spuren, [f(179)], 1);
H.spurenFortschreiben(spuren, [f(-179)], 2);
H.spurenFortschreiben(spuren, [f(-179)], 3);          // not moved: no second point
assert.deepEqual(spuren.get("a").punkte, [[179, 0], [181, 0]]);
H.spurenFortschreiben(spuren, [], 5);
assert.equal(spuren.size, 1);
H.spurenFortschreiben(spuren, [], 6);
assert.equal(spuren.size, 0);
for (let i = 0; i < 60; i++) H.spurenFortschreiben(spuren, [f(i / 10)], i);
assert.equal(spuren.get("a").punkte.length, 40);
// the data area: Europe and the Mediterranean
const g = [27, -32, 72, 45];
assert.ok(H.imGebiet(-14, 28.4, g) && H.imGebiet(-31.2, 39.4, g) && H.imGebiet(33, 35, g) && H.imGebiet(374, 50, g));
assert.ok(!H.imGebiet(-74, 40.7, g) && !H.imGebiet(10, 20, g));
const rand = H.gebietRand(g);
assert.deepEqual([rand[0], rand[rand.length - 1]], [[-32, 27], [-32, 27]]);
assert.ok(rand.length > 100 && rand.every(([x, y]) => H.imGebiet(x, y, g)));
assert.deepEqual(H.abschnitte([[-60, 50], [0, 50], [10, 50], [80, 50], [20, 50], [-60, 0], [1, 40], [2, 41]], g),
  [[[0, 50], [10, 50]], [[1, 40], [2, 41]]]);
const ecke = H.kachelPunkt(5, 17, 11, 0.25, 0.75), zurueck = H.kachelAnteil(5, 17, 11, ecke.lon, ecke.lat);
nah(zurueck.u, 0.25, 1e-9, "u");
nah(zurueck.v, 0.75, 1e-9, "v");
console.log("ok");
