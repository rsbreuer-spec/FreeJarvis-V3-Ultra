/* Run by test_einstellungen.py with node: the plain words and layout rules of the settings page
   (web/kern/einstellungen-texte.js). stdin: {"optionen": [...]} = the schema including plugin options. */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = {};
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "kern", "einstellungen-texte.js"), "utf8"), w);
const T = w.JarvisEinstTexte;
const plain = (x) => JSON.parse(JSON.stringify(x));           // values come from another realm
const { optionen } = JSON.parse(fs.readFileSync(0, "utf8"));
const keys = new Set(optionen.map((o) => o.schluessel));
const werte = Object.fromEntries(optionen.map((o) => [o.schluessel, o.standard]));

const ohne = optionen.filter((o) => !(T.anzeigen(o).hilfe || "").trim()).map((o) => o.schluessel);
assert.deepStrictEqual(ohne, [], "options without a description");
console.log("ok: every option has a description");

const gruppen = [...new Set(optionen.map((o) => o.gruppe))];
assert.deepStrictEqual(gruppen.filter((g) => !T.BEREICHE[g]), [], "sections without an explanation");
for (const seite of ["_gedaechtnis", "_gesichter", "_geraete", "_tempo", "_plugins", "_ueber"]) assert.ok(T.BEREICHE[seite], seite);
console.log("ok: every section starts with an explanation");

const fremd = [].concat(Object.keys(T.TEXTE), Object.keys(T.ERWEITERT), Object.keys(T.AUSWAHL),
  Object.values(T.NEBEN).flat().flatMap((n) => [n.schluessel, n.nach])).filter((k) => !keys.has(k));
assert.deepStrictEqual(fremd, [], "texts for options that do not exist");
console.log("ok: no texts for unknown options");

// shown words never replace the checked values
for (const [k, t] of Object.entries(T.TEXTE)) {
  assert.deepStrictEqual(Object.keys(t).filter((f) => !["titel", "hilfe", "namen"].includes(f)), [], k);
  for (const n of Object.keys(t.namen || {})) assert.ok(optionen.find((o) => o.schluessel === k).wahl.includes(n), k + ": " + n);
}
console.log("ok: texts only change titles, help and display names");

const teile = (g, v) => { const r = T.aufteilen(g, optionen, v); return [r.basis.map((o) => o.schluessel), r.mehr.map((o) => o.schluessel)]; };
const ralph = Object.assign({}, werte, { anbieter: "openai", modell_favoriten: [], openai_url: "http://127.0.0.1:8080/v1" });
let [basis, mehr] = plain(teile("ki", ralph));
for (const k of ["ollama_url", "ollama_halten", "vorwaermen", "openai_key", "claude_key"]) assert.ok(mehr.includes(k), k);
for (const k of ["anbieter", "modell", "openai_url", "gemini_key"]) assert.ok(basis.includes(k), k);
[basis] = plain(teile("ki", Object.assign({}, ralph, { anbieter: "ollama" })));
assert.ok(basis.includes("ollama_url"));
[basis] = plain(teile("ki", Object.assign({}, ralph, { modell_favoriten: [{ anbieter: "ollama", modell: "x" }] })));
assert.ok(basis.includes("ollama_url"), "an Ollama favourite counts as use");
console.log("ok: Ollama settings are advanced while Ollama is unused");

[basis, mehr] = plain(teile("agenten", werte));
assert.deepStrictEqual([basis, mehr], [["agent_max_schritte", "agent_max_minuten", "agent_max_eur"], ["agent_modus"]]);
console.log("ok: missions show three limits, the technical one is advanced");

[basis] = plain(teile("sehen", werte));
assert.strictEqual(basis.indexOf("sehen_cloud"), basis.indexOf("sehen_anbieter") + 1);
[basis] = plain(teile("pc", werte));
assert.deepStrictEqual(basis, ["pc_an", "pc_ordner", "pc_programme", "pc_schreiben", "pc_cloud", "pc_nachfragen"]);
assert.ok(plain(teile("datenschutz", werte))[0].includes("sehen_cloud"), "still listed under privacy");
console.log("ok: cloud permissions appear next to the feature");

const bild = optionen.find((o) => o.schluessel === "sehen_anbieter");
assert.deepStrictEqual(plain(T.bildWahl(bild, "lokal").wahl), ["gemini", "lokal"]);
assert.deepStrictEqual(plain(T.bildWahl(bild, "wie_ki").wahl), ["gemini", "lokal", "wie_ki"]);
console.log("ok: vision AI offers Gemini and local");

assert.strictEqual(T.nameAusPfad("C:\\Programme\\Spotify\\Spotify.exe"), "Spotify");
assert.strictEqual(T.nameAusPfad("E:\\Eigene Projekte\\"), "Eigene Projekte");
assert.deepStrictEqual(plain(T.pfadZeilen([{ name: "", pfad: "" }, { name: "", pfad: "D:\\Fotos" }, { name: "Alt", pfad: "D:\\x" }])),
  [{ name: "Fotos", pfad: "D:\\Fotos" }, { name: "Alt", pfad: "D:\\x" }]);
console.log("ok: empty rows are dropped, missing names come from the path");

assert.strictEqual(T.istGmail({ mail_server: "imap.gmail.com" }), true);
assert.strictEqual(T.istGmail({ mail_server: "imap.gmx.net" }), false);
const neu = { mail_an: true, mail_benutzer: " a@gmail.com ", mail_passwort: "abcd efgh ijkl mnop" };
assert.deepStrictEqual(plain(T.mailWerte("gmail", neu)), { mail_an: true, mail_benutzer: "a@gmail.com",
  mail_passwort: "abcdefghijklmnop", mail_server: "imap.gmail.com", mail_port: 993, mail_ssl: true });
assert.strictEqual(T.mailWerte("gmail", { mail_passwort: "••••mnop" }).mail_passwort, "••••mnop");
assert.deepStrictEqual(plain(T.mailWerte("andere", neu)), neu);
assert.strictEqual(T.GMAIL.seite, "https://myaccount.google.com/apppasswords");
console.log("ok: the Gmail path sets server, port and encryption");

// plugin options and the server's are all valid inputs of the Gmail preset
for (const k of ["mail_server", "mail_port", "mail_ssl"]) assert.ok(keys.has(k), k);
