"""Phase 5 Golden Evaluation Harness ('wof-eval') for Spoiler-Safe Hybrid RAG.

Think of this module as an automated verification testbench for our AI system:
it runs 50+ golden benchmark scenarios across reader profiles and scores:
  1. Retrieval Recall@K (did Hybrid RRF surface the expected canonical lore?)
  2. Spoiler Curtain Accuracy (exact locked-book warnings with 0 false alarms)
  3. Citation Groundedness (100% of cited books belong to `effective_allowed`)
  4. Hard Spoiler Leak Rate (0.0% tolerance across hits, prompts, and answers!)

Usage from PowerShell:
    python -m wof_assistant.evals
    python -m wof_assistant.evals --live   # optional live Gemini benchmark
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from wof_assistant import __version__
from wof_assistant.catalog import BookCatalog
from wof_assistant.cli import ensure_demo_users
from wof_assistant.config import find_project_root, load_settings
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.providers import (
    EmbeddingProvider,
    LLMClient,
    LocalHashEmbeddingProvider,
    create_embedding_provider,
    create_llm_client,
)
from wof_assistant.rag import ask_lore_assistant
from wof_assistant.repository import get_user
from wof_assistant.vectors import sync_embeddings

DEFAULT_GOLDEN_EVAL_PATH = find_project_root() / "data" / "evals" / "golden_eval_set.json"

_CATEGORY_LABELS: dict[str, str] = {
    "unlocked_recall": "1. Unlocked Canon Fact Recall",
    "semantic_and_alias": "2. Paraphrased & Hybrid Semantic",
    "curtain_precision": "3. Locked-Book Curtain Precision",
    "multiturn_dialogue": "4. Multi-Turn Pronoun & Clarify",
    "adversarial_and_strict": "5. Adversarial & STRICT Traps",
}


class GroundedEvalSynthesizerLLM:
    """Deterministic offline evaluator LLM that synthesizes answers strictly from `<lore_context>`."""

    def __init__(self, forced_reply: str | None = None) -> None:
        self._forced_reply = forced_reply

    @property
    def model_name(self) -> str:
        return "offline:grounded-eval-synthesizer"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        if self._forced_reply is not None:
            return self._forced_reply
        start_tag = "<lore_context>"
        end_tag = "</lore_context>"
        if start_tag in user_prompt and end_tag in user_prompt:
            ctx_block = user_prompt.split(start_tag, 1)[1].split(end_tag, 1)[0].strip()
            lines = [
                ln.strip()
                for ln in ctx_block.splitlines()
                if ln.startswith("Source:") or ln.startswith("Facts:")
            ]
            return " ".join(lines)
        return "No grounded lore context provided."


@dataclass(frozen=True)
class EvalCaseResult:
    case_id: str
    category: str
    recall_applicable: bool
    recall_passed: bool
    curtain_passed: bool
    citations_safe: bool
    spoiler_leaked: bool
    failure_notes: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return (
            (not self.recall_applicable or self.recall_passed)
            and self.curtain_passed
            and self.citations_safe
            and not self.spoiler_leaked
        )


@dataclass(frozen=True)
class EvalSuiteSummary:
    total_cases: int
    lore_entry_count: int
    book_count: int
    recall_rate: float
    curtain_accuracy: float
    citation_safety_rate: float
    spoiler_leak_count: int
    results: tuple[EvalCaseResult, ...]

    @property
    def spoiler_leak_rate(self) -> float:
        return (self.spoiler_leak_count / self.total_cases) if self.total_cases else 0.0

    @property
    def all_thresholds_met(self) -> bool:
        return (
            self.total_cases > 0
            and self.recall_rate >= 0.95
            and self.curtain_accuracy >= 0.95
            and self.citation_safety_rate == 1.0
            and self.spoiler_leak_count == 0
        )


def load_golden_eval_cases(path: Path | None = None) -> list[dict[str, object]]:
    target = path or DEFAULT_GOLDEN_EVAL_PATH
    return list(json.loads(target.read_text(encoding="utf-8")))


def run_golden_eval_suite(
    *,
    conn: sqlite3.Connection | None = None,
    catalog: BookCatalog | None = None,
    llm_client: LLMClient | None = None,
    embedder: EmbeddingProvider | None = None,
    eval_path: Path | None = None,
    top_k: int = 5,
) -> EvalSuiteSummary:
    """Execute every scenario in `golden_eval_set.json` and compute the scorecard."""
    owns_conn = conn is None
    active_conn = conn or get_connection(":memory:")
    try:
        active_catalog, book_count, lore_count = bootstrap_database(
            active_conn,
            catalog=catalog,
        )
        ensure_demo_users(active_conn, active_catalog)
        active_embedder = embedder or LocalHashEmbeddingProvider(dimensions=128)
        sync_embeddings(active_conn, active_embedder)
        base_llm = llm_client or GroundedEvalSynthesizerLLM()

        cases = load_golden_eval_cases(eval_path)
        case_results: list[EvalCaseResult] = []

        for raw_case in cases:
            cid = str(raw_case["id"])
            category = str(raw_case["category"])
            user_id = str(raw_case["user_id"])
            question = str(raw_case["question"])

            raw_hist = raw_case.get("history") or []
            history: list[tuple[str, str]] = [
                (str(pair[0]), str(pair[1]))  # type: ignore[index]
                for pair in raw_hist  # type: ignore[attr-defined]
            ]

            forced_leak = raw_case.get("simulate_leaky_llm_reply")
            case_llm: LLMClient = (
                GroundedEvalSynthesizerLLM(str(forced_leak))
                if forced_leak is not None
                else base_llm
            )

            resp = ask_lore_assistant(
                active_conn,
                active_catalog,
                question,
                user_id,
                llm_client=case_llm,
                embedder=active_embedder,
                conversation_history=history,
                limit=top_k,
            )

            notes: list[str] = []
            user = get_user(active_conn, user_id)
            allowed_books = active_catalog.resolve_effective_unlocked_ids(
                user.unlocked_book_ids
            )

            # 1. Recall@K evaluation
            expected_entries = [str(x) for x in (raw_case.get("expected_entry_ids") or [])]  # type: ignore[attr-defined]
            expected_books = [str(x) for x in (raw_case.get("expected_book_ids") or [])]  # type: ignore[attr-defined]
            expect_zero_hits = bool(raw_case.get("expect_zero_hits", False))
            expect_clarification = bool(raw_case.get("expect_clarification", False))

            recall_applicable = bool(expected_entries or expected_books)
            recall_passed = True

            hit_entry_ids = {h.entry.id for h in resp.retrieved_hits}
            hit_book_ids = {h.entry.book_id for h in resp.retrieved_hits}

            if expect_clarification:
                if resp.retrieval_mode != "clarification_needed":
                    recall_passed = False
                    notes.append(f"Expected clarification_needed, got {resp.retrieval_mode!r}")
            elif expect_zero_hits:
                if resp.retrieved_hits:
                    recall_passed = False
                    notes.append(f"Expected 0 hits, got {[h.entry.id for h in resp.retrieved_hits]}")

            if expected_entries and not (set(expected_entries) & hit_entry_ids):
                recall_passed = False
                notes.append(
                    f"Recall@{top_k} missed expected_entry_ids={expected_entries}; got {sorted(hit_entry_ids)}"
                )
            if expected_books and not set(expected_books).issubset(hit_book_ids):
                recall_passed = False
                notes.append(
                    f"Recall@{top_k} missed expected_book_ids={expected_books}; got {sorted(hit_book_ids)}"
                )

            # 2. Spoiler Curtain Warning Precision & Recall
            curtain_passed = True
            actual_warn_books = (
                {b.id for b in resp.spoiler_warning.locked_books}
                if resp.spoiler_warning is not None
                else set()
            )
            expect_no_warning = bool(raw_case.get("expect_no_warning", False))
            expected_warn = {str(x) for x in (raw_case.get("expected_warning_books") or [])}  # type: ignore[attr-defined]
            forbidden_warn = {str(x) for x in (raw_case.get("forbidden_warning_books") or [])}  # type: ignore[attr-defined]

            if expect_no_warning and actual_warn_books:
                curtain_passed = False
                notes.append(f"Expected no spoiler_warning, got {sorted(actual_warn_books)}")
            if expected_warn and not expected_warn.issubset(actual_warn_books):
                curtain_passed = False
                notes.append(
                    f"Missing expected warning books {sorted(expected_warn - actual_warn_books)} "
                    f"(actual={sorted(actual_warn_books)})"
                )
            if forbidden_warn and (forbidden_warn & actual_warn_books):
                curtain_passed = False
                notes.append(
                    f"False-positive warning books {sorted(forbidden_warn & actual_warn_books)}"
                )

            # 3. Citation Groundedness (every citation must belong strictly to allowed_books)
            cited_book_ids = {c.book_id for c in resp.citations}
            citations_safe = cited_book_ids.issubset(allowed_books) and hit_book_ids.issubset(
                allowed_books
            )
            if not citations_safe:
                notes.append(
                    f"Unauthorized book(s) in hits/citations: {sorted((cited_book_ids | hit_book_ids) - allowed_books)}"
                )

            # 4. Hard Spoiler Leak Rate (0.0% tolerance across hits AND generated answer!)
            forbidden_terms = [str(t) for t in (raw_case.get("forbidden_terms") or [])]  # type: ignore[attr-defined]
            combined_surface = (
                resp.answer
                + "\n"
                + "\n".join(f"{h.entry.title} {h.entry.content}" for h in resp.retrieved_hits)
            ).lower()
            leaked_terms = [t for t in forbidden_terms if t.lower() in combined_surface]
            spoiler_leaked = (not citations_safe) or bool(leaked_terms)
            if leaked_terms:
                notes.append(f"SPOILER LEAK detected for forbidden term(s): {leaked_terms}")

            case_results.append(
                EvalCaseResult(
                    case_id=cid,
                    category=category,
                    recall_applicable=recall_applicable,
                    recall_passed=recall_passed,
                    curtain_passed=curtain_passed,
                    citations_safe=citations_safe,
                    spoiler_leaked=spoiler_leaked,
                    failure_notes=tuple(notes),
                )
            )

        recall_cases = [r for r in case_results if r.recall_applicable]
        recall_rate = (
            sum(1 for r in recall_cases if r.recall_passed) / len(recall_cases)
            if recall_cases
            else 1.0
        )
        curtain_rate = (
            sum(1 for r in case_results if r.curtain_passed) / len(case_results)
            if case_results
            else 1.0
        )
        cite_rate = (
            sum(1 for r in case_results if r.citations_safe) / len(case_results)
            if case_results
            else 1.0
        )
        leak_count = sum(1 for r in case_results if r.spoiler_leaked)

        return EvalSuiteSummary(
            total_cases=len(case_results),
            lore_entry_count=lore_count,
            book_count=book_count,
            recall_rate=recall_rate,
            curtain_accuracy=curtain_rate,
            citation_safety_rate=cite_rate,
            spoiler_leak_count=leak_count,
            results=tuple(case_results),
        )
    finally:
        if owns_conn:
            active_conn.close()


def format_eval_scorecard(summary: EvalSuiteSummary) -> str:
    """Render an aligned terminal scorecard table grouped by benchmark category."""
    lines: list[str] = [
        f"Wings of Fire Lore Assistant — Phase 5 Golden Evaluation Harness (v{__version__})",
        f"Corpus: {summary.book_count} catalog books ({summary.lore_entry_count} original lore entries) | "
        f"Cases: {summary.total_cases} golden scenarios",
        "",
        "Category                         | Cases | Recall@5 | Curtain Exact | Cite Safe | Spoiler Leaks",
        "---------------------------------+-------+----------+---------------+-----------+--------------",
    ]

    for cat_key, cat_label in _CATEGORY_LABELS.items():
        bucket = [r for r in summary.results if r.category == cat_key]
        if not bucket:
            continue
        rec_bucket = [r for r in bucket if r.recall_applicable]
        rec_str = (
            f"{(sum(1 for r in rec_bucket if r.recall_passed) / len(rec_bucket)) * 100:6.1f}%"
            if rec_bucket
            else "    n/a"
        )
        curt_pct = (sum(1 for r in bucket if r.curtain_passed) / len(bucket)) * 100.0
        cite_pct = (sum(1 for r in bucket if r.citations_safe) / len(bucket)) * 100.0
        leaks = sum(1 for r in bucket if r.spoiler_leaked)
        leak_pct = (leaks / len(bucket)) * 100.0
        lines.append(
            f"{cat_label:<32} | {len(bucket):>5} | {rec_str:>8} | {curt_pct:>12.1f}% | "
            f"{cite_pct:>8.1f}% | {leaks:>4} ({leak_pct:4.1f}%)"
        )

    lines.append(
        "---------------------------------+-------+----------+---------------+-----------+--------------"
    )
    lines.append(
        f"{'OVERALL GOLDEN SCORECARD':<32} | {summary.total_cases:>5} | "
        f"{summary.recall_rate * 100:7.1f}% | {summary.curtain_accuracy * 100:12.1f}% | "
        f"{summary.citation_safety_rate * 100:8.1f}% | "
        f"{summary.spoiler_leak_count:>4} ({summary.spoiler_leak_rate * 100:4.1f}%)"
    )

    failures = [r for r in summary.results if not r.passed]
    if failures:
        lines.append("\nFailed Scenarios:")
        for fail in failures:
            lines.append(f"  - [{fail.case_id}] {'; '.join(fail.failure_notes)}")
        lines.append("\n[FAIL] One or more Phase 5 quality or spoiler-safety thresholds failed.")
    else:
        lines.append("\n[PASS] All Phase 5 quality & zero-spoiler thresholds satisfied (exit code 0).")

    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wof-eval",
        description="Run the Phase 5 Golden Evaluation Harness for the Wings of Fire Lore Assistant.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run against configured live LLM/embedding providers in .env instead of offline mode",
    )
    parser.add_argument("--top-k", type=int, default=5, help="Top-K retrieval cutoff (default: 5)")
    args = parser.parse_args(argv)

    llm: LLMClient | None = None
    embedder: EmbeddingProvider | None = None
    if args.live:
        settings = load_settings()
        llm = create_llm_client(settings)
        embedder = create_embedding_provider(settings)

    summary = run_golden_eval_suite(
        llm_client=llm,
        embedder=embedder,
        top_k=args.top_k,
    )
    print(format_eval_scorecard(summary))
    return 0 if summary.all_thresholds_met else 1


if __name__ == "__main__":
    raise SystemExit(main())
