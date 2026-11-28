"""One forced tool call against the configured chat provider.

All providers return the tool-call arguments as a JSON string. HTTP failures are
raised as httpx errors so callers can map them to safe, user-facing messages.
Supported: OpenAI (chat completions), Anthropic Claude (messages), and any local
OpenAI-compatible server such as Ollama or llama.cpp (default: Ollama + Qwen).
"""
import json
import re

import httpx

from . import debug_log
from .config import settings


def configured() -> bool:
    if settings.mock_llm:
        return False
    if settings.chat == "openai":
        return bool(settings.openai_api_key.strip())
    if settings.chat == "anthropic":
        return bool(settings.anthropic_api_key.strip())
    return bool(settings.local_llm_base_url.strip() and settings.local_llm_model.strip())


def describe() -> str:
    return {"openai": f"OpenAI {settings.interview_model}",
            "anthropic": f"Claude {settings.anthropic_chat_model}",
            "local": f"local {settings.local_llm_model}"}[settings.chat]


def _json_from_text(text: str) -> str:
    """Local models sometimes answer with JSON in the message instead of a tool call."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    value = json.loads(candidate)
    if isinstance(value, dict) and "arguments" in value and isinstance(value["arguments"], (dict, str)):
        value = value["arguments"]
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _accepts_temperature(model: str) -> bool:
    # Reasoning models (o-series, GPT-5) only accept the default temperature.
    return not re.match(r"^(o\d|gpt-5)", model)


def record_usage(body, *, provider="", model="") -> None:
    """Record only numeric provider counters and trusted configuration model names."""
    if not isinstance(body, dict):
        return
    values = {}
    usage = body.get("usage")
    if isinstance(usage, dict):
        for field, alternative, name in (("prompt_tokens", "input_tokens", "prompt_tokens"),
                                         ("completion_tokens", "output_tokens", "completion_tokens")):
            value = usage.get(field, usage.get(alternative))
            if type(value) in (int, float):
                values[name] = value
    # Native Ollama counters are nanoseconds; absent fields remain absent.
    for key, metric in (("load_duration", "ollama_load_ms"), ("prompt_eval_duration", "ollama_prompt_ms"),
                        ("eval_duration", "ollama_eval_ms"), ("total_duration", "ollama_total_ms")):
        if type(body.get(key)) in (int, float):
            values[metric] = body[key] / 1_000_000
    for key, metric in (("prompt_eval_count", "ollama_prompt_tokens"), ("eval_count", "ollama_completion_tokens")):
        if type(body.get(key)) is int:
            values[metric] = body[key]
    if values:
        debug_log.note(**values, usage_provider=provider, usage_model=model)


def _openai_compatible(url: str, headers: dict, model: str, system: str, user: str, tool: dict,
                       timeout: float, local: bool) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "tools": [{"type": "function", "function": tool}],
        "tool_choice": {"type": "function", "function": {"name": tool["name"]}},
        "parallel_tool_calls": False,
    }
    if local:
        payload.update({"max_tokens": 1500, "temperature": settings.chat_temperature})
        payload.pop("parallel_tool_calls")
    else:
        payload.update({"store": False, "max_completion_tokens": 1200})
        if _accepts_temperature(model):
            payload["temperature"] = settings.chat_temperature
    with debug_log.step("chat_client"):
        client = httpx.Client(timeout=timeout, follow_redirects=False)
    with client:
        with debug_log.step("chat_http"):
            response = client.post(url, headers={**headers, "Content-Type": "application/json"}, json=payload,
                                   extensions=debug_log.http_extensions())
            response.raise_for_status()
        with debug_log.step("chat_decode"):
            body = response.json()
    record_usage(body, provider="local" if local else "openai", model=model)
    message = body["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if calls:
        if len(calls) != 1 or calls[0]["function"]["name"] != tool["name"]:
            raise ValueError("Unexpected provider output")
        arguments = calls[0]["function"]["arguments"]
        return arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
    if local:
        return _json_from_text(message.get("content") or "")
    raise ValueError("Unexpected provider output")


def _anthropic(system: str, user: str, tool: dict) -> str:
    payload = {
        "model": settings.anthropic_chat_model, "max_tokens": 1200, "system": system,
        "temperature": min(settings.chat_temperature, 1.0),
        "messages": [{"role": "user", "content": user}],
        "tools": [{"name": tool["name"], "description": tool.get("description", ""),
                   "input_schema": tool["parameters"]}],
        "tool_choice": {"type": "tool", "name": tool["name"]},
    }
    with httpx.Client(timeout=40, follow_redirects=False) as client:
        response = client.post("https://api.anthropic.com/v1/messages", headers={
            "x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
            "Content-Type": "application/json"}, json=payload, extensions=debug_log.http_extensions())
        response.raise_for_status()
        body = response.json()
    record_usage(body, provider="anthropic", model=payload["model"])
    uses = [block for block in body.get("content", []) if block.get("type") == "tool_use"]
    if len(uses) != 1 or uses[0].get("name") != tool["name"]:
        raise ValueError("Unexpected provider output")
    return json.dumps(uses[0]["input"], ensure_ascii=False)


def call_tool(system: str, user: str, tool: dict) -> str:
    """`tool` is an OpenAI-style function: {name, description, parameters}."""
    if settings.chat == "anthropic":
        return _anthropic(system, user, tool)
    if settings.chat == "local":
        # Qwen3 "thinking" adds latency without helping a structured extraction.
        local_system = system + ("\n/no_think" if "qwen3" in settings.local_llm_model.lower() else "")
        return _openai_compatible(settings.local_llm_base_url.rstrip("/") + "/chat/completions",
                                  {"Authorization": "Bearer ollama"}, settings.local_llm_model,
                                  local_system, user, tool, settings.local_llm_timeout_seconds, local=True)
    return _openai_compatible("https://api.openai.com/v1/chat/completions",
                              {"Authorization": f"Bearer {settings.openai_api_key}"}, settings.interview_model,
                              system, user, tool, 40, local=False)
