/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Zentrale: Rahmen (Aussehen, Navigation, Modellwahl, Zustand).
   Zustände kommen als Ereignis "jarvis-zustand" (detail: {zustand: bereit|hoeren|denken|sprechen, text?}). */
"use strict";
(function () {
  const J = window.Jarvis;
  const $ = (id) => document.getElementById(id);
  const ZUSTAND = { bereit: "Bereit", hoeren: "Ich höre …", denken: "Denke nach …", sprechen: "Spreche …" };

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
  async function modelleLaden() {
    const sel = $("modellwahl");
    if (!sel) return;
    const r = await J.api("/api/ki/modelle");
    if (!r.ok) return;
    sel.replaceChildren();
    for (const a of Object.keys(ANBIETER).filter((x) => r.liste[x])) {
      const info = r.liste[a];
      const gruppe = J.el("optgroup", { label: ANBIETER[a] + (r.orte[a] === "cloud" ? " (Cloud)" : " (lokal)") });
      if (info.ok) for (const m of info.modelle) gruppe.appendChild(J.el("option", { value: a + "|" + m }, m));
      else gruppe.appendChild(J.el("option", { disabled: true, value: "" }, "– " + (info.fehler || "nicht verfügbar").slice(0, 60)));
      sel.appendChild(gruppe);
    }
    const aktuell = r.anbieter + "|" + (r.modell || "");
    if ([...sel.options].some((o) => o.value === aktuell)) sel.value = aktuell;
    else sel.insertBefore(J.el("option", { value: "", selected: true }, r.modell || "automatisch"), sel.firstChild);
  }

  function navigation() {
    if (!$("liste") || !$("schublade")) return;          // nur in der Zentrale
    document.querySelectorAll(".schiene button[data-ziel]").forEach((b) => b.addEventListener("click", () => {
      const ziel = b.dataset.ziel;
      if (ziel === "gespraeche") { $("schublade").hidden = !$("schublade").hidden; b.classList.toggle("aktiv", !$("schublade").hidden); return; }
      if (ziel === "chat") { $("chat-panel").classList.toggle("zu"); b.classList.toggle("aktiv", !$("chat-panel").classList.contains("zu")); }
    }));
    $("liste").addEventListener("click", (e) => { if (e.target.closest("button")) { $("schublade").hidden = true; document.querySelector('[data-ziel="gespraeche"]').classList.remove("aktiv"); } });
  }

  window.addEventListener("jarvis-zustand", (e) => {
    const z = e.detail || {};
    if ($("zustand")) $("zustand").textContent = z.text || ZUSTAND[z.zustand] || "";
    if (z.zustand !== "hoeren" && $("live")) $("live").textContent = "";
  });

  document.addEventListener("DOMContentLoaded", async () => {
    const ws = await J.api("/api/einstellungen");
    if (ws.werte) J.aussehen(ws.werte);
    navigation();
    modelleLaden();
    // Zentrale geöffnet: Modell im Hintergrund laden, damit die erste Antwort schnell kommt (Phase 6).
    if ($("modellwahl")) J.api("/api/ki/vorwaermen", {});
    if ($("modellwahl")) $("modellwahl").addEventListener("change", async (e) => {
      const [anbieter, ...rest] = e.target.value.split("|");
      if (!anbieter) return;
      const r = await J.api("/api/einstellungen", { werte: { anbieter, modell: rest.join("|") } });
      J.toast(r.ok ? "KI gewechselt: " + rest.join("|") : (r.fehler || "Fehler"), !r.ok);
      if (r.ok) location.reload();
    });
    // Als App installierbar (Handy über den HTTPS-Zugang). Am PC (http://localhost) braucht es das nicht.
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js").catch(() => { /* ohne gültiges Zertifikat nicht möglich */ });
    if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => ws.werte && J.aussehen(ws.werte));
  });
})();
