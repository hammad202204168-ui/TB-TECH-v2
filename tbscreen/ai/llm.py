"""Claude client (Anthropic Messages API with tool use). Needs ANTHROPIC_API_KEY. ANTHROPIC_MODEL picks the model (default below).
Without a key the assistant still works in retrieval-only mode (see agent.py): it shows the best passages with their sources and writes no prose of its own."""
import os

DEFAULT_MODEL = "claude-sonnet-5-5"


class LLMError(RuntimeError): pass


class Claude:
    def __init__(self, api_key=None, model=None):
        import anthropic
        self.model = model or os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL); self._a = anthropic
        self.client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"], timeout=60.0, max_retries=2)

    def create(self, system, messages, tools=None, max_tokens=1200):
        try:
            return self.client.messages.create(model=self.model, max_tokens=max_tokens, system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}], messages=messages, tools=tools or [], temperature=0.2)
        except self._a.APIStatusError as e: raise LLMError(f"api_{e.status_code}") from e
        except self._a.APIConnectionError as e: raise LLMError("api_unreachable") from e


def available(): return bool(os.environ.get("ANTHROPIC_API_KEY"))


def get():
    return Claude() if available() else None
