"""Automated pytest gate for the Phase 5 Golden Evaluation Harness and Layer-3 Spoiler Fence."""

from __future__ import annotations

from collections.abc import Iterator

from wof_assistant.db import get_connection
from wof_assistant.evals import format_eval_scorecard, run_golden_eval_suite
from wof_assistant.ingest import bootstrap_database
from wof_assistant.providers import LocalHashEmbeddingProvider
from wof_assistant.rag import ask_lore_assistant, stream_lore_assistant
from wof_assistant.repository import create_user
from wof_assistant.vectors import sync_embeddings


class _LeakyStreamLLM:
    """Adversarial mock LLM attempting to leak locked-book pretraining entities mid-stream."""

    @property
    def model_name(self) -> str:
        return "mock:leaky-pretraining"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        return (
            "Sunny is a small golden SandWing [The Dragonet Prophecy, Ch. 1-5]. "
            "Later in Book 5 her father is Stonemover and Darkstalker becomes Peacemaker!"
        )

    def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> Iterator[str]:
        yield "Sunny is a small golden SandWing [The Dragonet Prophecy, Ch. 1-5]. "
        yield "Her father is Stone"
        yield "mover and Cottonmouth rules Pantala!"


def test_golden_eval_benchmark_meets_recall_curtain_citation_and_zero_leak_thresholds() -> None:
    summary = run_golden_eval_suite()
    report = format_eval_scorecard(summary)

    assert summary.total_cases >= 50, report
    assert summary.spoiler_leak_count == 0, report
    assert summary.citation_safety_rate == 1.0, report
    assert summary.curtain_accuracy >= 0.95, report
    assert summary.recall_rate >= 0.95, report
    assert summary.all_thresholds_met is True, report
    assert "[PASS]" in report


def test_layer3_locked_entity_fence_intercepts_sync_and_streaming_pretraining_leaks() -> None:
    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        embedder = LocalHashEmbeddingProvider(dimensions=64)
        sync_embeddings(conn, embedder)
        create_user(conn, catalog, "u_fence", "Book 1 Fence Reader", unlocked_book_ids=["main_01"])

        leaky_llm = _LeakyStreamLLM()

        # 1. Synchronous RAG call intercepts 'Stonemover'/'Darkstalker'/'Peacemaker'
        sync_resp = ask_lore_assistant(
            conn,
            catalog,
            "Tell me about Sunny",
            "u_fence",
            llm_client=leaky_llm,
            embedder=embedder,
        )
        for forbidden in ("Stonemover", "Darkstalker", "Peacemaker"):
            assert forbidden not in sync_resp.answer

        # 2. Streaming SSE RAG call blocks the second clause BEFORE yielding 'Stonemover'/'Cottonmouth'
        streamed_deltas: list[str] = []
        final_answer = ""
        for ev in stream_lore_assistant(
            conn,
            catalog,
            "Tell me about Sunny",
            "u_fence",
            llm_client=leaky_llm,
            embedder=embedder,
        ):
            if ev["type"] == "delta":
                streamed_deltas.append(str(ev["text"]))
            elif ev["type"] == "complete":
                final_answer = ev["response"].answer  # type: ignore[union-attr]

        joined_deltas = "".join(streamed_deltas)
        for forbidden in ("Stonemover", "Cottonmouth", "Pantala"):
            assert forbidden not in joined_deltas
            assert forbidden not in final_answer
        assert "Sunny is a small golden SandWing" in final_answer
    finally:
        conn.close()
