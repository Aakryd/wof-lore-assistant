"""Phase 3 tests: FastAPI REST endpoints, SSE streaming, persistence, and spoiler guards."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from wof_assistant.api.app import create_app
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.models import LLMServiceError
from wof_assistant.providers import LocalHashEmbeddingProvider


class RecordingStreamingMockLLM:
    """Mock LLM supporting both synchronous and token-streamed generation."""

    def __init__(
        self,
        chunks: tuple[str, ...] = (
            "Grounded ",
            "dragon answer ",
            "[The Dragonet Prophecy, Ch. 1-5].",
        ),
    ) -> None:
        self.chunks = chunks
        self.calls: list[tuple[str, str]] = []

    @property
    def model_name(self) -> str:
        return "mock:streaming"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        self.calls.append((system_prompt, user_prompt))
        return "".join(self.chunks)

    def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> Iterator[str]:
        self.calls.append((system_prompt, user_prompt))
        yield from self.chunks


@pytest.fixture()
def api_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, RecordingStreamingMockLLM]]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    llm = RecordingStreamingMockLLM()
    embedder = LocalHashEmbeddingProvider(dimensions=128)
    app = create_app(
        settings,
        conn=conn,
        llm_client=llm,
        embedder=embedder,
    )
    with TestClient(app) as client:
        yield client, llm
    conn.close()


def test_health_and_openapi_docs(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, _ = api_env
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["ai_ready"] is True
    assert body["book_count"] == 34
    assert body["lore_entry_count"] == 23

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/chat" in paths
    assert "/chat/stream" in paths
    assert "/users" in paths


def test_books_and_presets_endpoints(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, _ = api_env
    all_books = client.get("/books")
    assert all_books.status_code == 200
    assert len(all_books.json()) == 34

    arc4 = client.get("/books", params={"series_group": "arc_4"})
    assert arc4.status_code == 200
    assert [b["id"] for b in arc4.json()] == ["main_16"]

    b16 = client.get("/books/main_16")
    assert b16.status_code == 200
    assert b16.json()["title"] == "The Hybrid Prince"

    assert client.get("/books/missing_book").status_code == 404

    presets = client.get("/presets")
    assert presets.status_code == 200
    by_key = {p["key"]: p for p in presets.json()}
    assert by_key["main_arcs_all"]["book_count"] == 16


def test_user_profile_crud_and_preset_deletion_403(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, _ = api_env

    initial = client.get("/users")
    assert initial.status_code == 200
    assert len(initial.json()) == 6
    assert all(u["is_preset"] is True for u in initial.json())

    # Create custom profile from preset + individual book tweak
    created = client.post(
        "/users",
        json={
            "display_name": "Skyfire Custom",
            "preset_key": "main_arcs_all",
            "add_book_ids": ["legends_darkstalker"],
        },
    )
    assert created.status_code == 201
    user_data = created.json()
    custom_id = user_data["id"]
    assert user_data["is_preset"] is False
    assert user_data["unlocked_count"] == 17
    assert user_data["description"] == "Main Arcs 1-4 + 1 Legend"

    # Update profile removing Darkstalker -> auto-summary refreshes
    updated = client.put(
        f"/users/{custom_id}",
        json={"remove_book_ids": ["legends_darkstalker"]},
    )
    assert updated.status_code == 200
    assert updated.json()["unlocked_count"] == 16
    assert updated.json()["description"] == "Main Arcs 1-4"

    # Invalid book ID returns 422 on explicit_ids, add_book_ids, AND remove_book_ids
    bad = client.post(
        "/users",
        json={"display_name": "Bad Books", "unlocked_book_ids": ["not_a_real_book"]},
    )
    assert bad.status_code == 422

    bad_remove = client.put(
        f"/users/{custom_id}",
        json={"remove_book_ids": ["totally_fake_book_999"]},
    )
    assert bad_remove.status_code == 422

    contradictory = client.put(
        f"/users/{custom_id}",
        json={"add_book_ids": ["main_05"], "remove_book_ids": ["main_05"]},
    )
    assert contradictory.status_code == 422

    # Deleting a built-in preset profile is strictly forbidden (403)
    forbidden = client.delete("/users/reader_book1")
    assert forbidden.status_code == 403

    # Deleting custom profile succeeds (204), and subsequent GET returns 404
    deleted = client.delete(f"/users/{custom_id}")
    assert deleted.status_code == 204
    assert client.get(f"/users/{custom_id}").status_code == 404


def test_chat_multi_turn_persistence_and_one_time_override_history_isolation(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, llm = api_env

    # Turn 1: Safe Book 1 query about Sunny
    llm.chunks = ("Sunny is small and golden [The Dragonet Prophecy, Ch. 1-5].",)
    t1 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "question": "Tell me about Sunny's background",
        },
    )
    assert t1.status_code == 200
    t1_data = t1.json()
    conv_id = t1_data["conversation_id"]
    assert t1_data["used_spoiler_override"] is False
    assert t1_data["spoiler_warning"] is not None
    locked_ids = [b["id"] for b in t1_data["spoiler_warning"]["locked_books"]]
    assert "main_05" in locked_ids
    assert "Stonemover" not in llm.calls[-1][1]

    # Turn 2: Explicit one-time spoiler override for Book 5 in the SAME conversation
    llm.chunks = ("Sunny's parents are Thorn and Stonemover [The Brightest Night, Ch. 10-28].",)
    t2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "question": "Who are Sunny's parents?",
            "conversation_id": conv_id,
            "override_book_ids": ["main_05"],
        },
    )
    assert t2.status_code == 200
    t2_data = t2.json()
    assert t2_data["used_spoiler_override"] is True
    assert t2_data["overridden_book_ids"] == ["main_05"]
    assert "Stonemover" in llm.calls[-1][1]

    # Turn 3: Normal spoiler-safe follow-up in the SAME conversation!
    # Turn 2's one-time spoiler answer MUST NOT bleed into Turn 3's prompt history!
    llm.chunks = ("As of Book 1, Sunny lacks a venomous tail [The Dragonet Prophecy, Ch. 1-5].",)
    t3 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "question": "Summarize what I safely know about Sunny",
            "conversation_id": conv_id,
        },
    )
    assert t3.status_code == 200
    _, turn3_user_prompt = llm.calls[-1]
    assert "Sunny is small and golden" in turn3_user_prompt  # Turn 1 safe history kept
    assert "Stonemover" not in turn3_user_prompt  # Turn 2 spoiler excluded!

    # Verify full persisted conversation history (6 messages = 3 turns)
    detail = client.get(
        f"/conversations/{conv_id}",
        params={"user_id": "reader_book1"},
    )
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert len(msgs) == 6
    assert msgs[3]["used_spoiler_override"] is True


def test_chat_short_circuit_strict_403_and_conversation_ownership(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, llm = api_env
    before_calls = len(llm.calls)

    # Fully locked topic short-circuits without calling the LLM
    locked_res = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Who are the HiveWings on Pantala?"},
    )
    assert locked_res.status_code == 200
    assert locked_res.json()["llm_called"] is False
    assert len(llm.calls) == before_calls
    conv_id = locked_res.json()["conversation_id"]

    # Another profile cannot hijack reader_book1's conversation_id (403)
    hijack = client.post(
        "/chat",
        json={
            "user_id": "reader_all",
            "question": "Tell me about Clay",
            "conversation_id": conv_id,
        },
    )
    assert hijack.status_code == 403

    # STRICT mode rejects spoiler overrides on both /chat and /chat/stream (403)
    strict_chat = client.post(
        "/chat",
        json={
            "user_id": "reader_arc1_strict",
            "question": "Tell me about Darkstalker",
            "allow_spoilers": True,
        },
    )
    assert strict_chat.status_code == 403

    strict_stream = client.post(
        "/chat/stream",
        json={
            "user_id": "reader_arc1_strict",
            "question": "Tell me about Darkstalker",
            "allow_spoilers": True,
        },
    )
    assert strict_stream.status_code == 403

    # Deleting conversation cascades cleanly for its owning profile
    assert (
        client.delete(
            f"/conversations/{conv_id}",
            params={"user_id": "reader_book1"},
        ).status_code
        == 204
    )
    assert (
        client.get(
            f"/conversations/{conv_id}",
            params={"user_id": "reader_book1"},
        ).status_code
        == 404
    )


def test_chat_sse_streaming_endpoint(
    api_env: tuple[TestClient, RecordingStreamingMockLLM],
) -> None:
    client, llm = api_env
    llm.chunks = ("Clay ", "is fireproof ", "[The Dragonet Prophecy, Ch. 1-24].")

    deltas: list[str] = []
    complete_payload: dict[str, object] | None = None

    with client.stream(
        "POST",
        "/chat/stream",
        json={"user_id": "reader_book1", "question": "Why is Clay fireproof?"},
    ) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        current_event = ""
        for line in resp.iter_lines():
            if line.startswith("event: "):
                current_event = line[len("event: ") :].strip()
            elif line.startswith("data: "):
                raw_data = line[len("data: ") :]
                if current_event == "delta":
                    deltas.append(json.loads(raw_data)["text"])
                elif current_event == "complete":
                    complete_payload = json.loads(raw_data)

    assert deltas == ["Clay ", "is fireproof ", "[The Dragonet Prophecy, Ch. 1-24]."]
    assert complete_payload is not None
    assert complete_payload["answer"] == "Clay is fireproof [The Dragonet Prophecy, Ch. 1-24]."
    conv_id = str(complete_payload["conversation_id"])

    # Streamed exchange is persisted in SQLite
    saved = client.get(
        f"/conversations/{conv_id}",
        params={"user_id": "reader_book1"},
    )
    assert saved.status_code == 200
    assert len(saved.json()["messages"]) == 2


def test_api_boots_cleanly_and_degrades_gracefully_without_gemini_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WOF_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)

    app = create_app(settings, conn=conn)
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["ai_ready"] is False
        assert "GEMINI_API_KEY" in (health.json()["provider_warning"] or "")

        chat = client.post(
            "/chat",
            json={"user_id": "reader_book1", "question": "Tell me about Clay"},
        )
        assert chat.status_code == 200
        body = chat.json()
        assert body["llm_called"] is False
        assert body["degraded_error"] is not None
        assert "bloodred egg" in body["answer"]
    conn.close()


def test_api_chat_gracefully_degrades_on_503_outage(
    monkeypatch: pytest.MonkeyPatch,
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
            raise LLMServiceError("Gemini overloaded (HTTP 503)", status_code=503)

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    app = create_app(
        settings,
        conn=conn,
        llm_client=Failing503LLM(),
        embedder=LocalHashEmbeddingProvider(dimensions=128),
    )
    with TestClient(app) as client:
        res = client.post(
            "/chat",
            json={
                "user_id": "reader_main_arcs_only",
                "question": "What caused Turtle to have a fight with his sister?",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["llm_called"] is False
        assert "HTTP 503" in (body["degraded_error"] or "")
        assert "Anemone" in body["answer"]
    conn.close()
