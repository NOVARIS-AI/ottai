"""Grok (xAI) and Gemini, wrapped to look like the Anthropic client."""
import contextlib
import json
import os
import time
import urllib.error
import urllib.request
from types import SimpleNamespace as NS

PROVIDERS = {  # name: (base URL, key variable, default model)
    "xai": (os.getenv("XAI_BASE_URL", "https://api.grok.com/v1"), "XAI_API_KEY", "grok-4.7"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "gemini-3.8-flash"),
}


def to_openai(system, messages):
    out = [{"role": "system", "content": system}]
    for message in messages:
        role, content = message["role"], message["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        parts, calls, shots = [], [], []
        for block in content:
            kind = block["type"]
            if kind == "text":
                parts.append({"type": "text", "text": block["text"]})
            elif kind == "image":
                src = block["source"]
                parts.append({"type": "image_url", "image_url": {
                    "url": f"data:{src['media_type']};base64,{src['data']}"}})
            elif kind == "document":
                raise RuntimeError("PDF input works with Anthropic models only. Use /clear to continue.")
            elif kind == "tool_use":
                item = {"id": block["id"], "type": "function", "function": {
                    "name": block["name"], "arguments": json.dumps(block["input"])}}
                if "extra" in block:  # Gemini thought signature, must be sent back
                    item["extra_content"] = block["extra"]
                calls.append(item)
            elif kind == "tool_result":
                result = block["content"]
                if isinstance(result, list):  # tool messages hold text only; send images after
                    for item in result:
                        if item["type"] == "image":
                            src = item["source"]
                            shots.append({"type": "image_url", "image_url": {
                                "url": f"data:{src['media_type']};base64,{src['data']}"}})
                    result = "\n".join(i["text"] for i in result if i["type"] == "text")
                out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": str(result)})
        if role == "assistant":
            item = {"role": role, "content": "".join(p["text"] for p in parts) or None}
            if calls:
                item["tool_calls"] = calls
            out.append(item)
        elif parts:
            out.append({"role": role, "content": parts})
        if shots:
            out.append({"role": "user", "content": shots})
    return out


class Client:
    def __init__(self, name):
        self.name = name
        self.url, variable, _ = PROVIDERS[name]
        self.key = os.environ[variable]
        self.messages = self

    def post(self, path, body):
        request = urllib.request.Request(
            f"{self.url}/{path}", json.dumps(body).encode(),
            {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
             "User-Agent": "Ottai"})
        for attempt in range(4):
            try:
                return urllib.request.urlopen(request, timeout=600)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 529) or attempt == 3:
                    raise RuntimeError(f"{e.code}: {e.read().decode('utf-8', 'replace')[:500]}")
            except urllib.error.URLError:
                if attempt == 3:
                    raise
            time.sleep(2 ** attempt)

    def search(self, model, query):
        ask = [{"role": "user", "content": f"Search the web and answer with source URLs: {query}"}]
        if self.name == "xai":
            with self.post("responses", {"model": model, "input": ask, "tools": [{"type": "web_search"}]}) as r:
                data = json.load(r)
            return "\n".join(c["text"] for item in data.get("output", []) if item.get("type") == "message"
                             for c in item.get("content", []) if c.get("type") == "output_text") or "No results."
        return self.google_search(model, query)

    def google_search(self, model, query):
        """Grounding with Google Search uses Gemini's native endpoint."""
        url = f"{self.url.removesuffix('/openai')}/models/{model}:generateContent"
        body = {"contents": [{"parts": [{"text": query}]}], "tools": [{"google_search": {}}]}
        request = urllib.request.Request(
            url, json.dumps(body).encode(),
            {"x-goog-api-key": self.key, "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=600) as response:
            candidate = (json.load(response).get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", []))
        chunks = candidate.get("groundingMetadata", {}).get("groundingChunks", [])
        sources = "\n".join(f"{c['web'].get('title', '')}: {c['web']['uri']}" for c in chunks if "web" in c)
        return f"{text}\n{sources}".strip() or "No results."

    def request_body(self, model, max_tokens, system, tools, messages):
        return {"model": model, "max_tokens": max_tokens, "messages": to_openai(system, messages),
                "tools": [{"type": "function", "function": {
                    "name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
                    for t in tools if "input_schema" in t]}

    def create(self, **kwargs):
        with self.stream(**kwargs) as stream:
            list(stream.text_stream)
            return stream.get_final_message()

    @contextlib.contextmanager
    def stream(self, **kwargs):
        body = {**self.request_body(**kwargs), "stream": True, "stream_options": {"include_usage": True}}
        with self.post("chat/completions", body) as response:
            text, calls, meta = [], {}, {"stop": None, "tokens": 0, "out": 0}

            def chunks():
                for raw in response:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    data = json.loads(payload)
                    if data.get("error"):
                        raise RuntimeError(str(data["error"])[:500])
                    if data.get("usage"):
                        meta["tokens"] = data["usage"].get("prompt_tokens", 0)
                        meta["out"] = data["usage"].get("completion_tokens", 0)
                    for choice in data.get("choices") or []:
                        meta["stop"] = choice.get("finish_reason") or meta["stop"]
                        delta = choice.get("delta") or {}
                        for c in delta.get("tool_calls") or []:
                            key = c.get("index", 0)
                            if key in calls and c.get("id") and calls[key]["id"] != c["id"]:
                                key = len(calls)
                            call = calls.setdefault(key, {"id": "", "name": "", "args": "", "extra": None})
                            call["extra"] = c.get("extra_content") or call["extra"]
                            function = c.get("function") or {}
                            call["id"] = c.get("id") or call["id"]
                            call["name"] = function.get("name") or call["name"]
                            call["args"] += function.get("arguments") or ""
                        if delta.get("content"):
                            text.append(delta["content"])
                            yield delta["content"]

            def final():
                if meta["stop"] is None:
                    raise RuntimeError("The reply stream ended early.")
                content = [NS(type="text", text="".join(text))] if text else []
                for c in calls.values():
                    try:
                        args = json.loads(c["args"] or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    content.append(NS(type="tool_use", id=c["id"] or f"call_{len(content)}",
                                      name=c["name"], input=args, extra=c["extra"]))
                stop = "max_tokens" if meta["stop"] == "length" else "end_turn"
                return NS(content=content, stop_reason=stop, usage=NS(input_tokens=meta["tokens"], output_tokens=meta["out"]))

            yield NS(text_stream=chunks(), get_final_message=final)
