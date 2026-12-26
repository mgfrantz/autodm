"""
LLM Configuration — provider-agnostic setup.

Configure via environment variables or edit defaults here.
Supports OpenAI, Anthropic, or any OpenAI-compatible endpoint (e.g. local models).
"""
import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMConfig:
    provider: str  # "openai", "anthropic", "openai-compatible"
    model: str
    api_key: str
    base_url: Optional[str] = None  # For OpenAI-compatible local models
    max_tokens: int = 4096
    temperature: float = 0.8  # Slightly creative for DM narration
    reasoning_effort: Optional[str] = None  # Optional effort level (e.g. "low", "medium", "high")


def _parse_positive_int(raw: Optional[str], default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


def _parse_float(raw: Optional[str], default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def load_config() -> LLMConfig:
    """Load LLM config from environment variables."""
    provider = os.getenv("LLM_PROVIDER", "openai")
    model = os.getenv("LLM_MODEL", "gpt-4o")
    api_key = os.getenv("LLM_API_KEY", os.getenv("OPENROUTER_API_KEY", os.getenv("OPENAI_API_KEY", "")))
    base_url = os.getenv("LLM_BASE_URL", None)  # e.g. http://localhost:11434/v1 for Ollama
    max_tokens = _parse_positive_int(os.getenv("LLM_MAX_TOKENS"), 4096)
    temperature = _parse_float(os.getenv("LLM_TEMPERATURE"), 0.8)
    reasoning_effort = os.getenv("LLM_REASONING_EFFORT", "").strip() or None

    return LLMConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=base_url,
        max_tokens=max_tokens,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )


# Default config
config = load_config()
