/* Run by test_zentrale.py with node: the voice list in the header of the Zentrale (app/shell.js). */
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");

const w = { Jarvis: {}, document: { addEventListener: () => {}, getElementById: () => null }, addEventListener: () => {} };
w.window = w;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "web", "app", "shell.js"), "utf8"), w);
// values come from another realm: compare plain copies
const eintraege = (werte, live) => JSON.parse(JSON.stringify(w.Jarvis.stimmEintraege(werte, live)));
const nach = (l) => Object.fromEntries(l.eintraege.map((e) => [e.wert, e]));

const werte = { stimme: "browser", phonon_stimme: "anton", ersatz_an: true, ersatz_stimme_lokal: true,
  sprachmodus: "gemini_live", geminilive_stimme: "Charon" };
const bereit = { modus: "gemini_live", bereit: true, grund: "" };

let l = eintraege(werte, bereit);
assert.deepStrictEqual(l.eintraege.map((e) => e.text), ["Gemini Live · Gespräch (Charon)", "Phonon · Anton", "Phonon · Jette", "Browser"]);
assert.deepStrictEqual([l.gewaehlt, l.zusatz], ["live", ""]);
assert.ok(!l.eintraege.some((e) => /claude/i.test(e.text)), "Claude is a model, not a voice");
console.log("ok: the four voices, Live selected while the microphone button starts Live");

const e = nach(l);
assert.deepStrictEqual(e.live.werte,
  { sprachmodus: "gemini_live", geminilive_selbst_denken: true, stimme: "phonon", phonon_stimme: "anton", ersatz_stimme_lokal: true });
assert.deepStrictEqual(e.anton.werte,
  { sprachmodus: "klassisch", stimme: "phonon", phonon_stimme: "anton", ersatz_stimme_lokal: true });
assert.deepStrictEqual(e.jette.werte,
  { sprachmodus: "klassisch", stimme: "phonon", phonon_stimme: "jette", ersatz_stimme_lokal: true });
assert.deepStrictEqual(e.browser.werte, { sprachmodus: "klassisch", stimme: "browser", ersatz_stimme_lokal: false });
console.log("ok: each entry writes the existing settings");

const gewaehlt = (mehr, live) => { const x = eintraege(Object.assign({}, werte, mehr), live); return [x.gewaehlt, x.zusatz]; };
const klassisch = { modus: "klassisch", bereit: true, grund: "" };
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch", stimme: "phonon", phonon_stimme: "jette" }, klassisch), ["jette", ""]);
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch", ersatz_stimme_lokal: false }, klassisch), ["browser", ""]);
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch", ersatz_an: false }, klassisch), ["browser", ""]);
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch" }, klassisch), ["", "lokal (Ersatz-Stimme)"]);
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch", stimme: "elevenlabs" }, klassisch), ["", "ElevenLabs"]);
assert.deepStrictEqual(gewaehlt({ sprachmodus: "klassisch", stimme: "aus" }, klassisch), ["", "Stimme aus"]);
console.log("ok: the list shows what is really set");

// Live chosen but impossible (no key): disabled with the reason, the classic voice is shown
l = eintraege(Object.assign({}, werte, { stimme: "phonon", geminilive_stimme: "Kore" }),
  { modus: "klassisch", bereit: false, grund: "Kein Gemini-Schlüssel eingetragen." });
assert.deepStrictEqual([l.eintraege[0].text, l.eintraege[0].gesperrt, l.eintraege[0].tipp, l.gewaehlt],
  ["Gemini Live · Gespräch (Kore) – nicht verfügbar", true, "Kein Gemini-Schlüssel eingetragen.", "anton"]);
console.log("ok: an unavailable Live call is marked");

// without the plugin: no Live entry, and its setting is never written
l = eintraege({ stimme: "phonon", phonon_stimme: "anton", ersatz_an: true, ersatz_stimme_lokal: true }, null);
assert.deepStrictEqual(l.eintraege.map((x) => x.wert), ["anton", "jette", "browser"]);
assert.ok(l.eintraege.every((x) => !("sprachmodus" in x.werte)));
console.log("ok: without Gemini Live only the other voices");

// a server that was started before the new setting: it is not written, and "Browser" waits for the restart
const alt = Object.assign({}, werte);
delete alt.ersatz_stimme_lokal;
l = eintraege(alt, bereit);
assert.ok(l.eintraege.every((x) => !("ersatz_stimme_lokal" in x.werte)));
assert.deepStrictEqual([nach(l).browser.gesperrt, nach(l).browser.text], [true, "Browser – erst nach Jarvis-Neustart"]);
assert.strictEqual(nach(eintraege(Object.assign({}, alt, { ersatz_an: false }), bereit)).browser.gesperrt, false);
console.log("ok: with the old server everything but the pure browser voice works at once");

// who thinks, who speaks (#kopf-wer): the voice is only the mouth, unless Gemini Live thinks itself
const wer = (mehr, live) => { const x = eintraege(Object.assign({}, werte, mehr), live); return [x.mund, x.selbst]; };
assert.deepStrictEqual(wer({ geminilive_stimme: "Charon", sprachmodus: "gemini_live" }, Object.assign({ gehirn: "modell" }, bereit)), ["Charon", false]);
assert.deepStrictEqual(wer({ geminilive_stimme: "Charon", sprachmodus: "gemini_live" }, Object.assign({ gehirn: "gemini" }, bereit)), ["Charon", true]);
assert.deepStrictEqual(wer({ sprachmodus: "klassisch", stimme: "phonon", phonon_stimme: "jette" }, Object.assign({ gehirn: "gemini" }, klassisch)), ["Jette", false]);
assert.deepStrictEqual(wer({ sprachmodus: "klassisch", stimme: "aus" }, klassisch), ["", false]);
const anzeige = (l) => JSON.parse(JSON.stringify(w.Jarvis.werAnzeige(l)));
assert.deepStrictEqual(anzeige({ gehirn: "Bonsai 27B", mund: "Charon", selbst: false }).text, "Bonsai 27B denkt · Charon spricht");
const selbst = anzeige({ gehirn: "Bonsai 27B", mund: "Charon", selbst: true });
assert.deepStrictEqual([selbst.text, selbst.art], ["Gemini Live denkt · Charon spricht", "selbst"]);
assert.ok(selbst.titel.includes("nicht Bonsai 27B"));
assert.strictEqual(anzeige({ gehirn: "Bonsai 27B", mund: "", selbst: false }).text, "Bonsai 27B denkt · stumm");
assert.strictEqual(anzeige({ gehirn: "", mund: "Anton" }).text, "", "nothing before the model list is known");
const laedt = anzeige({ gehirn: "Bonsai 27B", mund: "Charon", wach: "laedt" });
assert.deepStrictEqual([laedt.text, laedt.art], ["Bonsai 27B lädt … · Charon spricht", "laedt"]);
assert.ok(laedt.titel.includes("wartet"));
assert.strictEqual(anzeige({ gehirn: "Bonsai 27B", mund: "Jette", wach: "bereit" }).text, "Bonsai 27B bereit · Jette spricht");
assert.strictEqual(w.Jarvis.gehirnName({ anbieter: "openai", modell: "bonsai-2.5-27b",
  favoriten: [{ anbieter: "openai", modell: "bonsai-2.5-27b", name: "Bonsai 27B" }] }), "Bonsai 27B");
assert.strictEqual(w.Jarvis.gehirnName({ anbieter: "claude", modell: "claude-sonnet-5-5", favoriten: [] }), "claude-sonnet-5-5");
console.log("ok: the header says who thinks and who speaks");
