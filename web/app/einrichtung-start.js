/* Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE) */
/* Project FreeJarvis · Zentrale: opens the setup assistant while the setup is not finished. At the PC only, and only
   until the assistant was seen once in this browser tab ("Später"). Afterwards the footer link leads back. */
"use strict";
(function () {
  const J = window.Jarvis;
  document.addEventListener("DOMContentLoaded", async () => {
    const r = await J.api("/api/einrichtung/stand");
    if (!r.ok || r.fertig || !r.am_pc) return;
    let gesehen = true;                  // without session storage there is no way to say "later": never redirect then
    try { gesehen = sessionStorage.getItem("jarvis-einrichtung-gesehen") === "1"; } catch (e) { /* stays true */ }
    if (!gesehen) return location.replace("/einrichtung.html");
    const a = document.getElementById("einrichtung-link");
    if (a) { a.textContent = "Einrichtung fortsetzen"; a.classList.add("offen"); }
  });
})();
