"""Phase 0 smoke tests: verify package imports, config defaults, and validation."""

from __future__ import annotations

import pytest

from wof_assistant import __version__
from wof_assistant.config import LLMProvider, load_settings


def test_package_version_is_defined() -> None:
    assert __version__ == "0.1.0"


def test_default_settings_use_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WOF_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    settings = load_settings(load_env_file=False)

    assert settings.llm_provider is LLMProvider.GEMINI
    assert settings.has_gemini_key is False
    assert settings.db_path.name == "wof_lore.db"


def test_settings_can_switch_to_local_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WOF_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("WOF_OLLAMA_MODEL", "qwen2.5:14b")

    settings = load_settings(load_env_file=False)

    assert settings.llm_provider is LLMProvider.OLLAMA
    assert settings.ollama_model == "qwen2.5:14b"


def test_invalid_provider_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WOF_LLM_PROVIDER", "unknown_dragon_model")

    with pytest.raises(ValueError, match="Unsupported WOF_LLM_PROVIDER"):
        load_settings(load_env_file=False)
