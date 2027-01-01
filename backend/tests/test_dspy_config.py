"""Unit tests for DSPy LM configuration credential forwarding."""
from unittest.mock import patch

import pytest

from app.llm import dspy_config
from app.llm.config import LLMConfig, load_config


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
    assert "extra_body" not in mock_lm.call_args.kwargs
    assert "reasoning_effort" not in mock_lm.call_args.kwargs


def test_load_config_parses_generation_settings(monkeypatch):
    monkeypatch.setenv("LLM_MAX_TOKENS", "16384")
    monkeypatch.setenv("LLM_TEMPERATURE", "0.55")
    monkeypatch.setenv("LLM_REASONING_EFFORT", " low ")
    cfg = load_config()
    assert cfg.max_tokens == 16384
    assert cfg.temperature == 0.55
    assert cfg.reasoning_effort == "low"


@pytest.mark.parametrize("raw_max,raw_temp,raw_effort", [
    (None, None, None),
    ("", "  ", "   "),
    ("abc", "not-a-float", ""),
    ("-5", "0.2", "medium"),
    ("0", "1.0", None),
])
def test_load_config_defaults_on_invalid_or_blank(monkeypatch, raw_max, raw_temp, raw_effort):
    for key, val in [
        ("LLM_MAX_TOKENS", raw_max),
        ("LLM_TEMPERATURE", raw_temp),
        ("LLM_REASONING_EFFORT", raw_effort),
    ]:
        if val is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, val)

    cfg = load_config()
    assert cfg.max_tokens == 4096
    assert cfg.temperature == (float(raw_temp) if raw_temp in ("0.2", "1.0") else 0.8)
    assert cfg.reasoning_effort == (raw_effort.strip() or None if raw_effort is not None else None)


def test_reasoning_effort_uses_extra_body_for_base_url(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    fake_cfg = LLMConfig(
        provider="openai-compatible",
        model="muse-glimmer-1.5-30b",
        api_key="",
        base_url="http://127.0.0.1:8000/v1",
        max_tokens=16384,
        reasoning_effort="low",
    )
    with patch.object(dspy_config, "config", fake_cfg), patch.object(dspy_config.dspy, "LM") as mock_lm:
        dspy_config.get_dspy_lm()

    kwargs = mock_lm.call_args.kwargs
    assert kwargs["max_tokens"] == 16384
    assert kwargs["extra_body"] == {"reasoning_effort": "low"}
    assert "reasoning_effort" not in kwargs


def test_reasoning_effort_top_level_for_hosted_provider(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    fake_cfg = LLMConfig(
        provider="openai",
        model="o3-mini",
        api_key="",
        base_url=None,
        reasoning_effort="low",
    )
    with patch.object(dspy_config, "config", fake_cfg), patch.object(dspy_config.dspy, "LM") as mock_lm:
        dspy_config.get_dspy_lm()

    kwargs = mock_lm.call_args.kwargs
    assert kwargs["reasoning_effort"] == "low"
    assert "extra_body" not in kwargs
