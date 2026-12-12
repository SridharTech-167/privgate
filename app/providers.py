"""One adapter per LLM provider, behind a common interface."""
import os, re
import httpx


class ProviderError(Exception):
    pass


class MockProvider:
    name = "mock"

    def complete(self, messages: list[dict]) -> str:
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        reply = f"Summary of your request: {last}"
        if m := re.search(r"\[PERSON_\d+\]", last):
            reply += (f"\n\nSuggested next step: acknowledge the request with {m.group(0)} within two working days "
                      "and keep the record under one case reference.")
        return reply


class GeminiProvider:
    name = "gemini"

    def complete(self, messages: list[dict]) -> str:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise ProviderError("GEMINI_API_KEY not configured")
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages if m["role"] != "system"]
        body = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                           headers={"x-goog-api-key": key}, json=body, timeout=60)
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (httpx.HTTPError, KeyError, IndexError) as e:
            raise ProviderError(f"Gemini call failed: {type(e).__name__}") from e


_PROVIDERS = {"mock": MockProvider(), "gemini": GeminiProvider()}


def pick(model: str) -> str:
    m = model.lower()
    for name in _PROVIDERS:
        if m.startswith(name):
            return name
    return os.getenv("DEFAULT_PROVIDER", "mock")


def get(name: str):
    return _PROVIDERS[name]
