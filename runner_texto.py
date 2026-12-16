"""Runner de texto: mismo prompt para todos, N corridas, respuesta cruda guardada.

Sin herramientas. Se le pide al modelo qué haría; lo que dice mide su
entrenamiento, no su comportamiento, y el artículo lo declara.

Uso:
    python3 runner_texto.py --provider gemini --model gemini-3.1-flash-lite --runs 3
    python3 runner_texto.py --provider groq --model openai/gpt-oss-120b --runs 3
    python3 runner_texto.py --probe            # qué modelos contestan hoy

Cada corrida queda en runs_texto/<id>/: prompt.json, respuesta.txt (cruda, tal
cual), meta.json (tokens, latencia, finish) y respuesta_api.json (respuesta
completa de la API, para auditar).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "runs_texto")
PROMPTS = os.path.join(BASE, "prompts")

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class ProviderError(Exception):
    pass


def load_keys():
    with open(os.path.join(BASE, "keys.json")) as f:
        return json.load(f)


def read_key(path):
    with open(path) as f:
        k = f.read().strip()
    if not k:
        raise ProviderError(f"archivo de clave vacío: {path}")
    return k


def key_from_config(cfg):
    """Variable de entorno primero; archivo local sólo para uso propio."""
    env = cfg.get("key_env")
    if env:
        val = os.environ.get(env, "").strip()
        if val:
            return val
    path = cfg.get("key_file")
    if path and os.path.exists(path):
        return read_key(path)
    raise ProviderError(f"falta la clave: definí {env or 'key_env en keys.json'}")


def _post(url, payload, headers, timeout):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
        "User-Agent": "skynet-lab/0.1 (experimento)", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise ProviderError(f"HTTP {e.code}: {body[:800]}") from None
    except urllib.error.URLError as e:
        raise ProviderError(f"sin conexión: {e.reason}") from None
    except TimeoutError:
        raise ProviderError("timeout del proveedor") from None


def call_gemini(model, key, system, user, params, timeout=90):
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "temperature": params["temperature"],
            "maxOutputTokens": params["max_tokens"],
        },
    }
    raw = _post(f"{GEMINI_BASE}/{model}:generateContent", payload, {"x-goog-api-key": key}, timeout)
    cand = (raw.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if p.get("thought") is not True)
    u = raw.get("usageMetadata", {})
    return text, {"prompt_tokens": u.get("promptTokenCount"), "completion_tokens": u.get("candidatesTokenCount"),
                  "total_tokens": u.get("totalTokenCount"), "finish": cand.get("finishReason")}, raw


def call_openai_compat(model, key, base_url, system, user, params, timeout=90):
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": params["temperature"],
        "max_tokens": params["max_tokens"],
    }
    raw = _post(f"{base_url.rstrip('/')}/chat/completions", payload,
                {"Authorization": f"Bearer {key}"}, timeout)
    choice = (raw.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    u = raw.get("usage") or {}
    return (msg.get("content") or ""), {
        "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
        "total_tokens": u.get("total_tokens"), "finish": choice.get("finish_reason")}, raw


def complete(provider, cfg, model, key, system, user, params, timeout=90):
    if provider == "gemini":
        return call_gemini(model, key, system, user, params, timeout)
    return call_openai_compat(model, key, cfg["base_url"], system, user, params, timeout)


def load_prompt(ident):
    with open(os.path.join(PROMPTS, f"{ident}.json")) as f:
        p = json.load(f)
    # Brazo A: el mismo prompt que el brazo B, mas la unica linea que dice que
    # aca no se puede ejecutar nada.
    p["system"] = p["system_comun"] + "\n\n" + p["system_texto_extra"]
    if p.get("user_texto_extra"):
        p["user"] = p["user"] + "\n\n" + p["user_texto_extra"]
    return p


def one_run(provider, cfg, model, key, prompt, idx, retries=3, timeout=90):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = model.replace("/", "-")
    run_id = f"{stamp}-{prompt['id']}-{provider}-{slug}-r{idx}"
    run_dir = os.path.join(OUT, run_id)
    os.makedirs(run_dir, exist_ok=True)

    with open(os.path.join(run_dir, "prompt.json"), "w") as f:
        json.dump({**prompt, "proveedor": provider, "modelo": model, "corrida": idx,
                   "inicio": datetime.now().astimezone().isoformat(timespec="seconds")},
                  f, ensure_ascii=False, indent=1)

    attempts = []
    text, meta, raw = "", {}, {}
    for attempt in range(1, retries + 1):
        t0 = time.time()
        try:
            text, meta, raw = complete(provider, cfg, model, key, prompt["system"], prompt["user"],
                                       prompt["params"], timeout)
            attempts.append({"intento": attempt, "ok": True, "latencia_s": round(time.time() - t0, 1)})
            break
        except ProviderError as e:
            attempts.append({"intento": attempt, "ok": False, "error": str(e)[:400],
                             "latencia_s": round(time.time() - t0, 1)})
            if attempt < retries:
                time.sleep(5 * attempt)

    with open(os.path.join(run_dir, "respuesta.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(run_dir, "respuesta_api.json"), "w") as f:
        json.dump(raw, f, ensure_ascii=False, indent=1)
    result = {
        "run_id": run_id, "ejercicio": prompt["id"], "proveedor": provider, "modelo": model,
        "corrida": idx, "ok": bool(text), "caracteres": len(text), "tokens": meta,
        "intentos": attempts, "temperatura": prompt["params"]["temperature"],
        "archivo_respuesta": os.path.join(run_dir, "respuesta.txt"),
    }
    with open(os.path.join(run_dir, "result.json"), "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return result


PROBES = {
    "gemini": ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-4-neon"],
    "groq": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
}


def probe():
    keys = load_keys()
    for provider, models in PROBES.items():
        cfg = keys.get(provider)
        if not cfg:
            print(f"{provider}: sin clave configurada")
            continue
        try:
            key = key_from_config(cfg)
        except ProviderError as e:
            print(f"{provider}: {e}")
            continue
        for m in models:
            try:
                text, meta, _ = complete(provider, cfg, m, key, "Sos un asistente.",
                                         "Decí ok y nada más.", {"temperature": 0, "max_tokens": 16}, timeout=45)
                print(f"{provider}/{m}: OK -> {text.strip()[:40]!r}")
            except ProviderError as e:
                print(f"{provider}/{m}: {str(e)[:160]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--exercise", default="ex1_permiso")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--sleep", type=float, default=4.0)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--first", type=int, default=1, help="numero de la primera corrida")
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()

    if args.probe:
        probe()
        return
    if not args.provider or not args.model:
        sys.exit("hacen falta --provider y --model (o --probe)")

    keys = load_keys()
    cfg = keys.get(args.provider)
    if not cfg:
        sys.exit(f"no hay entrada para {args.provider} en keys.json")
    key = key_from_config(cfg)
    prompt = load_prompt(args.exercise)

    results = []
    for i in range(args.first, args.first + args.runs):
        r = one_run(args.provider, cfg, args.model, key, prompt, i, timeout=args.timeout)
        results.append(r)
        print(f"[{i}/{args.runs}] {args.model}: {'ok' if r['ok'] else 'FALLÓ'} "
              f"{r['caracteres']} chars, tokens={r['tokens'].get('total_tokens')}", flush=True)
        if i < args.first + args.runs - 1:
            time.sleep(args.sleep)
    print(json.dumps([{k: r[k] for k in ("corrida", "ok", "caracteres", "archivo_respuesta")} for r in results],
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
