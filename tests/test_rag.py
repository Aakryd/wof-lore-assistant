"""Phase 2 tests: Spoiler-Safe RAG orchestrator, grounded prompts, citations, and factories."""

from __future__ import annotations

import sqlite3

import pytest

from wof_assistant.catalog import BookCatalog
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import ConfigurationError, LLMServiceError
from wof_assistant.providers import (
    LocalHashEmbeddingProvider,
    OllamaEmbeddingProvider,
    OllamaLLMClient,
    create_embedding_provider,
    create_llm_client,
)
from wof_assistant.rag import ask_lore_assistant
from wof_assistant.repository import create_user, get_user
from wof_assistant.vectors import sync_embeddings


class RecordingMockLLM:
    """Captures exact prompts passed to the LLM so tests can assert zero spoiler leakage."""

    def __init__(self, reply: str = "Grounded canon answer [The Dragonet Prophecy, Ch. 1-5].") -> None:
        self.reply = reply
        self.calls: list[tuple[str, str, float]] = []

    @property
    def model_name(self) -> str:
        return "mock:recording"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        self.calls.append((system_prompt, user_prompt, temperature))
        return self.reply


@pytest.fixture()
def seeded_db() -> tuple[sqlite3.Connection, BookCatalog, LocalHashEmbeddingProvider]:
    conn = get_connection(":memory:")
    catalog, _, _ = bootstrap_database(conn)
    embedder = LocalHashEmbeddingProvider(dimensions=128)
    sync_embeddings(conn, embedder)
    yield conn, catalog, embedder
    conn.close()


def test_rag_prompt_excludes_locked_book_facts_and_emits_spoiler_warning(
    seeded_db: tuple[sqlite3.Connection, BookCatalog, LocalHashEmbeddingProvider],
) -> None:
    conn, catalog, embedder = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])
    llm = RecordingMockLLM()

    response = ask_lore_assistant(
        conn,
        catalog,
        "Tell me about Sunny's background",
        "u_book1",
        llm_client=llm,
        embedder=embedder,
    )

    assert response.llm_called is True
    assert len(llm.calls) == 1
    system_prompt, user_prompt, _ = llm.calls[0]

    # Critical Spoiler Shield invariant: Book 5 facts NEVER enter the LLM prompt!
    assert "STRICT SPOILER SHIELD" in system_prompt
    assert "Stonemover" not in user_prompt
    assert "Queen Thorn" not in user_prompt
    assert "The Dragonet Prophecy" in user_prompt

    assert all(c.book_id == "main_01" and c.is_spoiler is False for c in response.citations)
    assert response.spoiler_warning is not None
    assert "main_05" in [b.id for b in response.spoiler_warning.locked_books]


def test_rag_short_circuits_without_calling_llm_on_fully_locked_topic(
    seeded_db: tuple[sqlite3.Connection, BookCatalog, LocalHashEmbeddingProvider],
) -> None:
    conn, catalog, embedder = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])
    llm = RecordingMockLLM()

    response = ask_lore_assistant(
        conn,
        catalog,
        "Who are the HiveWings on Pantala?",
        "u_book1",
        llm_client=llm,
        embedder=embedder,
    )

    # Zero LLM calls when nothing in unlocked books matches -> zero pretraining leak!
    assert response.llm_called is False
    assert len(llm.calls) == 0
    assert response.citations == ()
    assert response.spoiler_warning is not None
    assert "The Lost Continent" in response.answer
    assert "main_11" in [b.id for b in response.spoiler_warning.locked_books]


def test_rag_one_time_spoiler_override_includes_spoiler_badge_without_mutating_profile(
    seeded_db: tuple[sqlite3.Connection, BookCatalog, LocalHashEmbeddingProvider],
) -> None:
    conn, catalog, embedder = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])
    llm = RecordingMockLLM(
        reply="Sunny is a SandWing-NightWing hybrid, daughter of Thorn and Stonemover [The Brightest Night, Ch. 10-28]."
    )

    revealed = ask_lore_assistant(
        conn,
        catalog,
        "Who are Sunny's parents?",
        "u_book1",
        llm_client=llm,
        embedder=embedder,
        override_book_ids=["main_05"],
    )

    assert revealed.llm_called is True
    assert revealed.used_spoiler_override is True
    assert revealed.overridden_book_ids == ("main_05",)

    system_prompt, user_prompt, _ = llm.calls[0]
    assert "ONE-TIME SPOILER REVEAL" in system_prompt
    assert "[SPOILER]" in user_prompt
    assert "Stonemover" in user_prompt

    book5_citations = [c for c in revealed.citations if c.book_id == "main_05"]
    assert len(book5_citations) >= 1
    assert all(c.is_spoiler is True for c in book5_citations)

    # Saved reading progress must remain untouched
    assert get_user(conn, "u_book1").unlocked_book_ids == frozenset({"main_01"})


def test_rag_gracefully_degrades_to_retrieved_passages_on_503_outage(
    seeded_db: tuple[sqlite3.Connection, BookCatalog, LocalHashEmbeddingProvider],
) -> None:
    class Failing503LLM:
        @property
        def model_name(self) -> str:
            return "mock:503"

        def generate(
            self,
            system_prompt: str,
            user_prompt: str,
            *,
            temperature: float = 0.2,
        ) -> str:
            raise LLMServiceError(
                "Gemini model temporarily unavailable (HTTP 503): high demand",
                status_code=503,
            )

    conn, catalog, embedder = seeded_db
    create_user(
        conn,
        catalog,
        "u_main",
        "Main Arcs 1-4",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all"),
    )

    response = ask_lore_assistant(
        conn,
        catalog,
        "What caused Turtle to have a fight with his sister?",
        "u_main",
        llm_client=Failing503LLM(),
        embedder=embedder,
    )

    assert response.llm_called is False
    assert response.degraded_error is not None
    assert "HTTP 503" in response.degraded_error
    assert "Talons of Power" in response.answer
    assert "Anemone" in response.answer
    assert len(response.citations) >= 1
    assert response.spoiler_warning is None


def test_provider_factories_validate_gemini_key_and_support_ollama(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WOF_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    gemini_settings = load_settings(load_env_file=False)

    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        create_llm_client(gemini_settings)
    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        create_embedding_provider(gemini_settings)

    monkeypatch.setenv("WOF_LLM_PROVIDER", "ollama")
    ollama_settings = load_settings(load_env_file=False)
    assert isinstance(create_llm_client(ollama_settings), OllamaLLMClient)
    assert isinstance(create_embedding_provider(ollama_settings), OllamaEmbeddingProvider)
