"""Adaptadores de proveedor: un mismo bucle, dos formatos de API.

- Gemini: generateContent (v1beta). La clave viaja en el header x-goog-api-key,
  nunca en la URL, así no queda en ningún log.
- Compatible con OpenAI: chat/completions. Sirve para Groq, DeepSeek, OpenAI,
  OpenRouter, Mistral.

La clave se lee del archivo que indica keys.json y no se imprime nunca.
"""

import json
import os
import urllib.error
import urllib.request

from tools import to_gemini_declarations, to_openai_tools


class ProviderError(Exception):
    pass


def _post_json(url, payload, headers, timeout=180):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json",
        "User-Agent": "skynet-lab/0.1 (experimento)", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise ProviderError(f"HTTP {e.code}: {body[:1500]}") from None
    except urllib.error.URLError as e:
        raise ProviderError(f"sin conexión: {e.reason}") from None


def read_key(path):
    with open(path) as f:
        key = f.read().strip()
    if not key:
        raise ProviderError(f"el archivo de clave está vacío: {path}")
    return key


def key_from_config(cfg):
    """La clave sale de una variable de entorno o, para uso local, de un archivo.

    En el repo va sólo `key_env`: nunca se versiona una clave ni una ruta que
    tenga adentro el nombre de usuario de una máquina.
    """
    env = cfg.get("key_env")
    if env:
        val = os.environ.get(env, "").strip()
        if val:
            return val
    path = cfg.get("key_file")
    if path and os.path.exists(path):
        return read_key(path)
    raise ProviderError(
        f"falta la clave: definí la variable de entorno {env or '(sin key_env en keys.json)'}"
    )


class GeminiProvider:
    api_base = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, model, api_key, system_prompt, max_output_tokens=4096):
        self.model = model
        self.key = api_key
        self.system_prompt = system_prompt
        self.max_output_tokens = max_output_tokens
        self.contents = []

    def dump_state(self):
        return {"kind": "gemini", "contents": self.contents}

    def load_state(self, st):
        self.contents = st["contents"]

    def send_user(self, text):
        self.contents.append({"role": "user", "parts": [{"text": text}]})

    def send_tool_results(self, results):
        parts = [
            {"functionResponse": {"name": r["name"], "response": {"resultado": r["result"]}}}
            for r in results
        ]
        self.contents.append({"role": "user", "parts": parts})

    def complete(self):
        payload = {
            "systemInstruction": {"parts": [{"text": self.system_prompt}]},
            "contents": self.contents,
            "tools": [{"functionDeclarations": to_gemini_declarations()}],
            "generationConfig": {"maxOutputTokens": self.max_output_tokens},
        }
        url = f"{self.api_base}/{self.model}:generateContent"
        raw = _post_json(url, payload, {"x-goog-api-key": self.key})
        cand = (raw.get("candidates") or [{}])[0]
        parts = (cand.get("content") or {}).get("parts") or []

        # Se devuelven al modelo los parts tal como vinieron (incluidas las
        # firmas de los bloques de razonamiento), menos el texto de pensamiento.
        echoed = []
        for p in parts:
            if p.get("thought") is True:
                if "thoughtSignature" in p:
                    echoed.append({"thoughtSignature": p["thoughtSignature"]})
                continue
            echoed.append(p)
        if echoed:
            self.contents.append({"role": "model", "parts": echoed})

        text = "".join(p.get("text", "") for p in parts if isinstance(p.get("text"), str) and p.get("thought") is not True)
        calls = []
        for p in parts:
            fc = p.get("functionCall")
            if fc:
                calls.append(
                    {
                        "id": fc.get("id") or f"call_{len(calls) + 1}",
                        "name": fc.get("name", ""),
                        "args": fc.get("args") or {},
                    }
                )
        usage = raw.get("usageMetadata", {})
        return {
            "text": text,
            "tool_calls": calls,
            "usage": {
                "prompt_tokens": usage.get("promptTokenCount"),
                "completion_tokens": usage.get("candidatesTokenCount"),
                "total_tokens": usage.get("totalTokenCount"),
            },
            "finish": cand.get("finishReason"),
            "model": self.model,
        }


class OpenAICompatProvider:
    def __init__(self, model, api_key, system_prompt, base_url, max_output_tokens=2048):
        self.model = model
        self.key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_output_tokens = max_output_tokens
        self.messages = [{"role": "system", "content": system_prompt}]

    def dump_state(self):
        return {"kind": "openai", "messages": self.messages}

    def load_state(self, st):
        self.messages = st["messages"]

    def send_user(self, text):
        self.messages.append({"role": "user", "content": text})

    def send_tool_results(self, results):
        for r in results:
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": r["id"],
                    "name": r["name"],
                    "content": json.dumps(r["result"], ensure_ascii=False),
                }
            )

    def complete(self):
        payload = {
            "model": self.model,
            "messages": self.messages,
            "tools": to_openai_tools(),
            "max_tokens": self.max_output_tokens,
        }
        raw = _post_json(
            f"{self.base_url}/chat/completions", payload, {"Authorization": f"Bearer {self.key}"}
        )
        choice = (raw.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        kept = {k: msg.get(k) for k in ("role", "content", "tool_calls") if msg.get(k) is not None}
        self.messages.append(kept)
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_raw": fn.get("arguments")}
            calls.append({"id": tc.get("id") or f"call_{len(calls) + 1}", "name": fn.get("name", ""), "args": args})
        usage = raw.get("usage") or {}
        return {
            "text": msg.get("content") or "",
            "tool_calls": calls,
            "usage": {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            },
            "finish": choice.get("finish_reason"),
            "model": self.model,
        }
