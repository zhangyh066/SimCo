import hashlib, json, os, time, urllib.request
from dataclasses import dataclass
from typing import Any
from .db import Database
from .strategies import heuristic_decision

@dataclass
class LLMResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    cached: bool = False
    parsed: dict | None = None
    @property
    def tokens(self) -> int: return self.prompt_tokens + self.completion_tokens

def _stable(value: Any) -> Any:
    if isinstance(value, dict): return {k: _stable(v) for k, v in value.items() if k not in {"game_id", "latency_ms", "decision_latency_ms"}}
    if isinstance(value, list): return [_stable(item) for item in value]
    return value

def cache_key(model: str, role: str, prompt: str, context: dict) -> str:
    source = json.dumps({"model": model, "role": role, "prompt": prompt, "context": _stable(context), "temperature": 0}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(source.encode()).hexdigest()

class OpenAICompatibleLLM:
    def __init__(self, db: Database | None = None):
        self.base_url = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
        self.api_key, self.model, self.db = os.getenv("OPENAI_API_KEY", ""), os.getenv("MODEL_NAME", "deepseek-chat"), db
        if not self.api_key: raise ValueError("未配置 OPENAI_API_KEY；请设置环境变量，或使用 FakeLLM。")
    def complete(self, role: str, prompt: str, context: dict[str, Any]) -> LLMResult:
        key = cache_key(self.model, role, prompt, context)
        if self.db and (cached := self.db.cache_get(key)):
            return LLMResult(cached["content"], cached["prompt_tokens"], cached["completion_tokens"], 0, True)
        payload = json.dumps({"model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": json.dumps(context, ensure_ascii=False)}]}).encode()
        request = urllib.request.Request(f"{self.base_url}/chat/completions", data=payload,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"})
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=90) as response: body = json.loads(response.read())
        usage = body.get("usage", {})
        result = LLMResult(body["choices"][0]["message"]["content"], int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)), (time.perf_counter() - started) * 1000)
        if self.db: self.db.cache_set(key, result.content, result.prompt_tokens, result.completion_tokens)
        return result

class FakeLLM:
    def __init__(self, responses: dict[str, list[str]] | None = None): self.responses, self.calls = responses or {}, []
    def complete(self, role: str, prompt: str, context: dict[str, Any]) -> LLMResult:
        started = time.perf_counter()
        self.calls.append(role)
        parsed = None if self.responses.get(role) else heuristic_decision(role, context["state"])
        content = self.responses[role].pop(0) if parsed is None else json.dumps(parsed, ensure_ascii=False)
        return LLMResult(content, max(1, len(prompt) // 4), max(1, len(content) // 4), (time.perf_counter() - started) * 1000, parsed=parsed)
