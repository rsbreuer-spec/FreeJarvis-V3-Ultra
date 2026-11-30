/* Run by test_zentrale.py with node: voice by call in app/stimme.js ("Jette, wie wird das Wetter?"). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {}, getElementById: () => null }, addEventListener: () => {} };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "stimme.js"), "utf8"), w);
const ruf = (text, weckwort) => JSON.parse(JSON.stringify(w.Jarvis.stimmeAusZuruf(text, weckwort)));

assert.deepStrictEqual(ruf("Jette, wie wird das Wetter?"), { stimme: "jette", rest: "wie wird das Wetter?" });
assert.deepStrictEqual(ruf("jette wie wird das wetter"), { stimme: "jette", rest: "wie wird das wetter" });
assert.deepStrictEqual(ruf("Hallo Jette. Wie spät ist es?"), { stimme: "jette", rest: "Wie spät ist es?" });
assert.deepStrictEqual(ruf("Jarvis, Anton, was ist 17 mal 23?"), { stimme: "anton", rest: "was ist 17 mal 23?" });
assert.deepStrictEqual(ruf("Charon, erzähl einen Witz"), { stimme: "live", rest: "erzähl einen Witz" });
assert.deepStrictEqual(ruf("Sharon, erzähl einen Witz"), { stimme: "live", rest: "erzähl einen Witz" });
assert.deepStrictEqual(ruf("Gemini: was steht an?"), { stimme: "live", rest: "was steht an?" });
assert.deepStrictEqual(ruf("Jetter!"), { stimme: "jette", rest: "" });
console.log("ok: a voice name first, tolerant");

assert.deepStrictEqual(ruf("Wie wird das Wetter?"), { stimme: null, rest: "Wie wird das Wetter?" });
assert.deepStrictEqual(ruf("Ruf Jette an"), { stimme: null, rest: "Ruf Jette an" }, "only as the first word");
assert.deepStrictEqual(ruf(""), { stimme: null, rest: "" });
assert.deepStrictEqual(ruf("Computer, Jette, Licht an", "Computer"), { stimme: "jette", rest: "Licht an" },
  "the wake word as set may come first");
assert.deepStrictEqual(ruf("Computer, Jette, Licht an"), { stimme: null, rest: "Computer, Jette, Licht an" });
console.log("ok: without a name the text stays as it is");
