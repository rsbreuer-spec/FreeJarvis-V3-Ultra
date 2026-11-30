/* Run by test_modellwahl.py with node: what the model list in the header of the Zentrale shows (app/shell.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {}, getElementById: () => null }, addEventListener: () => {} };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "shell.js"), "utf8"), w);
// values come from another realm: compare plain copies
const eintraege = (r, alle) => JSON.parse(JSON.stringify(w.Jarvis.modellEintraege(r, alle)));
const werte = (l) => l.gruppen.flatMap((g) => g.eintraege.map((e) => e.wert));

const antwort = {
  anbieter: "gemini", modell: "gemini-4-neon", orte: { openai: "lokal", gemini: "cloud", claude: "cloud" },
  liste: { openai: { ok: true, modelle: ["bonsai"] }, gemini: { ok: true, modelle: ["gemini-4-neon", "gemini-x"] },
    claude: { ok: false, modelle: [], fehler: "Kein Claude-Schlüssel eingetragen." } },
  favoriten: [
    { name: "Gemini Neon", anbieter: "gemini", modell: "gemini-4-neon", verfuegbar: true, grund: "" },
    { name: "Claude Sonnet", anbieter: "claude", modell: "claude-sonnet", verfuegbar: false, grund: "kein Schlüssel" },
  ],
};

let l = eintraege(antwort, false);
assert.deepStrictEqual(werte(l), ["gemini|gemini-4-neon", "claude|claude-sonnet"]);
assert.deepStrictEqual(l.gruppen.map((g) => g.titel), ["Cloud"]);
assert.deepStrictEqual(l.gruppen[0].eintraege.map((e) => [e.text, !!e.gesperrt]),
  [["Gemini Neon", false], ["Claude Sonnet – kein Schlüssel", true]]);
assert.deepStrictEqual([l.gewaehlt, l.zusatz, l.schalter], ["gemini|gemini-4-neon", "", "Alle Modelle anzeigen"]);
console.log("ok: by default only the favourites, unavailable ones disabled");

// local and cloud favourites in their own groups, local first; the model with its own local address stays local
// even while the provider's current address points to the cloud
const bonsai = { name: "Bonsai", anbieter: "openai", modell: "bonsai", verfuegbar: true, grund: "",
  werte: { openai_url: "http://127.0.0.1:8080/v1" } };
for (const ort of ["lokal", "cloud"]) {
  l = eintraege(Object.assign({}, antwort, { orte: Object.assign({}, antwort.orte, { openai: ort }),
    favoriten: antwort.favoriten.concat(bonsai) }), false);
  assert.deepStrictEqual(l.gruppen.map((g) => [g.titel, g.eintraege.map((e) => e.text)]),
    [["Lokal", ["Bonsai"]], ["Cloud", ["Gemini Neon", "Claude Sonnet – kein Schlüssel"]]]);
}
console.log("ok: favourites grouped into local and cloud");

l = eintraege(antwort, true);
assert.deepStrictEqual(werte(l), ["openai|bonsai", "gemini|gemini-4-neon", "gemini|gemini-x", ""]);
assert.deepStrictEqual([l.gewaehlt, l.schalter], ["gemini|gemini-4-neon", "Nur Favoriten anzeigen"]);
console.log("ok: all models on request");

l = eintraege(Object.assign({}, antwort, { modell: "gemini-x" }), false);
assert.deepStrictEqual([l.gewaehlt, l.zusatz], ["", "gemini-x"]);
l = eintraege(Object.assign({}, antwort, { modell: "" }), false);
assert.deepStrictEqual([l.gewaehlt, l.zusatz], ["", "automatisch"]);
console.log("ok: a current model outside the list is still shown");

l = eintraege(Object.assign({}, antwort, { favoriten: [] }), false);
assert.deepStrictEqual([werte(l).length, l.schalter], [4, ""]);
console.log("ok: without favourites every model, without the switch");
