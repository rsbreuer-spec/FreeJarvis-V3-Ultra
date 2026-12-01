// Leitstand-MCP · Copyright (c) 2026 Ralph Breuer · MIT License
// OpenCode-Plugin (API von OpenCode V1): meldet Start, "Runde fertig", "wartet auf Freigabe" und Ende an den Leitstand.
// Nur Status, keine Texte aus dem Gespräch. Ungetestet gegen eine echte OpenCode-Installation (siehe README).
const SKRIPT = "E:/Claude Code/Eigene Projekte/FreeJarvisV3Ultra/werkzeuge/leitstand-mcp/leitstand_melden.py";

export const Leitstand = async ({ $, directory }) => {
  const melde = (art, sitzung, text = "") =>
    $`python ${SKRIPT} melde --werkzeug opencode --art ${art} --ort ${directory} --sitzung ${sitzung} --text ${text}`.quiet().nothrow();
  return {
    event: async ({ event }) => {
      const p = event.properties || {};
      const sitzung = "opencode-" + String(p.sessionID || (p.info && p.info.id) || "ohne").replace(/[^A-Za-z0-9._:-]/g, "").slice(0, 60);
      if (event.type === "session.created") await melde("start", sitzung);
      else if (event.type === "session.idle") await melde("runde", sitzung);
      else if (event.type === "session.deleted") await melde("schluss", sitzung);
      else if (event.type === "permission.asked") await melde("wartet", sitzung, "Freigabe nötig: " + String(p.permission || "").slice(0, 80));
      else if (event.type === "permission.replied") await melde("weiter", sitzung);
    },
  };
};
