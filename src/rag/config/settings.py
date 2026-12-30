"""Reproducible configuration for embeddings and optional answer generation."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class EmbeddingSettings:
    model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    revision: str = "8d6b950845285729817bf8e1af1861502c2fed0c"
    max_tokens: int = 128
    dimension: int = 384
    normalize: bool = True
    passage_prefix: str = ""
    query_prefix: str = ""


MULTILINGUAL_E5 = EmbeddingSettings(
    model_name="intfloat/multilingual-e5-small",
    revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
    max_tokens=512,
    passage_prefix="passage: ",
    query_prefix="query: ",
)

MINIMUM_COSINE = 0.82

LLM_PROVIDER_DEFAULTS: dict[str, tuple[str, str, str | None]] = {
    "groq": (
        "https://api.groq.com/openai/v1",
        "openai/gpt-oss-120b",
        "GROQ_API_KEY",
    ),
    "openai": (
        "https://api.openai.com/v1",
        "gpt-4o-mini",
        "OPENAI_API_KEY",
    ),
    "ollama": (
        "http://localhost:11434/v1",
        "llama3.1",
        None,
    ),
    "openai_compatible": ("", "", None),
}
LLM_DISABLED_VALUES = frozenset({"", "none", "off", "disabled", "false"})


@dataclass(frozen=True)
class LlmSettings:
    provider: str
    model: str
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    temperature: float = 0.0
    max_tokens: int = 1000
    timeout_seconds: float = 15.0
    json_mode: bool = True


def _parse_bool(value: str | None, *, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    lowered = value.strip().casefold()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean setting: {value!r}.")


def load_llm_settings(env: Mapping[str, str] | None = None) -> LlmSettings | None:
    """Load optional final-stage LLM settings from environment variables."""
    source = os.environ if env is None else env
    provider = (source.get("NARSA_LLM_PROVIDER") or "").strip().casefold()
    if provider in LLM_DISABLED_VALUES:
        return None
    if provider not in LLM_PROVIDER_DEFAULTS:
        supported = ", ".join(sorted(LLM_PROVIDER_DEFAULTS))
        raise ValueError(f"Unsupported NARSA_LLM_PROVIDER {provider!r} (expected: {supported}).")

    default_url, default_model, key_env = LLM_PROVIDER_DEFAULTS[provider]
    base_url = (source.get("NARSA_LLM_BASE_URL") or default_url).strip().rstrip("/")
    model = (source.get("NARSA_LLM_MODEL") or default_model).strip()
    if not base_url:
        raise ValueError(f"NARSA_LLM_BASE_URL is required for provider {provider!r}.")
    if not model:
        raise ValueError(f"NARSA_LLM_MODEL is required for provider {provider!r}.")

    raw_key = source.get("NARSA_LLM_API_KEY") or (source.get(key_env) if key_env else None) or ""
    api_key = raw_key.strip() or None
    temperature = float(source.get("NARSA_LLM_TEMPERATURE") or "0.0")
    max_tokens = int(source.get("NARSA_LLM_MAX_TOKENS") or "1000")
    timeout_seconds = float(source.get("NARSA_LLM_TIMEOUT") or "15.0")
    json_mode = _parse_bool(source.get("NARSA_LLM_JSON_MODE"), default=True)
    if not 0.0 <= temperature <= 2.0:
        raise ValueError("NARSA_LLM_TEMPERATURE must be between 0.0 and 2.0.")
    if max_tokens < 1:
        raise ValueError("NARSA_LLM_MAX_TOKENS must be positive.")
    if not isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("NARSA_LLM_TIMEOUT must be positive.")

    return LlmSettings(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_seconds=timeout_seconds,
        json_mode=json_mode,
    )
