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

// The list follows the settings of the server, whoever changed them: voice command, tool of a Live call ("ki_umschalten"
// sends no event the page knows), KI-Schalter, settings in another tab. The page as it runs, with a scripted server.
(async function () {
  const liste = { value: "", kinder: [], replaceChildren() { this.kinder = []; }, appendChild(k) { this.kinder.push(k); },
    addEventListener: () => {} };
  const ort = { textContent: "", className: "" }, uhren = [], start = [];
  const server = { anbieter: "gemini", modell: "gemini-4-hydrogen" };
  const bonsai = { name: "Bonsai", anbieter: "openai", modell: "bonsai", verfuegbar: true, grund: "",
    werte: { openai_url: "http://127.0.0.1:8080/v1" } };
  const hydrogen = { name: "Gemini Hydrogen", anbieter: "gemini", modell: "gemini-4-hydrogen", verfuegbar: true, grund: "" };
  const abfragen = [];
  const J = {
    el: () => ({ appendChild() {} }),
    akzent: () => {},
    api: async (pfad) => {
      abfragen.push(pfad);
      if (pfad === "/api/einstellungen") return { ok: true, werte: Object.assign({}, server) };
      if (pfad === "/api/ki/modelle") {
        return Object.assign({ ok: true, orte: { openai: "lokal", gemini: "cloud" }, liste: {},
          favoriten: [hydrogen, bonsai] }, server);
      }
      return { ok: true };
    },
  };
  const s = { Jarvis: J, navigator: {}, location: { protocol: "http:" }, CustomEvent: function () {},
    addEventListener: () => {}, dispatchEvent: () => {}, setInterval: (fn, ms) => uhren.push({ fn, ms }),
    document: { hidden: false, documentElement: { dataset: {} }, querySelector: () => null,
      addEventListener: (name, fn) => start.push(fn),
      getElementById: (id) => (id === "modellwahl" ? liste : id === "ort" ? ort : null) } };
  s.window = s;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "shell.js"), "utf8"), s);
  const warten = () => new Promise((r) => setImmediate(r));
  await start[0]();
  await warten();
  assert.strictEqual(liste.value, "gemini|gemini-4-hydrogen");
  assert.strictEqual(uhren.length, 1);
  assert.ok(uhren[0].ms <= 3000, "the list follows within seconds");

  abfragen.length = 0;
  await J.modellAbgleich();
  assert.deepStrictEqual(abfragen, ["/api/einstellungen"], "nothing changed: the model lists are not asked again");

  Object.assign(server, { anbieter: "openai", modell: "bonsai" });          // someone switched, nobody told the page
  await uhren[0].fn();
  await warten();
  assert.strictEqual(liste.value, "openai|bonsai");
  assert.deepStrictEqual([ort.textContent, ort.className], ["LOKAL", "abzeichen lokal"]);

  Object.assign(server, { anbieter: "gemini", modell: "gemini-4-hydrogen" });
  s.document.hidden = true;
  await uhren[0].fn();
  await warten();
  assert.strictEqual(liste.value, "openai|bonsai", "a hidden page does not ask");
  s.document.hidden = false;
  await uhren[0].fn();
  await warten();
  assert.deepStrictEqual([liste.value, ort.textContent], ["gemini|gemini-4-hydrogen", "CLOUD"]);
  console.log("ok: the list follows every change of the settings");
})().catch((e) => { console.error(e); process.exit(1); });
