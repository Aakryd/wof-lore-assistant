"""Application configuration loaded from environment variables (.env).

Using a frozen dataclass keeps configuration immutable at runtime (similar to
`const` structs in C/C++) and makes it easy to pass explicit settings in tests.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from dotenv import load_dotenv

from wof_assistant.models import ConfigurationError


class LLMProvider(str, Enum):
    """Supported model backends.

    Starts with Gemini for fast iteration, while keeping local Ollama
    ready to plug in later without changing upper layers.
    """

    GEMINI = "gemini"
    OLLAMA = "ollama"


def find_project_root() -> Path:
    """Locate the project root directory (the folder containing pyproject.toml)."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return Path.cwd()


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the Wings of Fire assistant."""

    project_root: Path
    llm_provider: LLMProvider
    gemini_api_key: str | None
    gemini_model: str
    gemini_embedding_model: str
    ollama_base_url: str
    ollama_model: str
    ollama_embedding_model: str
    embedding_dimensions: int
    data_dir: Path
    db_path: Path
    log_level: str

    @property
    def has_gemini_key(self) -> bool:
        """Return True when a non-empty Gemini API key is configured."""
        return bool(self.gemini_api_key and self.gemini_api_key.strip())


def load_settings(env_file: Path | None = None, *, load_env_file: bool = True) -> Settings:
    """Load settings from environment variables (and optionally a `.env` file).

    Args:
        env_file: Optional path to a `.env` file. Defaults to `<project_root>/.env`.
        load_env_file: Set False in unit tests when testing pure `os.environ` values.
    """
    root = find_project_root()
    if load_env_file:
        target_env = env_file or (root / ".env")
        load_dotenv(dotenv_path=target_env, override=False)

    raw_provider = os.getenv("WOF_LLM_PROVIDER", LLMProvider.GEMINI.value).strip().lower()
    try:
        provider = LLMProvider(raw_provider)
    except ValueError as exc:
        valid = ", ".join(p.value for p in LLMProvider)
        raise ValueError(
            f"Unsupported WOF_LLM_PROVIDER={raw_provider!r}. Choose one of: {valid}"
        ) from exc

    raw_dims = os.getenv("WOF_EMBEDDING_DIMENSIONS", "768").strip()
    try:
        embedding_dimensions = int(raw_dims)
    except ValueError as exc:
        raise ConfigurationError(
            f"Invalid WOF_EMBEDDING_DIMENSIONS={raw_dims!r}; expected an integer between 1 and 4096."
        ) from exc
    if not (1 <= embedding_dimensions <= 4096):
        raise ConfigurationError(
            f"WOF_EMBEDDING_DIMENSIONS={embedding_dimensions} out of bounds; expected 1..4096."
        )

    data_dir_raw = Path(os.getenv("WOF_DATA_DIR", "data"))
    db_path_raw = Path(os.getenv("WOF_DB_PATH", "data/wof_lore.db"))

    data_dir = data_dir_raw if data_dir_raw.is_absolute() else root / data_dir_raw
    db_path = db_path_raw if db_path_raw.is_absolute() else root / db_path_raw

    return Settings(
        project_root=root,
        llm_provider=provider,
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        gemini_model=os.getenv("WOF_GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_embedding_model=os.getenv(
            "WOF_GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"
        ),
        ollama_base_url=os.getenv("WOF_OLLAMA_BASE_URL", "http://localhost:11434"),
        ollama_model=os.getenv("WOF_OLLAMA_MODEL", "llama3.2"),
        ollama_embedding_model=os.getenv(
            "WOF_OLLAMA_EMBEDDING_MODEL", "nomic-embed-text"
        ),
        embedding_dimensions=embedding_dimensions,
        data_dir=data_dir,
        db_path=db_path,
        log_level=os.getenv("WOF_LOG_LEVEL", "INFO").upper(),
    )
