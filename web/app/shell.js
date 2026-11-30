/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Zentrale: Rahmen (Aussehen, Navigation, Modellwahl, Zustand).
   Zustände kommen als Ereignis "jarvis-zustand" (detail: {zustand: bereit|hoeren|denken|sprechen, text?}). */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const ZUSTAND = { bereit: "Bereit", hoeren: "Ich höre …", denken: "Denke nach …", sprechen: "Spreche …" };

  // Where the orb belongs: the stage element of the Zentrale (app/zentrale.css), in page coordinates, so that it does
  // not move while a narrow page scrolls. Used by orb.js, buehne.js and bots-umlauf.js.
  J.buehne = function () {
    const e = document.querySelector("body.zentrale > .buehne"), r = e && e.getBoundingClientRect();
    if (!r || !r.width || !r.height) return { x: innerWidth / 2, y: innerHeight * 0.47, breite: innerWidth, hoehe: innerHeight };
    return { x: r.left + scrollX + r.width / 2, y: r.top + scrollY + r.height / 2, breite: r.width, hoehe: r.height };
  };

  J.toast = function (text, fehler, ms) {
    const t = J.el("div", { class: "toast" + (fehler ? " fehler" : ""), role: "status" }, text);
    document.body.appendChild(t);
    setTimeout(() => t.remove(), ms || 3500);
  };
  J.zustand = function (zustand, text) {
    window.dispatchEvent(new CustomEvent("jarvis-zustand", { detail: { zustand, text } }));
  };

  // Aussehen aus den Einstellungen: Grundfarbe, Farbschema, Bewegung. Auch die Einstellungsseite nutzt das.
  J.aussehen = function (w) {
    J.akzent(w.akzentfarbe);
    const html = document.documentElement;
    const dunkelSystem = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches;
    html.dataset.schema = w.farbschema === "auto" ? (dunkelSystem ? "dunkel" : "hell") : (w.farbschema || "dunkel");
    html.dataset.bewegung = w.bewegung || "voll";
    window.dispatchEvent(new CustomEvent("jarvis-akzent"));
  };

  const ANBIETER = { ollama: "Ollama", openai: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter", claude: "Claude" };
  const UMSCHALTEN = "__umschalten";    // the entry that switches between favourites and all models
  let modelle = null, alleZeigen = false;

  // What the model list in the header shows, from /api/ki/modelle: only the favourites, or every model if asked for
  // (or if there are no favourites). Pure, so it can be tested without a browser (tests/modellwahl.js).
  J.modellEintraege = function (r, alle) {
    const favoriten = r.favoriten || [], aktuell = r.anbieter + "|" + (r.modell || "");
    let gruppen;
    if (favoriten.length && !alle) {
      // "orte" judges a provider by the current settings. A favourite that brings its own local server address (the
      // model of the KI-Schalter) is local whatever that address is right now.
      const lokal = (f) => /^http:\/\/127\.0\.0\.1[:/]/.test((f.werte || {}).openai_url || "") || r.orte[f.anbieter] !== "cloud";
      gruppen = [["Lokal", favoriten.filter(lokal)], ["Cloud", favoriten.filter((f) => !lokal(f))]]
        .filter(([, liste]) => liste.length)
        .map(([titel, liste]) => ({ titel, eintraege: liste.map((f) => ({ wert: f.anbieter + "|" + f.modell,
          text: f.name + (f.verfuegbar ? "" : " – " + f.grund), tipp: f.modell, gesperrt: !f.verfuegbar })) }));
    } else {
      gruppen = Object.keys(ANBIETER).filter((a) => r.liste[a]).map((a) => {
        const info = r.liste[a];
        return { titel: ANBIETER[a] + (r.orte[a] === "cloud" ? " (Cloud)" : " (lokal)"), eintraege: info.ok
          ? info.modelle.map((m) => ({ wert: a + "|" + m, text: m }))
          : [{ wert: "", text: "– " + (info.fehler || "nicht verfügbar").slice(0, 60), gesperrt: true }] };
      });
    }
    const da = gruppen.some((g) => g.eintraege.some((e) => e.wert === aktuell));
    return {
      gruppen,
      gewaehlt: da ? aktuell : "",
      zusatz: da ? "" : r.modell || "automatisch",        // the current model, if the list does not have it
      schalter: favoriten.length ? (alle ? "Nur Favoriten anzeigen" : "Alle Modelle anzeigen") : "",
    };
  };

  function zeichnen() {
    const sel = $("modellwahl"), l = J.modellEintraege(modelle, alleZeigen);
    if (!sel) return;
    sel.replaceChildren();
    if (l.zusatz) sel.appendChild(J.el("option", { value: "" }, l.zusatz));
    for (const g of l.gruppen) {
      const gruppe = J.el("optgroup", { label: g.titel });
      for (const e of g.eintraege) gruppe.appendChild(J.el("option", { value: e.wert, disabled: !!e.gesperrt, title: e.tipp || "" }, e.text));
      sel.appendChild(gruppe);
    }
    if (l.schalter) sel.appendChild(J.el("option", { value: UMSCHALTEN }, l.schalter));
    sel.value = l.gewaehlt;
  }

  async function modelleLaden() {
    if (!$("modellwahl")) return;
    const r = await J.api("/api/ki/modelle");
    if (!r.ok) return;
    modelle = r;
    zeichnen();
  }

  // Jarvis switched the model itself (voice command or tool): update the list and the LOKAL/CLOUD mark without a
  // reload. During a Live call the mark belongs to the call and is set when it ends.
  let ortOffen = false;
  async function nachWechsel() {
    ortOffen = true;
    await modelleLaden();
    ortZeigen();
  }
  function ortZeigen() {
    const o = $("ort");
    if (!ortOffen || !modelle || !o || (J.mikroErsatz && J.mikroErsatz.laeuft())) return;
    ortOffen = false;
    const cloud = modelle.orte[modelle.anbieter] === "cloud";
    o.textContent = cloud ? "CLOUD" : "LOKAL";
    o.className = "abzeichen " + (cloud ? "cloud" : "lokal");
  }
  window.addEventListener("jarvis-werkzeug", (e) => {
    const name = (e.detail || {}).name;
    if (name === "modell_gewechselt") nachWechsel();
    else if (name === "ki_modell_wechseln") setTimeout(nachWechsel, 1500);     // announced before the tool has run
  });
  window.addEventListener("jarvis-mikro", ortZeigen);

  // The dock at the bottom opens and closes the conversations and the chat. The dot under an entry follows the window
  // itself, whoever opened or closed it (its close button, an approval card, plugins).
  function navigation() {
    if (!$("liste") || !$("schublade")) return;          // nur in der Zentrale
    const knoepfe = document.querySelectorAll(".dock button[data-ziel]");
    const offen = { gespraeche: () => !$("schublade").hidden, chat: () => !$("chat-panel").classList.contains("zu") };
    const punkte = () => knoepfe.forEach((b) => {
      const an = offen[b.dataset.ziel]();
      b.classList.toggle("offen", an);
      b.setAttribute("aria-pressed", String(an));
    });
    knoepfe.forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.ziel === "gespraeche") $("schublade").hidden = !$("schublade").hidden;
      else $("chat-panel").classList.toggle("zu");
      punkte();
    }));
    $("liste").addEventListener("click", (e) => { if (e.target.closest("button")) $("schublade").hidden = true; });
    const waechter = new MutationObserver(punkte);
    waechter.observe($("schublade"), { attributes: true, attributeFilter: ["hidden"] });
    waechter.observe($("chat-panel"), { attributes: true, attributeFilter: ["class"] });
    punkte();
  }

  // Plugins mit „zentrale“ in plugin.json (z. B. Gemini Live) ergänzen die Zentrale mit eigenen Skripten. Der Server
  // nennt nur die aktiver Plugins; geladen wird nur aus deren web/-Ordner, in der genannten Reihenfolge.
  async function pluginsLaden() {
    const r = await J.api("/api/plugins/zentrale");
    for (const src of (r.ok && r.skripte) || []) {
      if (!/^\/plugins\/[a-z][a-z0-9_]{1,30}\/web\/[A-Za-z0-9_-]+\.js$/.test(src)) continue;
      const s = document.createElement("script");
      s.src = src; s.async = false;
      document.head.appendChild(s);
    }
  }

  // The page below the header starts under its real height.
  function kopfzeile() {
    const kopf = document.querySelector("body.zentrale > .oben");
    if (!kopf) return;
    const anpassen = () => document.body.style.setProperty("--kopf", kopf.offsetHeight + "px");
    new ResizeObserver(anpassen).observe(kopf);
    anpassen();
  }

  let zustandText = null;               // the status line before an error flash
  window.addEventListener("jarvis-zustand", (e) => {
    const z = e.detail || {}, feld = $("zustand");
    if (z.zustand === "fehler") {                        // a short flash (app/buehne.js), then back
      if (!feld) return;
      if (zustandText === null) zustandText = feld.textContent;
      feld.textContent = z.text || "Fehler";
      setTimeout(() => { if (zustandText !== null) { feld.textContent = zustandText; zustandText = null; } }, 1400);
      return;
    }
    zustandText = null;
    if (feld) feld.textContent = z.text || ZUSTAND[z.zustand] || "";
    if (z.zustand !== "hoeren" && $("live")) $("live").textContent = "";
  });

  document.addEventListener("DOMContentLoaded", async () => {
    kopfzeile();
    if ($("chat-panel")) pluginsLaden();                 // nur in der Zentrale
    const ws = await J.api("/api/einstellungen");
    if (ws.werte) J.aussehen(ws.werte);
    navigation();
    modelleLaden();
    // Zentrale geöffnet: Modell im Hintergrund laden, damit die erste Antwort schnell kommt (Phase 6).
    if ($("modellwahl")) J.api("/api/ki/vorwaermen", {});
    if ($("modellwahl")) $("modellwahl").addEventListener("change", async (e) => {
      const wert = e.target.value;
      if (wert === UMSCHALTEN) {
        alleZeigen = !alleZeigen;
        zeichnen();
        try { e.target.showPicker(); } catch (x) { /* the user opens the list again */ }
        return;
      }
      const [anbieter, ...rest] = wert.split("|");
      if (!anbieter) return;
      const fav = (modelle.favoriten || []).find((f) => f.anbieter + "|" + f.modell === wert);
      const r = await J.api("/api/einstellungen", { werte: fav ? fav.werte : { anbieter, modell: rest.join("|") } });
      J.toast(r.ok ? "KI gewechselt: " + (fav ? fav.name : rest.join("|")) : (r.fehler || "Fehler"), !r.ok);
      if (r.ok) location.reload();
    });
    // Als App installierbar (Handy über den HTTPS-Zugang). Am PC (http://localhost) braucht es das nicht.
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js").catch(() => { /* ohne gültiges Zertifikat nicht möglich */ });
    if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => ws.werte && J.aussehen(ws.werte));
  });
})();
