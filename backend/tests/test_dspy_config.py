"""Unit tests for DSPy LM configuration credential forwarding."""
from unittest.mock import patch

import pytest

from app.llm import dspy_config
from app.llm.config import LLMConfig


@pytest.fixture(autouse=True)
def _reset_lm_cache():
    dspy_config._lm = None
    yield
    dspy_config._lm = None


def test_base_url_without_llm_api_key_defaults_to_local(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    fake_cfg = LLMConfig(
        provider="openai-compatible",
        model="muse-glimmer-1.5-30b",
        api_key="",
        base_url="http://127.0.0.1:8000/v1",
    )
    with patch.object(dspy_config, "config", fake_cfg), patch.object(dspy_config.dspy, "LM") as mock_lm:
        dspy_config.get_dspy_lm()

    mock_lm.assert_called_once_with(
        "openai/muse-glimmer-1.5-30b",
        max_tokens=fake_cfg.max_tokens,
        temperature=fake_cfg.temperature,
        api_base="http://127.0.0.1:8000/v1",
        api_key="local",
    )


def test_explicit_llm_api_key_is_forwarded(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-explicit-test")
    fake_cfg = LLMConfig(
        provider="openai-compatible",
        model="muse-glimmer-1.5-30b",
        api_key="sk-explicit-test",
        base_url="http://127.0.0.1:8000/v1",
    )
    with patch.object(dspy_config, "config", fake_cfg), patch.object(dspy_config.dspy, "LM") as mock_lm:
        dspy_config.get_dspy_lm()

    mock_lm.assert_called_once_with(
        "openai/muse-glimmer-1.5-30b",
        max_tokens=fake_cfg.max_tokens,
        temperature=fake_cfg.temperature,
        api_base="http://127.0.0.1:8000/v1",
        api_key="sk-explicit-test",
    )


def test_hosted_provider_without_llm_api_key_leaves_api_key_unset(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    fake_cfg = LLMConfig(
        provider="anthropic",
        model="claude-3-5-sonnet",
        api_key="sk-openai-should-not-leak",
        base_url=None,
    )
    with patch.object(dspy_config, "config", fake_cfg), patch.object(dspy_config.dspy, "LM") as mock_lm:
        dspy_config.get_dspy_lm()

    mock_lm.assert_called_once_with(
        "anthropic/claude-3-5-sonnet",
        max_tokens=fake_cfg.max_tokens,
        temperature=fake_cfg.temperature,
    )
    assert "api_key" not in mock_lm.call_args.kwargs
