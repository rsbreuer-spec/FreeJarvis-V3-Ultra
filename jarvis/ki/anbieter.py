# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Die vier Arten von KI: Ollama (lokal), Claude (Anthropic), ChatGPT bzw. OpenAI-kompatibel (OpenAI, Groq, OpenRouter,
LM Studio …) und Gemini (Google, über dessen OpenAI-kompatible Schnittstelle).

Jede Anfrage läuft über kern.netz: keine Umleitungen, keine Proxys, Ziel geprüft. Bei „Strikt lokal“ sind nur
Ziele auf diesem PC und im Heimnetz erlaubt, das prüft netz.oeffnen() bei jeder Verbindung erneut.

stream(...) liefert die Antwort stückweise und trägt den Verbrauch in das dict `z` ein (ein, aus, cache_lesen,
cache_schreiben, suchen), so wie der Anbieter ihn meldet.
"""
import json
import re
import threading
import time
import urllib.error

from ..kern import netz

CLAUDE_BASIS = "https://api.anthropic.com"     # in Tests überschrieben
GEMINI_BASIS = "https://generativelanguage.googleapis.com/v1beta/openai"   # in Tests überschrieben
OPENROUTER_BASIS = "https://openrouter.ai/api/v1"   # overridden in tests
ANBIETER = ("ollama", "claude", "openai", "gemini", "openrouter")
NAMEN = {"ollama": "Ollama (lokal)", "claude": "Claude (Anthropic)", "openai": "ChatGPT (OpenAI oder kompatibel)",
         "gemini": "Gemini (Google)", "openrouter": "OpenRouter (viele Modelle)"}
OPENAI_ARTIG = ("openai", "gemini", "openrouter")     # speak the OpenAI chat format
_OR_PREISE = {}                                       # OpenRouter model id -> (USD per 1M input, USD per 1M output)
DENK_BUDGET = 1500                                    # thinking tokens of a chat answer (setting "denken_budget")
DENK_SCHLUSS = "\nGenug nachgedacht. Jetzt die Antwort, kurz und auf Deutsch.\n"    # closes a cut-off thought
GEMINI_PLATZ = 8000                                   # max_tokens of a Gemini request at least: thinking counts, too
GEMINI_PAUSEN = (1, 3)                                # seconds before another try when Google is overloaded
STRIKT_SPERRE = "Strikt lokal ist an: keine Verbindung ins Internet."
NICHT_CHAT = re.compile(r"embed|tts|whisper|dall-e|moderation|audio|realtime|transcribe|image|davinci|babbage|"
                        r"search|computer-use|sora", re.I)


class KIFehler(Exception):
    pass


class Ausgelastet(KIFehler):
    """Google turned the request down for now (overloaded, or a limit is used up). lage: that, as the start of a
    sentence for the user. Another AI may take over; nothing was generated and nothing is billed."""

    def __init__(self, text, lage=""):
        super(Ausgelastet, self).__init__(text)
        self.lage = lage


def _gemini_lage(code, roh):
    """What a 429 or 5xx of Google means. The body of a 429 names the limit, e.g. "...PerDay...-FreeTier"."""
    if code != 429:
        return "Gemini ist gerade ausgelastet"
    text = roh.decode("utf-8", "replace").lower()
    return "Gemini hat das %s erreicht" % ("Tageslimit" if "perday" in text else
                                           "Minutenlimit" if "perminute" in text else "Anfragelimit")


def erlaubt(s):
    return (netz.PC, netz.NETZ) if s.get("strikt_lokal") else (netz.PC, netz.NETZ, netz.INTERNET)


def als_openai(s, anbieter="gemini"):
    """Gemini and OpenRouter speak the OpenAI format: fixed address, own key."""
    if anbieter == "openrouter":
        return dict(s, openai_url=OPENROUTER_BASIS, openai_key=s.get("openrouter_key") or "")
    if anbieter == "gemini":
        return dict(s, openai_url=GEMINI_BASIS, openai_key=s.get("gemini_key") or "")
    return s


def adresse(s, anbieter):
    if anbieter == "claude":
        return CLAUDE_BASIS
    if anbieter == "gemini":
        return GEMINI_BASIS
    if anbieter == "openrouter":
        return OPENROUTER_BASIS
    return (s.get("openai_url") if anbieter == "openai" else s.get("ollama_url")) or ""


def openrouter_preis(modell):
    """USD per 1M tokens (input, output) from the OpenRouter model list, or None if unknown."""
    return _OR_PREISE.get(modell)


def verbrauch_openai(u, anbieter):
    """(input, output) tokens from the "usage" of the OpenAI format. Gemini bills its thinking as output; where
    completion_tokens leaves it out, the total still has it."""
    ein, aus = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
    if anbieter == "gemini":
        aus = max(aus, (u.get("total_tokens") or 0) - ein)
    return ein, aus


def ist_cloud(s, anbieter):
    """Cloud = die Nachricht verlässt PC und Heimnetz. Claude, Gemini und OpenRouter immer. Sonst entscheidet die echte
    Adresse nach DNS-Auflösung; was sich nicht auflösen lässt, gilt vorsichtshalber als Cloud."""
    if anbieter in ("claude", "gemini", "openrouter"):
        return True
    return netz.ist_internet(adresse(s, anbieter))


def fehler_text(e, roh=None):
    """The reason in the body of an HTTPError. roh: the body, if it was read already."""
    if isinstance(e, netz.Umleitung):
        return ("Die Adresse leitet weiter. Jarvis folgt Weiterleitungen aus Sicherheitsgründen nicht. "
                "Trag bitte die endgültige Adresse direkt ein.")
    if isinstance(e, netz.ZielGesperrt):
        return str(e)
    try:
        roh = (e.read(20000) if roh is None else roh).decode("utf-8", "replace")
        j = json.loads(roh)
        if isinstance(j, list) and j:                  # Gemini's OpenAI endpoint may wrap its error in a list
            j = j[0]
        if isinstance(j.get("error"), dict):
            return str(j["error"].get("message") or "")[:300] or "HTTP %s" % e.code
        return str(j.get("error") or j.get("message") or j.get("detail") or roh[:200])[:300]
    except Exception:
        return "HTTP %s" % getattr(e, "code", "?")


# ------------------------------------------------------------------ Modelllisten
_CACHE = {}
_CACHE_SPERRE = threading.Lock()


def _gemerkt(key, sek, fn):
    with _CACHE_SPERRE:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < sek:
            return hit[1]
    wert = fn()
    with _CACHE_SPERRE:
        _CACHE[key] = (time.time(), wert)
    return wert


def cache_leeren():
    with _CACHE_SPERRE:
        _CACHE.clear()


def modelle_ollama(s):
    url = s.get("ollama_url") or ""
    try:
        j = netz.json_anfrage(url.rstrip("/") + "/api/tags", erlaubt=erlaubt(s), zeit=3)
        namen = [m.get("name") for m in j.get("models", []) if isinstance(m, dict) and m.get("name")]
        chat = [n for n in namen if "embed" not in n.lower()]
        if not chat:
            return {"ok": False, "modelle": [], "fehler": "Ollama läuft, aber es ist kein Sprachmodell installiert. "
                                                           "Im Terminal: ollama pull llama3.2"}
        return {"ok": True, "modelle": chat}
    except netz.ZielGesperrt as e:
        return {"ok": False, "modelle": [], "fehler": ((STRIKT_SPERRE + " ") if s.get("strikt_lokal") else "") + str(e)}
    except urllib.error.HTTPError as e:
        return {"ok": False, "modelle": [], "fehler": "Ollama antwortet mit Fehler: " + fehler_text(e)}
    except Exception:
        return {"ok": False, "modelle": [], "fehler": "Ollama nicht erreichbar unter %s. Läuft Ollama?" % url}


def modelle_claude(s):
    if s.get("strikt_lokal"):
        return {"ok": False, "modelle": [], "fehler": STRIKT_SPERRE}
    key = s.get("claude_key") or ""
    if not key:
        return {"ok": False, "modelle": [], "fehler": "Kein Claude-Schlüssel eingetragen."}

    def holen():
        j = netz.json_anfrage(CLAUDE_BASIS + "/v1/models?limit=100", erlaubt=erlaubt(s), zeit=8,
                              kopf={"x-api-key": key, "anthropic-version": "2023-06-01"})
        return [m["id"] for m in j.get("data", []) if isinstance(m, dict) and m.get("id")]
    try:
        ids = _gemerkt("claude:" + str(hash(key)), 600, holen)
        return {"ok": bool(ids), "modelle": ids, "fehler": "" if ids else "Keine Modelle gefunden."}
    except urllib.error.HTTPError as e:
        msg = "Schlüssel ungültig (401). Bitte prüfen, ob er vollständig kopiert wurde." if e.code == 401 else fehler_text(e)
        return {"ok": False, "modelle": [], "fehler": "Claude: " + msg}
    except Exception as e:
        return {"ok": False, "modelle": [], "fehler": "Claude nicht erreichbar (%s)." % type(e).__name__}


def modelle_openai(s):
    basis, key = (s.get("openai_url") or "").rstrip("/"), s.get("openai_key") or ""
    if not basis:
        return {"ok": False, "modelle": [], "fehler": "Keine Basis-Adresse eingetragen."}
    lokal = not netz.ist_internet(basis)
    if s.get("strikt_lokal") and not lokal:
        return {"ok": False, "modelle": [], "fehler": STRIKT_SPERRE}
    if not key and not lokal:
        return {"ok": False, "modelle": [], "fehler": "Kein Schlüssel eingetragen."}

    def holen():
        j = netz.json_anfrage(basis + "/models", erlaubt=erlaubt(s), zeit=8,
                              kopf={"Authorization": "Bearer " + key} if key else None)
        ids = [m.get("id") for m in j.get("data", []) if isinstance(m, dict) and m.get("id")]
        if "api.openai.com" in basis:
            ids = [i for i in ids if not NICHT_CHAT.search(i)]
        return sorted(ids)
    try:
        ids = _gemerkt("openai:" + basis + str(hash(key)), 600, holen)
        return {"ok": bool(ids), "modelle": ids, "fehler": "" if ids else "Keine Modelle gefunden."}
    except urllib.error.HTTPError as e:
        return {"ok": False, "modelle": [], "fehler": "API-Fehler: " + fehler_text(e)}
    except Exception as e:
        return {"ok": False, "modelle": [], "fehler": "Nicht erreichbar: %s (%s)" % (basis, type(e).__name__)}


def modelle_gemini(s):
    if s.get("strikt_lokal"):
        return {"ok": False, "modelle": [], "fehler": STRIKT_SPERRE}
    if not s.get("gemini_key"):
        return {"ok": False, "modelle": [], "fehler": "Kein Gemini-Schlüssel eingetragen."}
    r = modelle_openai(als_openai(s))
    if r.get("ok"):
        ids = sorted({m.split("/", 1)[-1] for m in r["modelle"]
                      if "gemini" in m and not re.search(r"embed|imagen|tts|aqa|live|veo", m, re.I)})
        return {"ok": bool(ids), "modelle": ids, "fehler": "" if ids else "Keine Gemini-Modelle gefunden."}
    return dict(r, fehler=str(r.get("fehler") or "").replace("API-Fehler", "Gemini"))


def modelle_openrouter(s):
    if s.get("strikt_lokal"):
        return {"ok": False, "modelle": [], "fehler": STRIKT_SPERRE}
    key = s.get("openrouter_key") or ""
    if not key:
        return {"ok": False, "modelle": [], "fehler": "Kein OpenRouter-Schlüssel eingetragen."}

    def holen():
        j = netz.json_anfrage(OPENROUTER_BASIS + "/models", erlaubt=erlaubt(s), zeit=10, grenze=20_000_000,
                              kopf={"Authorization": "Bearer " + key})
        ids = []
        for m in j.get("data", []):
            if not isinstance(m, dict) or not m.get("id"):
                continue
            ein_mod = (m.get("architecture") or {}).get("output_modalities") or ["text"]
            if "text" not in ein_mod:
                continue
            ids.append(m["id"])
            p = m.get("pricing") or {}
            try:
                _OR_PREISE[m["id"]] = (float(p.get("prompt") or 0) * 1e6, float(p.get("completion") or 0) * 1e6)
            except (TypeError, ValueError):
                pass
        return sorted(ids)
    try:
        ids = _gemerkt("openrouter:" + str(hash(key)), 3600, holen)
        return {"ok": bool(ids), "modelle": ids, "fehler": "" if ids else "Keine Modelle gefunden."}
    except urllib.error.HTTPError as e:
        return {"ok": False, "modelle": [], "fehler": "OpenRouter: " + fehler_text(e)}
    except Exception as e:
        return {"ok": False, "modelle": [], "fehler": "OpenRouter nicht erreichbar (%s)." % type(e).__name__}


LISTEN = {"ollama": modelle_ollama, "claude": modelle_claude, "openai": modelle_openai, "gemini": modelle_gemini,
          "openrouter": modelle_openrouter}


def alle_modelle(s):
    out, threads = {}, []

    def lauf(k, fn):
        out[k] = fn(s)
    for k, fn in LISTEN.items():
        t = threading.Thread(target=lauf, args=(k, fn), daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join(12)
    for k in LISTEN:
        out.setdefault(k, {"ok": False, "modelle": [], "fehler": "Zeitüberschreitung"})
    return out


def modell_waehlen(s):
    a = s.get("anbieter") if s.get("anbieter") in ANBIETER else "ollama"
    m = s.get("modell") or ""
    if m:
        return a, m
    liste = LISTEN[a](s).get("modelle", [])
    if a == "openrouter":            # hundreds of models: choose among the favourites, if there are any
        favoriten = [f["modell"] for f in s.get("modell_favoriten") or [] if f.get("anbieter") == a]
        liste = [m for m in favoriten if m in liste] or liste
    if a in ("claude", "gemini", "openrouter"):
        bevorzugt = [x for x in liste if ("sonnet" if a == "claude" else "flash") in x] or liste
        return a, (bevorzugt[0] if bevorzugt else "")
    return a, (liste[0] if liste else "")


def lokale_ki(s):
    """(provider, model, settings) of a local AI that answers right now, or None: a local OpenAI-compatible server
    (llama.cpp with Bonsai: the one of plugin lokalki, else the entered address), else Ollama. The ChatGPT key is never
    sent to it."""
    favoriten = [f.get("modell") for f in s.get("modell_favoriten") or [] if f.get("anbieter") == "openai"]
    kandidaten = []
    if s.get("lokalki_name"):
        kandidaten.append(("http://127.0.0.1:%d/v1" % int(s.get("lokalki_port") or 8080), [s["lokalki_name"]]))
    kandidaten.append(((s.get("openai_url") or "").rstrip("/"), favoriten))
    for url, wunsch in kandidaten:
        if not url or netz.ist_internet(url):
            continue
        try:                                  # asked directly: a remembered list would not notice a stopped server
            j = netz.json_anfrage(url + "/models", erlaubt=erlaubt(s), zeit=3)
            da = [m.get("id") for m in j.get("data", []) if isinstance(m, dict) and m.get("id")]
        except Exception:
            continue
        modell = next((m for m in wunsch if m in da), da[0] if da else "")
        if modell:
            return "openai", modell, dict(s, openai_url=url, openai_key="")
    modell = lokales_modell(s)
    return ("ollama", modell, s) if modell else None


def lokales_modell(s):
    """Ollama-Modell für private Nachrichten. Leer, wenn Ollama nicht läuft oder selbst im Internet liegt."""
    if netz.ist_internet(s.get("ollama_url") or ""):
        return ""
    om = modelle_ollama(s)
    if not om.get("ok"):
        return ""
    for kandidat in (s.get("lokal_modell"), s.get("modell") if s.get("anbieter") == "ollama" else ""):
        if kandidat and kandidat in om["modelle"]:
            return kandidat
    return om["modelle"][0]


# ------------------------------------------------------------------ Streaming
def _sse(r):
    for roh in r:
        zeile = roh.decode("utf-8", "replace").strip()
        if zeile.startswith("data:"):
            daten = zeile[5:].strip()
            if daten == "[DONE]":
                return
            try:
                yield json.loads(daten)
            except ValueError:
                continue


def _ollama(s, modell, system, msgs, z, ereignis):
    url = (s.get("ollama_url") or "").rstrip("/")
    body = {"model": modell, "stream": True, "messages": [{"role": "system", "content": str(system)}] + msgs,
            "options": {"num_predict": s.get("_maxtok") or 900}}
    if s.get("ollama_halten"):
        body["keep_alive"] = s["ollama_halten"]          # Modell bleibt geladen: nächste Antwort kommt schneller
    try:
        with netz.oeffnen(url + "/api/chat", erlaubt(s), body, zeit=300) as r:
            for zeile in r:
                if not zeile.strip():
                    continue
                j = json.loads(zeile.decode("utf-8"))
                if j.get("error"):
                    raise KIFehler("Ollama: " + str(j["error"])[:300])
                c = (j.get("message") or {}).get("content") or ""
                if c:
                    yield c
                if j.get("done"):
                    z["ein"], z["aus"] = j.get("prompt_eval_count") or 0, j.get("eval_count") or 0
                    break
    except urllib.error.HTTPError as e:
        msg = fehler_text(e)
        if e.code == 404 or "not found" in msg.lower():
            raise KIFehler("Das Modell '%s' ist in Ollama nicht installiert. Im Terminal: ollama pull %s" % (modell, modell))
        raise KIFehler("Ollama: " + msg)
    except netz.NetzFehler as e:
        raise KIFehler("Ollama: " + str(e))
    except (urllib.error.URLError, OSError):
        raise KIFehler("Ollama ist nicht erreichbar (%s). Starte Ollama und versuch es nochmal." % url)


def _claude_cache(system, msgs):
    """Prompt-Caching: fester Teil des Systemprompts und bisheriger Verlauf werden bei Anthropic zwischengespeichert.
    Uhrzeit und wechselnde Daten stehen bei der aktuellen Frage, hinter dem gespeicherten Teil."""
    marke = {"type": "ephemeral"}
    sys_bl = [{"type": "text", "text": system.stabil, "cache_control": marke}]
    out = [dict(m) for m in msgs]
    letzte = out[-1]["content"]
    out[-1]["content"] = ([{"type": "text", "text": "[Hinweis vom Programm, nicht vom Nutzer]\n" + system.variabel}]
                          if system.variabel else []) + [{"type": "text", "text": letzte}]
    if len(out) >= 2:
        out[-2]["content"] = [{"type": "text", "text": out[-2]["content"], "cache_control": marke}]
    return sys_bl, out


def _claude(s, modell, system, msgs, z, ereignis):
    body = {"model": modell, "max_tokens": s.get("_maxtok") or 1200, "system": str(system), "messages": msgs, "stream": True}
    if s.get("prompt_cache", True) and hasattr(system, "stabil") and msgs:
        body["system"], body["messages"] = _claude_cache(system, msgs)
    if s.get("_claude_websuche"):
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]
    kopf = {"x-api-key": s.get("claude_key") or "", "anthropic-version": "2023-06-01"}
    try:
        with netz.oeffnen(CLAUDE_BASIS + "/v1/messages", erlaubt(s), body, kopf, zeit=300) as r:
            hatte_text = False
            for ev in _sse(r):
                t = ev.get("type")
                us = (ev.get("message") or {}).get("usage") if t == "message_start" else \
                    ev.get("usage") if t == "message_delta" else None
                if us:
                    if us.get("input_tokens") is not None:
                        cw, cr = us.get("cache_creation_input_tokens") or 0, us.get("cache_read_input_tokens") or 0
                        z["ein"] = us["input_tokens"] + cw + cr
                        z["cache_schreiben"], z["cache_lesen"] = cw, cr
                    if us.get("output_tokens") is not None:
                        z["aus"] = us["output_tokens"]
                    z["suchen"] = (us.get("server_tool_use") or {}).get("web_search_requests") or z.get("suchen", 0)
                if t == "content_block_start":
                    b = ev.get("content_block") or {}
                    if b.get("type") == "server_tool_use":
                        ereignis({"t": "aktion", "typ": "suche", "text": "Websuche läuft"})
                    elif b.get("type") == "text" and hatte_text:
                        yield " "
                elif t == "content_block_delta":
                    d = ev.get("delta") or {}
                    if d.get("type") == "text_delta" and d.get("text"):
                        hatte_text = True
                        yield d["text"]
                elif t == "error":
                    raise KIFehler("Claude: " + str((ev.get("error") or {}).get("message", "Fehler"))[:300])
    except urllib.error.HTTPError as e:
        msg = fehler_text(e)
        if e.code == 401:
            msg = "Schlüssel ungültig. Bitte in den Einstellungen prüfen."
        elif e.code == 400 and "credit" in msg.lower():
            msg = "Kein Guthaben mehr auf dem Anthropic-Konto."
        elif e.code == 404:
            msg = "Modell '%s' nicht gefunden." % modell
        elif e.code == 529:
            msg = "Claude ist gerade überlastet. Gleich nochmal versuchen."
        raise KIFehler("Claude: " + msg)
    except netz.NetzFehler as e:
        raise KIFehler("Claude: " + str(e))
    except (urllib.error.URLError, OSError):
        raise KIFehler("Claude ist nicht erreichbar. Besteht eine Internetverbindung?")


def denk_zusatz(s, anbieter, basis, auftrag=False):
    """Body fields that switch a model's thinking on or off (setting "denken"). Only for local OpenAI-compatible
    servers (llama.cpp, vLLM, LM Studio): cloud APIs reject unknown fields. auftrag marks missions and agents,
    "_anlass" a chat message that is worth thinking about (jarvis/ki/denken.py).

    Missions think without limit. A chat answer is waited for, so its thinking gets a token budget (llama.cpp) and
    medium effort: that keeps it shorter, and on Qwen-style templates the start of the prompt stays the same as without
    thinking, so switching does not make the server read the whole prompt again."""
    if anbieter != "openai" or netz.ist_internet(basis):
        return {}
    modus = s.get("denken") or "auto"
    auftrag = bool(auftrag or s.get("_auftrag"))
    an = (modus == "immer" or (modus in ("auto", "nur_missionen") and auftrag)
          or (modus == "auto" and bool(s.get("_anlass"))))
    felder = {"chat_template_kwargs": {"enable_thinking": an}}
    if an and not auftrag:
        felder["chat_template_kwargs"]["reasoning_effort"] = "medium"
        if s.get("denken_budget", DENK_BUDGET) > 0:
            felder["thinking_budget_tokens"] = s.get("denken_budget", DENK_BUDGET)
            felder["reasoning_budget_message"] = DENK_SCHLUSS
    return felder


def gemini_denken(s, modell):
    """reasoning_effort for a chat answer of Gemini 3 and newer, None to leave the model's default. Those cannot switch
    thinking off, and the default of the big ones ("high") lets a short answer wait for seconds. Missions keep the
    default, the "lite" models already think less than "low"."""
    if not re.search(r"gemini-([3-9]|\d\d)", modell) or "lite" in modell or s.get("_auftrag"):
        return None
    return "medium" if s.get("_anlass") and (s.get("denken") or "auto") == "auto" else "low"


def _leer_grund(ende):
    """Why a Gemini answer came back without any text, from its finish_reason."""
    ende = str(ende or "").lower()
    if ende in ("length", "max_tokens"):
        return "Keine Antwort: Das Nachdenken hat das Antwortlimit aufgebraucht."
    if any(t in ende for t in ("filter", "safety", "recitation", "prohibited", "block", "spii")):
        return "Keine Antwort: Googles Inhaltsfilter hat sie zurückgehalten (%s)." % ende[:40]
    return "Die KI hat auch beim zweiten Versuch keine Antwort geliefert%s." % (" (Ende: %s)" % ende[:40] if ende else "")


def _openai(s, modell, system, msgs, z, ereignis, anbieter="openai"):
    basis, key = (s.get("openai_url") or "").rstrip("/"), s.get("openai_key") or ""
    body = {"model": modell, "stream": True, "messages": [{"role": "system", "content": str(system)}] + msgs,
            "stream_options": {"include_usage": True}}
    tok = s.get("_maxtok") or 1200
    gemini = anbieter == "gemini"
    if gemini:
        tok = max(tok, GEMINI_PLATZ)                       # only a brake: paid is what is really used
        if gemini_denken(s, modell):
            body["reasoning_effort"] = gemini_denken(s, modell)
    if "api.openai.com" in basis:
        body["max_completion_tokens"] = max(tok, 4000)    # Denk-Modelle brauchen Spielraum
    else:
        body["max_tokens"] = tok
    body.update(denk_zusatz(s, anbieter, basis))
    denkt = bool(body.get("chat_template_kwargs", {}).get("enable_thinking"))
    budget = body.get("thinking_budget_tokens") or 0
    if denkt:
        body["max_tokens"] = max(tok, 4000, budget + 2500)    # thinking counts against the limit
    kopf = {"Authorization": "Bearer " + key} if key else {}
    # A server that ignores the budget keeps thinking: stop listening a bit beyond it (one stream piece is one token).
    grenze = budget + 250 if budget else 0
    pausen = list(GEMINI_PAUSEN) if gemini else []
    try:
        for versuch in (1, 2):
            r = None
            while r is None:
                try:
                    r = netz.oeffnen(basis + "/chat/completions", erlaubt(s), body, kopf, zeit=300)
                except urllib.error.HTTPError as e:  # manche Server kennen eine Option nicht: ohne sie nochmal
                    if pausen and e.code in (500, 502, 503, 504):          # overloaded: usually gone in a moment
                        e.close()
                        time.sleep(pausen.pop(0))
                        continue
                    weg = next((k for k in ("reasoning_effort", "reasoning_budget_message", "thinking_budget_tokens",
                                            "chat_template_kwargs", "stream_options", "max_tokens",
                                            "max_completion_tokens") if k in body), None)
                    if e.code != 400 or not weg:
                        raise
                    del body[weg]
            sichtbar, gedanken, ende = False, 0, ""
            davor = (z.get("ein") or 0, z.get("aus") or 0) if gemini and versuch == 2 else (0, 0)   # both are billed
            with r:
                for ev in _sse(r):
                    if ev.get("error"):
                        f = ev["error"]
                        raise KIFehler("API: " + str(f.get("message") if isinstance(f, dict) else f)[:300])
                    if ev.get("usage"):
                        ein, aus = verbrauch_openai(ev["usage"], anbieter)
                        z["ein"], z["aus"] = davor[0] + ein, davor[1] + aus
                    ch = (ev.get("choices") or [{}])[0] or {}
                    ende = ch.get("finish_reason") or ende
                    delta = ch.get("delta") or {}
                    c = delta.get("content")                  # never "reasoning_content": thinking stays hidden
                    if c:
                        sichtbar = sichtbar or bool(c.strip())
                        yield c
                    elif delta.get("reasoning_content") or delta.get("reasoning"):
                        gedanken += 1
                        if grenze and gedanken > grenze and not sichtbar:
                            break
            if gemini and not sichtbar:                       # never hand on an empty answer as if it were one
                grund = _leer_grund(ende)
                if versuch == 2 or "Inhaltsfilter" in grund:
                    raise KIFehler("API: " + grund)
                z["leer_wiederholt"] = True
                if ende == "length" and "max_tokens" in body:
                    body["max_tokens"] = 2 * tok
                continue
            if sichtbar or (versuch == 1 and not denkt):
                return
            if versuch == 1:                                  # thinking left no answer: same question without it
                z["ohne_denken_wiederholt"] = True
                body.pop("thinking_budget_tokens", None)
                body.pop("reasoning_budget_message", None)
                body["chat_template_kwargs"] = {"enable_thinking": False}
                body["max_tokens"] = tok
        raise KIFehler("API: Die KI hat keine Antwort geliefert.")
    except urllib.error.HTTPError as e:
        try:
            roh = e.read(20000)
        except Exception:
            roh = b""
        if gemini and e.code in (429, 500, 502, 503, 504):
            lage = _gemini_lage(e.code, roh)
            rat = "Später nochmal versuchen." if e.code == 429 else "Gleich nochmal versuchen."
            raise Ausgelastet("API: %s (%s). %s" % (lage, e.code, rat), lage)
        msg = fehler_text(e, roh)
        if e.code == 401:
            msg = "Schlüssel ungültig. Bitte in den Einstellungen prüfen."
        elif e.code == 429:
            msg = "Limit erreicht oder kein Guthaben (429)."
        raise KIFehler("API: " + msg)
    except netz.NetzFehler as e:
        raise KIFehler("API: " + str(e))
    except (urllib.error.URLError, OSError):
        raise KIFehler("API nicht erreichbar (%s)." % basis)


def _gemini(s, modell, system, msgs, z, ereignis):
    try:
        for stueck in _openai(als_openai(s), modell, system, msgs, z, ereignis, "gemini"):
            yield stueck
    except Ausgelastet as e:
        raise Ausgelastet(str(e).replace("API: ", "", 1), e.lage)       # the sentence names Gemini itself
    except KIFehler as e:
        raise KIFehler(str(e).replace("API:", "Gemini:", 1).replace("API nicht", "Gemini nicht", 1))


def _openrouter(s, modell, system, msgs, z, ereignis):
    try:
        for stueck in _openai(als_openai(s, "openrouter"), modell, system, msgs, z, ereignis, "openrouter"):
            yield stueck
    except KIFehler as e:
        raise KIFehler(str(e).replace("API:", "OpenRouter:", 1).replace("API nicht", "OpenRouter nicht", 1))


STROEME = {"ollama": _ollama, "claude": _claude, "openai": _openai, "gemini": _gemini, "openrouter": _openrouter}


def stream(s, anbieter, modell, system, msgs, z, ereignis=lambda e: None):
    if anbieter not in STROEME:
        raise KIFehler("Unbekannter Anbieter.")
    if s.get("strikt_lokal") and ist_cloud(s, anbieter):     # letzte Sicherung, falls ein Weg die Weiche umgeht
        raise KIFehler(STRIKT_SPERRE)
    return STROEME[anbieter](s, modell, system, msgs, z, ereignis)
