# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Natives Tool-Calling der Anbieter (Claude tool_use, OpenAI tools, Ollama tools).

Die KI bekommt die Werkzeuge als Schema und antwortet strukturiert mit einem Aufruf. Das ist zuverlässiger als
Steuerzeilen, vor allem bei großen Modellen. Kann ein Modell das nicht (manche Ollama-Modelle), kommt KeinToolCalling
und die Schleife nimmt Steuerzeilen.

Gleiche Netzregeln wie überall: kern.netz (keine Umleitungen, kein Proxy, Ziel geprüft, Strikt lokal).
Antworten werden nicht gestreamt: Ein Schritt kommt als Ganzes, dafür ohne Zerlegen von Text.

Jeder Anbieter hat sein eigenes Nachrichtenformat. Deshalb führt die Schleife einen anbieter-eigenen Verlauf:
    start(anbieter, system, auftrag)            -> Verlauf
    anfrage(s, anbieter, modell, verlauf, ...)   -> Antwort(text, aufrufe, z) und hängt die KI-Antwort an
    ergebnisse(anbieter, verlauf, antwort, ...)  -> hängt die Werkzeug-Ergebnisse an
"""
import json
import urllib.error

from jarvis.ki import anbieter as anb
from jarvis.kern import netz


class KeinToolCalling(anb.KIFehler):
    """Das Modell oder der Dienst kann kein natives Tool-Calling."""


class Antwort(object):
    def __init__(self, text, aufrufe, z):
        self.text, self.aufrufe, self.z = text, aufrufe, z      # aufrufe: [{"id", "name", "args": dict}]


def schema(werkzeuge, fertig_werkzeug=True):
    """Werkzeuge als JSON-Schema (alle Parameter sind Text)."""
    out = []
    for w in werkzeuge:
        out.append({"name": w.name, "beschreibung": w.beschreibung,
                    "parameter": {"type": "object",
                                  "properties": {k: {"type": "string", "description": v} for k, v in w.parameter.items()},
                                  "required": list(w.pflicht)}})
    if fertig_werkzeug:
        out.append({"name": "fertig", "beschreibung": "Auftrag erledigt. Gib die Zusammenfassung für den Nutzer an.",
                    "parameter": {"type": "object", "properties": {
                        "zusammenfassung": {"type": "string", "description": "kurze Zusammenfassung, genannte Dateien"}},
                        "required": ["zusammenfassung"]}})
    return out


def start(a, system, auftrag):
    if a == "claude":
        return {"system": system, "msgs": [{"role": "user", "content": "AUFTRAG: " + auftrag}]}
    return {"system": system, "msgs": [{"role": "system", "content": system}, {"role": "user", "content": "AUFTRAG: " + auftrag}]}


def _fehler(e, wer):
    msg = anb.fehler_text(e)
    if e.code in (400, 404, 422) and any(t in msg.lower() for t in ("tool", "function")):
        raise KeinToolCalling("%s: Dieses Modell kann kein natives Tool-Calling (%s)." % (wer, msg[:120]))
    if e.code == 401:
        msg = "Schlüssel ungültig."
    raise anb.KIFehler("%s: %s" % (wer, msg))


def anfrage(s, a, modell, verlauf, werkzeuge_schema, maxtok=3000):
    erlaubt = anb.erlaubt(s)
    z = {}
    try:
        if a == "claude":
            body = {"model": modell, "max_tokens": maxtok, "system": verlauf["system"], "messages": verlauf["msgs"],
                    "tools": [{"name": t["name"], "description": t["beschreibung"], "input_schema": t["parameter"]}
                              for t in werkzeuge_schema]}
            kopf = {"x-api-key": s.get("claude_key") or "", "anthropic-version": "2023-06-01"}
            j = netz.json_anfrage(anb.CLAUDE_BASIS + "/v1/messages", erlaubt=erlaubt, daten=body, kopf=kopf, zeit=300)
            u = j.get("usage") or {}
            z["ein"] = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
            z["aus"] = u.get("output_tokens") or 0
            inhalt = j.get("content") or []
            text = " ".join(b.get("text", "") for b in inhalt if isinstance(b, dict) and b.get("type") == "text").strip()
            aufrufe = [{"id": b.get("id"), "name": str(b.get("name") or ""), "args": b.get("input") if isinstance(b.get("input"), dict) else {}}
                       for b in inhalt if isinstance(b, dict) and b.get("type") == "tool_use"]
            verlauf["msgs"].append({"role": "assistant", "content": inhalt})
        elif a in anb.OPENAI_ARTIG:
            so = anb.als_openai(s, a)
            basis, key = (so.get("openai_url") or "").rstrip("/"), so.get("openai_key") or ""
            body = {"model": modell, "messages": verlauf["msgs"],
                    "tools": [{"type": "function", "function": {"name": t["name"], "description": t["beschreibung"],
                                                                "parameters": t["parameter"]}} for t in werkzeuge_schema]}
            if "api.openai.com" in basis:
                body["max_completion_tokens"] = max(maxtok, 4000)
            body.update(anb.denk_zusatz(s, a, basis, auftrag=True))
            kopf = {"Authorization": "Bearer " + key} if key else None
            try:
                j = netz.json_anfrage(basis + "/chat/completions", erlaubt=erlaubt, daten=body, kopf=kopf, zeit=300)
            except urllib.error.HTTPError as e:      # a local server may not know the thinking switch: once without it
                if e.code != 400 or "chat_template_kwargs" not in body:
                    raise
                del body["chat_template_kwargs"]
                j = netz.json_anfrage(basis + "/chat/completions", erlaubt=erlaubt, daten=body, kopf=kopf, zeit=300)
            u = j.get("usage") or {}
            z["ein"], z["aus"] = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
            m = ((j.get("choices") or [{}])[0] or {}).get("message") or {}
            text = (m.get("content") or "").strip()
            aufrufe = []
            for tc in m.get("tool_calls") or []:
                f = tc.get("function") or {}
                try:
                    args = json.loads(f.get("arguments") or "{}")
                except ValueError:
                    args = {"_kaputt": f.get("arguments") or ""}
                aufrufe.append({"id": tc.get("id"), "name": str(f.get("name") or ""), "args": args if isinstance(args, dict) else {}})
            verlauf["msgs"].append({"role": "assistant", "content": m.get("content"), "tool_calls": m.get("tool_calls")}
                                   if m.get("tool_calls") else {"role": "assistant", "content": text})
        else:
            url = (s.get("ollama_url") or "").rstrip("/")
            body = {"model": modell, "stream": False, "messages": verlauf["msgs"], "options": {"num_predict": maxtok},
                    "tools": [{"type": "function", "function": {"name": t["name"], "description": t["beschreibung"],
                                                                "parameters": t["parameter"]}} for t in werkzeuge_schema]}
            if s.get("ollama_halten"):
                body["keep_alive"] = s["ollama_halten"]
            j = netz.json_anfrage(url + "/api/chat", erlaubt=erlaubt, daten=body, zeit=300)
            if j.get("error"):
                if "tool" in str(j["error"]).lower():
                    raise KeinToolCalling("Ollama: Modell kann kein Tool-Calling.")
                raise anb.KIFehler("Ollama: " + str(j["error"])[:200])
            z["ein"], z["aus"] = j.get("prompt_eval_count") or 0, j.get("eval_count") or 0
            m = j.get("message") or {}
            text = (m.get("content") or "").strip()
            aufrufe = []
            for i, tc in enumerate(m.get("tool_calls") or []):
                f = tc.get("function") or {}
                args = f.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                aufrufe.append({"id": "aufruf%d" % i, "name": str(f.get("name") or ""), "args": args if isinstance(args, dict) else {}})
            nachricht = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                nachricht["tool_calls"] = m["tool_calls"]
            verlauf["msgs"].append(nachricht)
    except urllib.error.HTTPError as e:
        _fehler(e, {"claude": "Claude", "openai": "API", "gemini": "Gemini", "openrouter": "OpenRouter"}.get(a, "Ollama"))
    except netz.NetzFehler as e:
        raise anb.KIFehler(str(e))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise anb.KIFehler("KI nicht erreichbar (%s)." % type(e).__name__)
    return Antwort(text, aufrufe, z)


def ergebnisse(a, verlauf, antwort, texte):
    """Hängt für JEDEN Aufruf ein Ergebnis an (die Anbieter verlangen das). texte: Liste in Reihenfolge der Aufrufe."""
    if a == "claude":
        verlauf["msgs"].append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c["id"], "content": t} for c, t in zip(antwort.aufrufe, texte)]})
    elif a in anb.OPENAI_ARTIG:
        for c, t in zip(antwort.aufrufe, texte):
            verlauf["msgs"].append({"role": "tool", "tool_call_id": c["id"], "content": t})
    else:
        for c, t in zip(antwort.aufrufe, texte):
            verlauf["msgs"].append({"role": "tool", "content": t, "tool_name": c["name"]})


def nachfassen(a, verlauf, text):
    """Hinweis an die KI, wenn sie weder ein Werkzeug noch fertig benutzt hat."""
    verlauf["msgs"].append({"role": "user", "content": text})


def zeichen(verlauf):
    return len(json.dumps(verlauf, ensure_ascii=False))
