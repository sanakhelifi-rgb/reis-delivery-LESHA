"""core.llm_adapter — optional LLM call (Cerebras, Google Gemini, or Anthropic).

Active only when `llm: true` in project.yaml. Picks the provider by env vars
unless the caller specifies `provider=` explicitly:

  • `CEREBRAS_API_KEY`  → Cerebras Cloud (free tier, very fast — cloud.cerebras.ai)
  • `GEMINI_API_KEY`    → Google Gemini (free tier, aistudio.google.com)
  • `ANTHROPIC_API_KEY` → Anthropic Claude

Precedence when multiple keys are set: Cerebras > Gemini > Anthropic.
Override via the `LLM_PROVIDER` env var or the `provider=` arg.
"""
from __future__ import annotations

import os
from typing import Literal, Optional

Provider = Literal["anthropic", "gemini", "cerebras"]

_DEFAULT_MODELS: dict[Provider, str] = {
    "anthropic": "claude-haiku-4-5-20251001",
    "gemini":    "gemini-2.0-flash",
    # Cerebras model lineup varies by tier. `llama3.1-8b` is the broadest
    # free-tier default. Override per-project with the env var
    # `CEREBRAS_MODEL=<id>` (e.g. `llama-3.3-70b`, `llama-4-scout-17b-16e-instruct`,
    # `qwen-3-32b`) — see https://inference-docs.cerebras.ai/introduction
    # for the live model list available to your account.
    "cerebras":  "llama3.1-8b",
}

# Per-provider model override via env var. Empty / unset → use _DEFAULT_MODELS.
_MODEL_ENV_VARS: dict[Provider, str] = {
    "anthropic": "ANTHROPIC_MODEL",
    "gemini":    "GEMINI_MODEL",
    "cerebras":  "CEREBRAS_MODEL",
}


def has_llm_credentials() -> bool:
    """True iff at least one provider's API key is set in env."""
    return bool(
        (os.environ.get("CEREBRAS_API_KEY") or "").strip()
        or (os.environ.get("GEMINI_API_KEY") or "").strip()
        or (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    )


def _resolve_provider(provider: Optional[Provider]) -> Provider:
    if provider:
        return provider
    forced = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if forced in ("anthropic", "gemini", "cerebras"):
        return forced  # type: ignore[return-value]
    if (os.environ.get("CEREBRAS_API_KEY") or "").strip():
        return "cerebras"
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        return "gemini"
    if (os.environ.get("ANTHROPIC_API_KEY") or "").strip():
        return "anthropic"
    raise RuntimeError(
        "No LLM API key found. Set CEREBRAS_API_KEY (recommended, free tier at "
        "cloud.cerebras.ai), GEMINI_API_KEY, or ANTHROPIC_API_KEY in .env, "
        "or pass api_key=... / provider=... explicitly."
    )


def complete(
    prompt: str,
    *,
    provider: Optional[Provider] = None,
    model: Optional[str] = None,
    max_tokens: int = 1024,
    api_key: Optional[str] = None,
) -> str:
    """Send a single user message; return the concatenated text response.

    Args:
      prompt:     The user-message text.
      provider:   None (auto-detect by env) | "anthropic" | "gemini" | "cerebras".
      model:      Provider-specific model id. None → provider's default
                  (Claude Haiku 4.5 / Gemini 2.0 Flash / Llama 3.3 70B).
      max_tokens: Output token budget.
      api_key:    Explicit key override; else reads the provider's env var.
    """
    p = _resolve_provider(provider)
    # Resolution order for model:
    #   1. explicit `model=` arg from the caller
    #   2. provider-specific env var (CEREBRAS_MODEL / GEMINI_MODEL / ANTHROPIC_MODEL)
    #   3. hard-coded default for the provider
    env_model = (os.environ.get(_MODEL_ENV_VARS[p], "") or "").strip()
    chosen_model = model or env_model or _DEFAULT_MODELS[p]
    if p == "cerebras":
        return _complete_cerebras(prompt, chosen_model, max_tokens, api_key)
    if p == "anthropic":
        return _complete_anthropic(prompt, chosen_model, max_tokens, api_key)
    if p == "gemini":
        return _complete_gemini(prompt, chosen_model, max_tokens, api_key)
    raise RuntimeError(f"Unknown LLM provider: {p}")


def _complete_anthropic(prompt: str, model: str, max_tokens: int,
                        api_key: Optional[str]) -> str:
    key = (api_key or os.environ.get("ANTHROPIC_API_KEY", "")).strip()
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set. Required for the `anthropic` provider."
        )
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "`anthropic` package not installed. `pip install anthropic`."
        ) from e
    client = anthropic.Anthropic(api_key=key)
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    parts = []
    for block in response.content:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "".join(parts)


def _complete_gemini(prompt: str, model: str, max_tokens: int,
                     api_key: Optional[str]) -> str:
    key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY not set. Required for the `gemini` provider. "
            "Get a free key at https://aistudio.google.com/apikey."
        )
    try:
        from google import genai
        from google.genai import types as genai_types
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "`google-genai` package not installed. `pip install google-genai`."
        ) from e
    client = genai.Client(api_key=key)
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=genai_types.GenerateContentConfig(
            max_output_tokens=max_tokens,
        ),
    )
    return (response.text or "").strip()


def _complete_cerebras(prompt: str, model: str, max_tokens: int,
                       api_key: Optional[str]) -> str:
    key = (api_key or os.environ.get("CEREBRAS_API_KEY", "")).strip()
    if not key:
        raise RuntimeError(
            "CEREBRAS_API_KEY not set. Required for the `cerebras` provider. "
            "Get a free key at https://cloud.cerebras.ai/."
        )
    try:
        from cerebras.cloud.sdk import Cerebras
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "`cerebras_cloud_sdk` package not installed. "
            "`pip install cerebras_cloud_sdk`."
        ) from e
    client = Cerebras(api_key=key)
    response = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    # OpenAI-shaped response: .choices[0].message.content
    if not response.choices:
        return ""
    msg = response.choices[0].message
    return (getattr(msg, "content", None) or "").strip()
