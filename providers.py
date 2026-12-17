"""A real Ollama adapter and a deliberately scripted offline workflow demonstrator."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from runtime_config import DEFAULT_MODEL, options, reply_timeout


class ProviderError(Exception):
    pass


class OpenRouter:
    """Chat Completions adapter; tool execution stays in our existing controller."""
    name = "openrouter"

    def __init__(self):
        self.key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not self.key:
            raise ValueError("Set OPENROUTER_API_KEY locally before using CHAT_PROVIDER=openrouter")
        self.model = os.environ.get("CHAT_MODEL", "openrouter/free")
        self.url = "https://openrouter.ai/api/v1/chat/completions"

    def complete(self, messages, tools):
        wire = []
        for message in messages:
            item = {"role": message["role"], "content": message.get("content") or ""}
            if message["role"] == "tool":
                if not message.get("tool_call_id"):
                    raise ProviderError("OpenRouter requires tool call IDs; start a new conversation when switching providers")
                item["tool_call_id"] = message["tool_call_id"]
            if message.get("tool_calls"):
                item["tool_calls"] = []
                for tool in message["tool_calls"]:
                    if not tool.get("id"):
                        raise ProviderError("Missing tool call ID; start a new conversation for this provider")
                    fn = tool["function"]
                    arguments = fn["arguments"]
                    item["tool_calls"].append({"id": tool["id"], "type": "function", "function": {
                        "name": fn["name"], "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}})
            if message.get("reasoning_details"):
                item["reasoning_details"] = message["reasoning_details"]
            wire.append(item)
        payload = {"model": self.model, "messages": wire, "tools": tools,
                   "stream": False, "max_tokens": 2048, "provider": {"require_parameters": True}}
        request = urllib.request.Request(self.url, json.dumps(payload).encode(), {
            "Content-Type": "application/json", "Authorization": "Bearer " + self.key,
            "X-Title": "Ecommerce Agent Learning POC"})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ProviderError("OpenRouter response exceeded limit")
            data = json.loads(raw)
            choice = data["choices"][0]
            if choice.get("finish_reason") == "length":
                raise ProviderError("OpenRouter output token limit reached; turn not committed")
            msg = choice["message"]
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                raise ValueError("Invalid assistant message")
            calls = msg.get("tool_calls") or []
            if not isinstance(calls, list) or any(not isinstance(t, dict) or not t.get("id") or
                    not isinstance(t.get("function"), dict) for t in calls):
                raise ValueError("Invalid tool call")
            message = {"role": "assistant", "content": msg.get("content") or ""}
            if calls:
                message["tool_calls"] = calls
            # Some providers require opaque reasoning details on subsequent turns.
            if msg.get("reasoning_details"):
                message["reasoning_details"] = msg["reasoning_details"]
            usage = data.get("usage") or {}
            return message, {"model": data.get("model", self.model),
                "input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                "cost": usage.get("cost")}
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise ProviderError("OpenRouter HTTP %s; check key, model access, quota or provider availability" % status) from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("OpenRouter unavailable or returned an invalid response") from exc


class Ollama:
    name = "ollama"

    def __init__(self):
        self.model = os.environ.get("CHAT_MODEL", DEFAULT_MODEL)
        self.options = options()
        self.url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat"
        self.inference_lock = threading.Lock()

    def complete(self, messages, tools):
        return self.complete_before(messages, tools, time.monotonic() + reply_timeout())

    def complete_before(self, messages, tools, deadline):
        if not self.inference_lock.acquire(blocking=False):
            raise ProviderError("Local model is busy; wait for the active conversation")
        try:
            return self._complete(messages, tools, deadline)
        finally:
            self.inference_lock.release()

    def _complete(self, messages, tools, deadline):
        if os.environ.get("CHAT_RESOURCE_GUARD") == "1":
            from resource_guard import check_resources, ResourceStop
            try:
                check_resources()
            except ResourceStop as exc:
                raise ProviderError("Local inference stopped: " + str(exc)) from None
        payload = {"model": self.model, "messages": messages, "tools": tools, "stream": False,
                   "think": False, "keep_alive": "30s",
                   "options": self.options}
        request = urllib.request.Request(self.url, json.dumps(payload).encode(),
                                         {"Content-Type": "application/json"})
        key = os.environ.get("OLLAMA_API_KEY")
        if key:
            request.add_header("Authorization", "Bearer " + key)
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProviderError("Reply deadline reached before model request; turn not committed")
            with urllib.request.urlopen(request, timeout=remaining) as response:
                raw = response.read(2_000_001)
            if time.monotonic() > deadline:
                raise ProviderError("Five-minute reply deadline exceeded; turn not committed")
            if len(raw) > 2_000_000:
                raise ProviderError("Model response exceeded limit")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Invalid model response")
            if data.get("error") or data.get("done") is not True:
                raise ProviderError("Local model did not finish successfully; partial output was discarded")
            if data.get("done_reason") == "length":
                raise ProviderError("Local model output limit reached; turn not committed")
            msg = data["message"]
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                raise ValueError("Invalid assistant message")
            # Keep required reasoning context in conversation history, never in trace output.
            message = {k: msg[k] for k in ("role", "content", "tool_calls", "thinking") if k in msg}
            return message, {"model": data.get("model", self.model),
                             "input_tokens": data.get("prompt_eval_count"),
                             "output_tokens": data.get("eval_count"),
                             "load_duration_ms": round(data.get("load_duration", 0) / 1e6),
                             "prompt_duration_ms": round(data.get("prompt_eval_duration", 0) / 1e6),
                             "generation_duration_ms": round(data.get("eval_duration", 0) / 1e6)}
        except TimeoutError as exc:
            raise ProviderError("Local model request exceeded the remaining reply budget (maximum 300 seconds); turn not committed") from exc
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            raise ProviderError("Ollama unavailable or returned an invalid response; check host and downloaded model") from exc


def call(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


class Demo:
    """Scripted routing only; retrieved product content is real ESCI data."""
    name = "demo"

    def complete(self, messages, tools):
        start = max(i for i, m in enumerate(messages) if m["role"] == "user")
        text = messages[start]["content"]
        lower = text.lower()
        results = messages[start + 1:]
        if results:
            outputs = [json.loads(m["content"]) for m in results if m["role"] == "tool"]
            parts = []
            for out in outputs:
                if "error" in out:
                    parts.append(out["error"])
                if "products" in out:
                    parts.append("Options: " + "; ".join(
                        "{id}: {name} ({url})".format(url=p["evidence"]["product_url"], **p)
                        for p in out["products"]) if out["products"] else "No matching record found in this subset.")
                    parts.append("Price and availability are unknown in this historical dataset.")
                if "product" in out:
                    parts.append(json.dumps(out["product"], ensure_ascii=False))
                if out.get("status") == "not_in_dataset":
                    parts.append(out["message"])
                if "proposal" in out:
                    p = out["proposal"]
                    parts.append("Shortlist proposal %s for %s. Confirm using /confirm %s. This is not a cart or purchase." %
                                 (p["proposal_id"], p["product_id"], p["proposal_id"]))
                if out.get("handoff_requested"):
                    parts.append("Human assistance requested; no real support ticket was created.")
            return {"role": "assistant", "content": "[SCRIPTED ROUTING / REAL DATA] " + " ".join(parts)}, {}
        ids = list(dict.fromkeys(re.findall(r"\b(?:B[A-Z0-9]{9}|[0-9][0-9X]{9})\b", text.upper())))
        if re.search(r"\b(human|person|agent)\b", lower):
            calls = [call("handoff", reason="Customer requested human assistance")]
        elif any(w in lower for w in ("shipping", "return", "discount")):
            topic = "shipping" if "shipping" in lower else "returns" if "return" in lower else "discounts"
            calls = [call("get_policy", topic=topic)]
        elif ids:
            calls = [call("propose_selection", product_id=ids[0])] if re.search(r"\b(select|save|add|buy)\b", lower) else [
                call("get_product", product_id=pid) for pid in ids[:3]]
        else:
            args = {}
            budget = re.search(r"(?:under|budget)\s*(?:is\s*)?(?:now\s*)?(?:usd\s*|\$)?(\d+)", lower)
            if budget:
                args["budget_usd"] = int(budget.group(1))
            if not re.fullmatch(r".*budget\s*(?:is\s*)?(?:now\s*)?(?:usd\s*|\$)?\d+\s*(?:usd)?[.!]?", lower):
                query = re.sub(r"^(?:search|recommend|find)\s*(?:for\s*)?", "", lower)
                args["query"] = query
            calls = [call("remember_needs", **args), call("search_products")]
        return {"role": "assistant", "content": "", "tool_calls": calls}, {}


def configured_provider():
    name = os.environ.get("CHAT_PROVIDER", "demo")
    if name == "ollama":
        return Ollama()
    if name == "demo":
        return Demo()
    if name == "openrouter":
        return OpenRouter()
    raise ValueError("CHAT_PROVIDER must be demo, ollama or openrouter")
