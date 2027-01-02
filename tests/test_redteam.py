"""Regression tests for all 10 Phase 3 Red-Team & Spoiler Security Audit findings.

Covers:
- S-1: Built-in `[preset]` profile immutability (`403` / `PresetProfileError`) & startup self-healing
- S-2: Profile downgrade history leak prevention (RAG prompt exclusion + transcript redaction)
- S-3: Per-profile private conversation threads (`user_id` required + `403` cross-profile block)
- S-4: Disambiguating common English words ("hope", "sky", "blue", "leaf", "freedom") from character tags
- S-5: Phrase-exact locked-book peeking for multi-word royal anchors ("Queen Scarlet", "Prince Mulberry")
- C-1: Wi-Fi / DNS / socket drop wrapping into `LLMServiceError` with local-passage fallback
- C-2: Rejecting URL-breaking slash / traversal `user_id` values (`422`)
- C-3: Rejecting whitespace-only / NUL-byte `display_name` and `question` payloads (`422`)
- C-4: Zero `0`-message ghost conversations when an SSE `/chat/stream` client disconnects early
- C-5: Non-positive `limit <= 0` bounds in `search_lore` / `hybrid_search_lore` and CLI uppercase `'Y'`
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import pytest
from fastapi.testclient import TestClient

from wof_assistant.api.app import create_app
from wof_assistant.cli import _cli_retrieve_lore, _edit_profile_wizard, ensure_demo_users, format_search_result
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.hybrid_search import hybrid_search_lore
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import ConfigurationError, LLMServiceError, PresetProfileError
from wof_assistant.providers import (
    GeminiEmbeddingProvider,
    GeminiLLMClient,
    LocalHashEmbeddingProvider,
    OllamaEmbeddingProvider,
    OllamaLLMClient,
)
from wof_assistant.repository import count_lore_entries, get_user, update_user_progress
from wof_assistant.search import extract_entity_anchors, search_lore
from wof_assistant.sync import find_forbidden_staged_files
from wof_assistant.vectors import sync_embeddings


class RecordingMockLLM:
    def __init__(
        self,
        chunks: tuple[str, ...] = (
            "Grounded answer ",
            "[The Dragonet Prophecy, Ch. 1-5].",
        ),
    ) -> None:
        self.chunks = chunks
        self.calls: list[tuple[str, str]] = []

    @property
    def model_name(self) -> str:
        return "mock:redteam"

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
def redteam_env(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, RecordingMockLLM]]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    llm = RecordingMockLLM()
    embedder = LocalHashEmbeddingProvider(dimensions=128)
    app = create_app(settings, conn=conn, llm_client=llm, embedder=embedder)
    with TestClient(app) as client:
        yield client, llm
    conn.close()


def test_s1_preset_profiles_are_immutable_and_self_heal_on_startup(
    redteam_env: tuple[TestClient, RecordingMockLLM],
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, _ = redteam_env

    # 1. API PUT against any built-in preset returns 403 Forbidden
    attempt = client.put("/users/reader_book1", json={"preset_key": "all_books"})
    assert attempt.status_code == 403
    assert client.get("/users/reader_book1").json()["unlocked_count"] == 1

    # 2. Direct repository update_user_progress raises PresetProfileError
    ctx = client.app.state.wof  # type: ignore[union-attr]
    with pytest.raises(PresetProfileError, match="cannot be modified"):
        update_user_progress(
            ctx.conn,
            ctx.catalog,
            "reader_book1",
            unlocked_book_ids=["main_01", "main_10"],
        )

    # 3. CLI /edit refuses to mutate preset profiles without prompting
    preset_profile = get_user(ctx.conn, "reader_book1")
    returned = _edit_profile_wizard(ctx.conn, ctx.catalog, preset_profile)
    assert returned.unlocked_book_ids == frozenset({"main_01"})
    assert "cannot be modified" in capsys.readouterr().out

    # 4. Even if SQLite was tampered with out-of-band, ensure_demo_users self-heals on boot
    with ctx.conn:
        ctx.conn.execute(
            "INSERT INTO user_unlocked_books (user_id, book_id) VALUES ('reader_book1', 'main_10')"
        )
    assert "main_10" in get_user(ctx.conn, "reader_book1").unlocked_book_ids

    ensure_demo_users(ctx.conn, ctx.catalog)
    healed = get_user(ctx.conn, "reader_book1")
    assert healed.unlocked_book_ids == frozenset({"main_01"})


def test_s2_profile_downgrade_excludes_relocked_books_from_prompt_and_redacts_transcript(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env

    # Create a custom profile starting at Arcs 1-2 (Books 1-10 unlocked)
    created = client.post(
        "/users",
        json={"display_name": "Downgrade Tester", "preset_key": "arc_1_2"},
    )
    assert created.status_code == 201
    uid = created.json()["id"]

    # Turn 1 (Book 10 unlocked, NOT an override): ask about Darkstalker's Book 10 defeat
    llm.chunks = (
        "Kinkajou enchants a strawberry that turns Darkstalker into Peacemaker "
        "[Darkness of Dragons, Ch. 1-29].",
    )
    t1 = client.post(
        "/chat",
        json={"user_id": uid, "question": "How is Darkstalker defeated in Book 10?"},
    )
    assert t1.status_code == 200
    assert t1.json()["used_spoiler_override"] is False
    conv_id = t1.json()["conversation_id"]

    # Reader downgrades their profile down to Book 1 only!
    downgraded = client.put(f"/users/{uid}", json={"preset_key": "book_1"})
    assert downgraded.status_code == 200
    assert downgraded.json()["unlocked_count"] == 1

    # Turn 2 in the SAME conversation: prior Book 10 answer MUST NOT enter LLM history!
    llm.chunks = ("Clay is the MudWing dragonet [The Dragonet Prophecy, Ch. 1-24].",)
    t2 = client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": conv_id,
            "question": "Tell me about Clay in Book 1",
        },
    )
    assert t2.status_code == 200
    _, turn2_prompt = llm.calls[-1]
    assert "Peacemaker" not in turn2_prompt
    assert "strawberry" not in turn2_prompt

    # Viewing the own thread after downgrade dynamically redacts the now-locked Book 10 reply
    transcript = client.get(f"/conversations/{conv_id}", params={"user_id": uid})
    assert transcript.status_code == 200
    msgs = transcript.json()["messages"]
    assert msgs[1]["contains_locked_spoilers"] is True
    assert msgs[1]["is_redacted"] is True
    assert "Peacemaker" not in msgs[1]["content"]

    # Explicit opt-in include_spoilers=true reveals it in WARN_AND_CONFIRM mode...
    opted_in = client.get(
        f"/conversations/{conv_id}",
        params={"user_id": uid, "include_spoilers": True},
    )
    assert opted_in.status_code == 200
    assert "Peacemaker" in opted_in.json()["messages"][1]["content"]

    # ...unless the profile switches to STRICT spoiler mode, which forbids reveals (403)!
    client.put(f"/users/{uid}", json={"spoiler_mode": "strict"})
    strict_attempt = client.get(
        f"/conversations/{conv_id}",
        params={"user_id": uid, "include_spoilers": True},
    )
    assert strict_attempt.status_code == 403


def test_s3_per_profile_conversation_isolation_prevents_cross_user_idor(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env

    # All-books reader starts a thread with a major spoiler right in the question/title
    llm.chunks = ("Darkstalker becomes Peacemaker [Darkness of Dragons, Ch. 1-29].",)
    res_all = client.post(
        "/chat",
        json={
            "user_id": "reader_all",
            "question": "Why did Kinkajou turn Darkstalker into Peacemaker?",
        },
    )
    assert res_all.status_code == 200
    all_conv_id = res_all.json()["conversation_id"]

    # Omitting user_id on /conversations is rejected (422)
    assert client.get("/conversations").status_code == 422
    assert client.get(f"/conversations/{all_conv_id}").status_code == 422
    assert client.delete(f"/conversations/{all_conv_id}").status_code == 422

    # Book 1 reader sees ONLY their own empty thread list—never reader_all's spoiler title
    b1_list = client.get("/conversations", params={"user_id": "reader_book1"})
    assert b1_list.status_code == 200
    assert b1_list.json() == []

    # Book 1 reader cannot read or delete reader_all's thread (403 Forbidden)
    assert (
        client.get(
            f"/conversations/{all_conv_id}",
            params={"user_id": "reader_book1"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/conversations/{all_conv_id}",
            params={"user_id": "reader_book1"},
        ).status_code
        == 403
    )

    # Owning profile can read and delete its own thread cleanly
    owner_view = client.get(
        f"/conversations/{all_conv_id}",
        params={"user_id": "reader_all"},
    )
    assert owner_view.status_code == 200
    assert (
        client.delete(
            f"/conversations/{all_conv_id}",
            params={"user_id": "reader_all"},
        ).status_code
        == 204
    )


def test_s4_common_english_words_do_not_hijack_queries_as_locked_character_anchors() -> None:
    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        # Ordinary lowercase English "hope", "sky", "blue", "leaf", "freedom" must NOT anchor
        assert extract_entity_anchors(conn, "What gives the dragonets hope under the mountain?") == ()
        assert extract_entity_anchors(conn, "Does Clay have hope under the mountain?") == ("clay",)
        assert extract_entity_anchors(conn, "Blue sky above the mountain") == ()
        assert extract_entity_anchors(conn, "They fight for their freedom") == ()

        # Verify Book 1 search works normally with zero false Book 10 spoiler warning
        res = search_lore(
            conn,
            catalog,
            "What gives the dragonets hope under the mountain?",
            "reader_book1",
        )
        assert len(res.hits) >= 1
        assert all(h.entry.book_id == "main_01" for h in res.hits)
        assert res.spoiler_warning is None

        # Genuine character queries (capitalized mid-sentence OR explicit character phrasing) DO anchor
        assert "hope" in extract_entity_anchors(conn, "Who is Hope?")
        assert "sky" in extract_entity_anchors(conn, "How did Wren meet Sky?")
        assert "blue" in extract_entity_anchors(conn, "who is blue")
        assert "leaf" in extract_entity_anchors(conn, "Tell me about Leaf")
    finally:
        conn.close()


def test_s5_multi_word_royal_anchors_peek_only_matching_character_books() -> None:
    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        # Asking about Queen Scarlet as Book 1 reader must ONLY flag Scarlet's locked books,
        # NOT books mentioning unrelated queens (Coral, Glory, Wasp, Sequoia, Snowfall)!
        scarlet_res = search_lore(
            conn,
            catalog,
            "Does Queen Scarlet survive past Book 1?",
            "reader_book1",
        )
        assert scarlet_res.spoiler_warning is not None
        scarlet_locked = set(b.id for b in scarlet_res.spoiler_warning.locked_books)
        assert {"main_07", "main_08"}.issubset(scarlet_locked)
        assert scarlet_locked.isdisjoint(
            {"main_03", "main_04", "main_09", "main_11", "main_12", "main_13", "main_14", "guide_dragon_world"}
        )

        # Asking about Prince Mulberry must ONLY flag Book 16, NOT Prince Winter or Prince Arctic!
        mulberry_res = search_lore(
            conn,
            catalog,
            "Who is Prince Mulberry?",
            "reader_book1",
        )
        assert mulberry_res.spoiler_warning is not None
        mulberry_locked = [b.id for b in mulberry_res.spoiler_warning.locked_books]
        assert mulberry_locked == ["main_16"]
    finally:
        conn.close()


def test_c1_wifi_and_transport_errors_wrap_in_llm_service_error_and_degrade_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Verify Gemini SDK wrappers catch non-APIError network/transport drops
    embed_provider = GeminiEmbeddingProvider.__new__(GeminiEmbeddingProvider)
    llm_client = GeminiLLMClient.__new__(GeminiLLMClient)

    class DisconnectedModels:
        def embed_content(self, **kwargs: object) -> object:
            raise ConnectionError("Wi-Fi disconnected / DNS resolution failed")

        def generate_content(self, **kwargs: object) -> object:
            raise TimeoutError("Socket timed out waiting for Gemini")

        def generate_content_stream(self, **kwargs: object) -> Iterator[object]:
            raise OSError("Network is unreachable")

    class DisconnectedClient:
        models = DisconnectedModels()

    embed_provider._client = DisconnectedClient()  # type: ignore[assignment]
    embed_provider._model = "gemini-embedding-001"
    embed_provider._dimensions = 768

    llm_client._client = DisconnectedClient()  # type: ignore[assignment]
    llm_client._model = "gemini-3.5-flash-lite"

    with pytest.raises(LLMServiceError, match="ConnectionError"):
        embed_provider.embed_query("Tell me about Clay")
    with pytest.raises(LLMServiceError, match="TimeoutError"):
        llm_client.generate("sys", "usr")
    with pytest.raises(LLMServiceError, match="OSError"):
        list(llm_client.generate_stream("sys", "usr"))

    # 2. Verify full FastAPI /chat gracefully falls back to local SQLite lore during total Wi-Fi loss
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    # Seed DB first with local embeddings, then inject the disconnected Gemini clients!
    app = create_app(
        settings,
        conn=conn,
        llm_client=RecordingMockLLM(),
        embedder=LocalHashEmbeddingProvider(dimensions=128),
    )
    app.state.wof.embedder = embed_provider
    app.state.wof.llm_client = llm_client

    with TestClient(app) as client:
        res = client.post(
            "/chat",
            json={"user_id": "reader_book1", "question": "Why is Clay fireproof?"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["retrieval_mode"] == "keyword_fallback"
        assert body["llm_called"] is False
        assert "TimeoutError" in (body["degraded_error"] or "")
        assert "bloodred egg" in body["answer"]
    conn.close()


def test_c2_and_c3_reject_invalid_user_ids_and_blank_strings(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, _ = redteam_env

    for bad_id in ("zombie/dragon/id", "../admin", "space in id", "   "):
        res = client.post(
            "/users",
            json={"display_name": "Valid Dragon", "user_id": bad_id},
        )
        assert res.status_code == 422, f"Expected 422 for user_id={bad_id!r}"

    for bad_name in ("", "     ", "\x00   \t\n"):
        res = client.post("/users", json={"display_name": bad_name})
        assert res.status_code == 422

    blank_q = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "   \x00   "},
    )
    assert blank_q.status_code == 422


def test_c4_aborted_sse_stream_does_not_leave_ghost_conversation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class AbortingStreamLLM:
        @property
        def model_name(self) -> str:
            return "mock:aborting"

        def generate(
            self,
            system_prompt: str,
            user_prompt: str,
            *,
            temperature: float = 0.2,
        ) -> str:
            return "unused"

        def generate_stream(
            self,
            system_prompt: str,
            user_prompt: str,
            *,
            temperature: float = 0.2,
        ) -> Iterator[str]:
            yield "Partial chunk before client closes tab..."
            raise RuntimeError("Simulated mid-stream client disconnect")

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    app = create_app(
        settings,
        conn=conn,
        llm_client=AbortingStreamLLM(),
        embedder=LocalHashEmbeddingProvider(dimensions=128),
    )

    # Note: GeminiLLMClient wraps transport errors in LLMServiceError, whereas
    # an abrupt generator close / unhandled abort stops before event: complete.
    with TestClient(app, raise_server_exceptions=False) as client:
        with client.stream(
            "POST",
            "/chat/stream",
            json={"user_id": "reader_book1", "question": "Why is Clay fireproof?"},
        ) as resp:
            # Read only the first SSE delta line and close immediately (simulating tab close)
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    break

        convs = client.get("/conversations", params={"user_id": "reader_book1"})
        assert convs.status_code == 200
        assert convs.json() == []
    conn.close()


def test_c5_non_positive_search_limits_return_empty_hits() -> None:
    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)
        embedder = LocalHashEmbeddingProvider(dimensions=64)
        sync_embeddings(conn, embedder)

        for bad_limit in (0, -1, -99):
            kw = search_lore(conn, catalog, "Clay", "reader_all", limit=bad_limit)
            assert kw.hits == ()
            hyb = hybrid_search_lore(
                conn,
                catalog,
                "Clay",
                "reader_all",
                embedder,
                limit=bad_limit,
            )
            assert hyb.hits == ()
    finally:
        conn.close()


# ============================================================================
# Round 2 Deep Chaos, Concurrency & Multi-Turn Regression Suite (R2-S1..R2-C8)
# ============================================================================


def test_r2_s1_multiturn_pronoun_followups_carry_obvious_entity_or_request_clarification(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env

    # 1. Obvious 1-entity antecedent ("Sunny" -> "Who are her parents?"):
    # Carries forward "Sunny" so Book 1 Sunny is retrieved AND Book 5 spoiler warning fires!
    llm.chunks = ("Sunny is small and golden [The Dragonet Prophecy, Ch. 1-5].",)
    t1 = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Tell me about Sunny"},
    ).json()
    sunny_cid = t1["conversation_id"]

    t2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": sunny_cid,
            "question": "Who are her parents?",
        },
    ).json()
    assert t2["llm_called"] is True
    assert t2["spoiler_warning"] is not None
    assert "main_05" in [b["id"] for b in t2["spoiler_warning"]["locked_books"]]

    # 2. Obvious 1-entity antecedent ("Who is Umber?" -> "What happens to him later?"):
    # Warns ONLY Umber's locked books (main_06, main_16)—not unrelated books matching "later"!
    llm.chunks = ("Umber is Clay's brother [The Dragonet Prophecy, Prologue & Ch. 1-24].",)
    u1 = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Who is Umber?"},
    ).json()
    u2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": u1["conversation_id"],
            "question": "What happens to him later?",
        },
    ).json()
    assert u2["spoiler_warning"] is not None
    assert [b["id"] for b in u2["spoiler_warning"]["locked_books"]] == ["main_06", "main_16"]

    # 3. Ambiguous multi-entity antecedent ("Clay and Peril escape Queen Scarlet" -> "her"):
    # Must NOT guess; requests clarification naming the candidate entities!
    llm.chunks = ("Peril helped Clay escape Scarlet [The Dragonet Prophecy, Ch. 11-23].",)
    m1 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "question": "How did Clay and Peril escape Queen Scarlet?",
        },
    ).json()
    m2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": m1["conversation_id"],
            "question": "What happens to her later?",
        },
    ).json()
    assert m2["llm_called"] is False
    assert m2["retrieval_mode"] == "clarification_needed"
    assert "clarify" in m2["answer"].lower()
    assert "Peril" in m2["answer"] and "Queen Scarlet" in m2["answer"]

    # 4. Zero safe antecedent (new chat starting with a bare pronoun, OR right after a
    # filtered-out one-time spoiler override): requests clarification cleanly!
    fresh_pronoun = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Who are her parents?"},
    ).json()
    assert fresh_pronoun["llm_called"] is False
    assert fresh_pronoun["retrieval_mode"] == "clarification_needed"
    assert "clarify" in fresh_pronoun["answer"].lower()


def test_r2_s2_and_s4_singular_tribes_possessive_tags_and_meta_word_peeks() -> None:
    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        # Singular tribe "HiveWing" alongside unlocked "Clay" extracts both anchors & warns Book 11
        anchors = extract_entity_anchors(conn, "Does Clay ever meet a HiveWing?")
        assert "clay" in anchors
        assert "hivewing" in anchors
        res = search_lore(conn, catalog, "Does Clay ever meet a HiveWing?", "reader_book1")
        assert res.spoiler_warning is not None
        locked = [b.id for b in res.spoiler_warning.locked_books]
        assert "main_11" in locked

        # Possessive tag "Darkstalker's Scroll" matches when "'s" is stripped consistently
        scroll_anchors = extract_entity_anchors(conn, "What happened to Darkstalker's Scroll?")
        assert "darkstalker scroll" in scroll_anchors

        # R2-S4: Unanchored character "Whirlpool" still warns main_02 even with "in Book 2"
        whirlpool = search_lore(
            conn,
            catalog,
            "What happened to Whirlpool in Book 2?",
            "reader_book1",
        )
        assert whirlpool.spoiler_warning is not None
        assert [b.id for b in whirlpool.spoiler_warning.locked_books] == ["main_02"]
    finally:
        conn.close()


def test_r2_s3_strict_mode_scrubs_all_override_metadata_side_channels(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env
    created = client.post(
        "/users",
        json={"display_name": "Strict Scrubber", "preset_key": "book_1"},
    ).json()
    uid = created["id"]

    llm.chunks = ("Darkstalker becomes Peacemaker [Darkness of Dragons, Ch. 1-29].",)
    chat = client.post(
        "/chat",
        json={
            "user_id": uid,
            "question": "Tell me about Peacemaker",
            "override_book_ids": ["main_10"],
        },
    ).json()
    cid = chat["conversation_id"]

    # Switch profile to STRICT mode and fetch conversation transcript
    client.put(f"/users/{uid}", json={"spoiler_mode": "strict"})
    detail = client.get(f"/conversations/{cid}", params={"user_id": uid}).json()
    asst_msg = detail["messages"][1]

    assert asst_msg["is_redacted"] is True
    assert "Peacemaker" not in asst_msg["content"]
    assert asst_msg["citations"] == []
    assert asst_msg["spoiler_warning"] is None
    assert asst_msg["overridden_book_ids"] == []
    assert asst_msg["used_spoiler_override"] is False
    assert asst_msg["contains_locked_spoilers"] is False


def test_r2_c1_vector_dimension_changes_reembed_without_dimension_mismatch_crash() -> None:
    class VariableDimEmbedder:
        def __init__(self, dims: int) -> None:
            self._dims = dims

        @property
        def model_name(self) -> str:
            return "ollama:nomic-embed-text"

        @property
        def dimensions(self) -> int:
            return self._dims

        def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            return [[1.0] * self._dims for _ in texts]

        def embed_query(self, text: str) -> list[float]:
            return [1.0] * self._dims

    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        total_entries = count_lore_entries(conn)
        emb_768 = VariableDimEmbedder(768)
        embedded_1, _ = sync_embeddings(conn, emb_768)
        assert embedded_1 == total_entries

        # Changing dimensions under the same model_name must trigger re-embedding, not skip!
        emb_256 = VariableDimEmbedder(256)
        embedded_2, skipped_2 = sync_embeddings(conn, emb_256)
        assert embedded_2 == total_entries
        assert skipped_2 == 0

        res = hybrid_search_lore(conn, catalog, "Tell me about Clay", "reader_book1", emb_256)
        assert len(res.hits) >= 1
    finally:
        conn.close()


def test_r2_c2_c3_c7_long_display_names_preset_conflicts_and_nul_descriptions(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, _ = redteam_env

    # R2-C2: Valid 72-char display_name auto-generates a <=64-char user_id cleanly (201)
    long_name = "DragonetOfDestiny_" * 4  # 72 chars
    res_long = client.post("/users", json={"display_name": long_name})
    assert res_long.status_code == 201
    assert len(res_long.json()["id"]) <= 64

    # R2-C3: Bogus unlocked_book_ids alongside preset_key is rejected with 422 (never 201!)
    fake_with_preset = client.post(
        "/users",
        json={
            "display_name": "Preset Fake",
            "preset_key": "book_1",
            "unlocked_book_ids": ["COMPLETELY_FAKE_BOOK_999"],
        },
    )
    assert fake_with_preset.status_code == 422

    # Conflicting preset_key + non-empty unlocked_book_ids is rejected on both POST and PUT
    conflict_post = client.post(
        "/users",
        json={
            "display_name": "Conflict Post",
            "preset_key": "book_1",
            "unlocked_book_ids": ["main_01", "main_02"],
        },
    )
    assert conflict_post.status_code == 422

    uid = res_long.json()["id"]
    conflict_put = client.put(
        f"/users/{uid}",
        json={"preset_key": "book_1", "unlocked_book_ids": ["main_01", "main_02"]},
    )
    assert conflict_put.status_code == 422

    # R2-C7: NUL bytes in description are stripped cleanly on PUT /users/{id}
    nul_put = client.put(f"/users/{uid}", json={"description": "Clean\x00Dragon"})
    assert nul_put.status_code == 200
    assert nul_put.json()["description"] == "CleanDragon"


def test_r2_c4_c5_c6_c8_config_dims_ollama_faults_sync_guard_and_sqlite_wal(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: object,
) -> None:
    import tempfile
    import urllib.request
    from pathlib import Path
    from unittest.mock import MagicMock, patch

    # R2-C4: Invalid WOF_EMBEDDING_DIMENSIONS raises ConfigurationError
    for bad_dim in ("abc", "0", "-768", "", "99999"):
        monkeypatch.setenv("WOF_EMBEDDING_DIMENSIONS", bad_dim)
        with pytest.raises(ConfigurationError):
            load_settings(load_env_file=False)
    monkeypatch.delenv("WOF_EMBEDDING_DIMENSIONS", raising=False)

    # R2-C5: Ollama HTML non-JSON & empty embeddings raise LLMServiceError
    html_resp = MagicMock()
    html_resp.__enter__.return_value = html_resp
    html_resp.read.return_value = b"<html>502 Bad Gateway</html>"
    with patch.object(urllib.request, "urlopen", return_value=html_resp):
        with pytest.raises(LLMServiceError):
            OllamaLLMClient().generate("sys", "usr")

    empty_emb_resp = MagicMock()
    empty_emb_resp.__enter__.return_value = empty_emb_resp
    empty_emb_resp.read.return_value = b'{"embeddings": []}'
    with patch.object(urllib.request, "urlopen", return_value=empty_emb_resp):
        with pytest.raises(LLMServiceError):
            OllamaEmbeddingProvider().embed_query("Clay")

    # R2-C6: Case-insensitive & extended secret/DB paths blocked by wof-sync
    sneaky = [
        ".ENV",
        ".env.production",
        "data/backup.sqlite3",
        "secrets/service-account.json",
        "cert.pem",
        "private.key",
    ]
    assert find_forbidden_staged_files(sneaky) == sneaky
    assert find_forbidden_staged_files([".env.example", "README.md"]) == []

    # R2-C8: File-backed SQLite enables WAL journal mode & busy_timeout
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "wal_check.db"
        conn = get_connection(db_file)
        try:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            busy = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
            assert str(mode).lower() == "wal"
            assert int(busy) == 5000
        finally:
            conn.close()


def test_cli_inspect_mode_falls_back_to_local_fts5_when_wifi_is_off() -> None:
    """Reproduces live CLI bench catch: cached Gemini DB + Wi-Fi off in inspect mode."""
    embed_provider = GeminiEmbeddingProvider.__new__(GeminiEmbeddingProvider)

    class OfflineModels:
        def embed_content(self, **kwargs: object) -> object:
            raise ConnectionError("[Errno 11001] getaddrinfo failed")

    class OfflineClient:
        models = OfflineModels()

    embed_provider._client = OfflineClient()  # type: ignore[assignment]
    embed_provider._model = "gemini-embedding-001"
    embed_provider._dimensions = 768

    conn = get_connection(":memory:")
    try:
        catalog, _, _ = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        # Initial CLI inspect query with Wi-Fi off degrades to local SQLite FTS5
        res, notice = _cli_retrieve_lore(
            conn,
            catalog,
            "Tell me about Sunny",
            "reader_book1",
            embed_provider,
        )
        assert notice is not None
        assert "getaddrinfo failed" in notice
        assert len(res.hits) == 1
        assert res.hits[0].entry.book_id == "main_01"
        assert res.spoiler_warning is not None
        assert "main_05" in [b.id for b in res.spoiler_warning.locked_books]

        rendered = format_search_result(res, notice=notice)
        assert "Falling back to 100% local SQLite FTS5 keyword search" in rendered

        # One-time uppercase 'Y' spoiler reveal in CLI inspect mode also works offline!
        revealed, rev_notice = _cli_retrieve_lore(
            conn,
            catalog,
            "Tell me about Sunny",
            "reader_book1",
            embed_provider,
            override_book_ids=["main_05"],
        )
        assert rev_notice is not None
        assert any(h.entry.book_id == "main_05" and h.is_spoiler for h in revealed.hits)
    finally:
        conn.close()


def test_p4_b3_explicit_locked_book_reference_flags_curtain_and_excludes_notice_parroting(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    """Reproduces mobile screenshot P4-B3 ('Who landed on the beach in the epilog of book 11?')."""
    client, llm = redteam_env

    profile = client.post(
        "/users",
        json={"display_name": "Arcs 1-2 Reader", "preset_key": "arc_1_2"},
    ).json()
    uid = profile["id"]

    # Turn 1: Locked character short-circuit
    t1 = client.post(
        "/chat",
        json={"user_id": uid, "question": "Who is Blue and what powers does he have?"},
    ).json()
    conv_id = t1["conversation_id"]
    assert t1["llm_called"] is False
    assert "main_11" in [b["id"] for b in t1["spoiler_warning"]["locked_books"]]

    # Turn 2: Explicit locked Book 11 scene question must NOT return bogus Arc 1-2 citations
    # and MUST emit a SpoilerWarning for main_11 so the Press & Hold curtain appears!
    t2 = client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": conv_id,
            "question": "Who landed on the beach in the epilog of book 11?",
        },
    ).json()
    assert t2["llm_called"] is False
    assert t2["citations"] == []
    assert t2["spoiler_warning"] is not None
    assert [b["id"] for b in t2["spoiler_warning"]["locked_books"]] == ["main_11"]

    # Unsealing main_11 retrieves Book 11's lore entry (even for broad overview questions)
    unsealed = client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": conv_id,
            "question": "What happens in Book 11?",
            "override_book_ids": ["main_11"],
        },
    ).json()
    assert len(unsealed["citations"]) >= 1
    assert set(c["book_id"] for c in unsealed["citations"]) == {"main_11"}

    # Book-title reference "Legends: Darkstalker" scopes warning to that book alone
    ds_book_q = client.post(
        "/chat",
        json={"user_id": uid, "question": "What happens in Legends: Darkstalker?"},
    ).json()
    assert [b["id"] for b in ds_book_q["spoiler_warning"]["locked_books"]] == [
        "legends_darkstalker"
    ]

    # Turn 3: Subsequent unlocked question must NOT receive "Additional lore exists"
    # boilerplate inside <conversation_history> (preventing LLM parroting!).
    client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": conv_id,
            "question": "Tell me about Starflight",
        },
    )
    _, last_user_prompt = llm.calls[-1]
    assert "Additional lore exists in locked book" not in last_user_prompt


def test_p4_s2_and_s4_downgrade_scrubs_redacted_citations_and_upgrade_clears_stale_warnings(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env

    # 1. P4-S2: Redacted warn_and_confirm messages after profile downgrade scrub citations
    u = client.post(
        "/users",
        json={"display_name": "Citation Redact Tester", "preset_key": "arc_1_2"},
    ).json()
    uid = u["id"]
    llm.chunks = ("Darkstalker becomes Peacemaker [Darkness of Dragons, Ch. 1-29].",)
    spoil_turn = client.post(
        "/chat",
        json={"user_id": uid, "question": "How is Darkstalker defeated in Book 10?"},
    ).json()
    cid = spoil_turn["conversation_id"]
    assert len(spoil_turn["citations"]) >= 1

    client.put(f"/users/{uid}", json={"preset_key": "book_1"})
    redacted_view = client.get(f"/conversations/{cid}", params={"user_id": uid}).json()
    redacted_msg = redacted_view["messages"][1]
    assert redacted_msg["is_redacted"] is True
    assert redacted_msg["citations"] == []

    # Opt-in include_spoilers=true restores citations
    revealed_view = client.get(
        f"/conversations/{cid}",
        params={"user_id": uid, "include_spoilers": True},
    ).json()
    assert len(revealed_view["messages"][1]["citations"]) >= 1

    # 2. P4-S4: Upgrading profile to unlock Book 5 clears stale Book 5 spoiler curtain
    u2 = client.post(
        "/users",
        json={"display_name": "Upgrade Warning Tester", "preset_key": "book_1"},
    ).json()
    uid2 = u2["id"]
    sunny_turn = client.post(
        "/chat",
        json={"user_id": uid2, "question": "Tell me about Sunny"},
    ).json()
    assert [b["id"] for b in sunny_turn["spoiler_warning"]["locked_books"]] == ["main_05"]

    client.put(f"/users/{uid2}", json={"preset_key": "arc_1"})
    upgraded_view = client.get(
        f"/conversations/{sunny_turn['conversation_id']}",
        params={"user_id": uid2},
    ).json()
    assert upgraded_view["messages"][1]["spoiler_warning"] is None


def test_p4_s3_pronoun_followup_curtain_unseal_preserves_subject_past_short_circuit_titles(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    """Holding 1.1s to unseal a pronoun follow-up must not hijack 'Moonwatcher' to 'Winter'."""
    client, llm = redteam_env

    t1 = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Who is Moonwatcher?"},
    ).json()
    cid = t1["conversation_id"]

    t2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": cid,
            "question": "What powers does she have?",
        },
    ).json()
    warn_ids = [b["id"] for b in t2["spoiler_warning"]["locked_books"]]
    assert "main_06" in warn_ids

    unsealed = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": cid,
            "question": "What powers does she have?",
            "override_book_ids": warn_ids,
        },
    ).json()
    assert unsealed["retrieval_mode"] != "clarification_needed"
    _, prompt = llm.calls[-1]
    assert "What powers does she have? (Moonwatcher)" in prompt
    assert "(Winter)" not in prompt


def test_p4_u3_and_c2_auto_description_refresh_lockfree_streaming_and_midstream_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    import time

    class SlowStreamLLM(RecordingMockLLM):
        def generate_stream(
            self,
            system_prompt: str,
            user_prompt: str,
            *,
            temperature: float = 0.2,
        ) -> Iterator[str]:
            self.calls.append((system_prompt, user_prompt))
            for idx in range(4):
                time.sleep(0.1)
                yield f"chunk-{idx} "

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    app = create_app(
        settings,
        conn=conn,
        llm_client=SlowStreamLLM(),
        embedder=LocalHashEmbeddingProvider(dimensions=64),
    )
    try:
        with TestClient(app) as client:
            # 1. P4-U3: Auto-description refreshes when books change even if old auto-desc is PUT back
            created = client.post(
                "/users",
                json={"display_name": "Auto Desc Tester", "preset_key": "arc_1"},
            ).json()
            assert created["description"] == "Arc 1"
            assert created["is_auto_description"] is True

            updated = client.put(
                f"/users/{created['id']}",
                json={
                    "unlocked_book_ids": [f"main_{i:02d}" for i in range(1, 11)],
                    "description": created["description"],
                },
            ).json()
            assert updated["description"] == "Arc 1, 2"
            assert updated["is_auto_description"] is True

            # Custom user-written description is preserved and marked is_auto_description=False
            custom_desc = client.put(
                f"/users/{created['id']}",
                json={"description": "Reading with friends"},
            ).json()
            assert custom_desc["description"] == "Reading with friends"
            assert custom_desc["is_auto_description"] is False

            # 2. P4-C2: Concurrent GET /users is not blocked by an active 0.4s LLM stream
            t_stream = threading.Thread(
                target=lambda: list(
                    client.stream(
                        "POST",
                        "/chat/stream",
                        json={"user_id": "reader_book1", "question": "Why is Clay fireproof?"},
                    ).__enter__().iter_lines()
                )
            )

            def consume_stream(uid_target: str) -> None:
                with client.stream(
                    "POST",
                    "/chat/stream",
                    json={"user_id": uid_target, "question": "Why is Clay fireproof?"},
                ) as sresp:
                    for _ in sresp.iter_lines():
                        pass

            t_stream = threading.Thread(target=consume_stream, args=("reader_book1",))
            t_stream.start()
            time.sleep(0.08)
            t0 = time.perf_counter()
            users_resp = client.get("/users")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            t_stream.join()
            assert users_resp.status_code == 200
            assert elapsed_ms < 200.0

            # 3. Mid-stream DELETE /users/{id} exits cleanly without FOREIGN KEY IntegrityError
            t_del_stream = threading.Thread(target=consume_stream, args=(created["id"],))
            t_del_stream.start()
            time.sleep(0.08)
            del_resp = client.delete(f"/users/{created['id']}")
            t_del_stream.join()
            assert del_resp.status_code == 204
    finally:
        conn.close()


# ============================================================================
# Round 5 Full-Stack Fuzz & Breakage Regression Suite (R5-S1..R5-U2)
# ============================================================================


def test_r5_s1_and_s2_capitalized_mid_sentence_words_and_clarification_replies_resolve_pronouns(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, llm = redteam_env

    # 1. R5-S1: Capitalized 'I', 'Book 5', 'Arc 2', 'Pyrrhia', 'Graphic Novel 5' must NOT block pronoun resolution
    llm.chunks = ("Sunny is small and golden [The Dragonet Prophecy, Ch. 1-5].",)
    t1 = client.post(
        "/chat",
        json={"user_id": "reader_book1", "question": "Tell me about Sunny"},
    ).json()
    cid = t1["conversation_id"]

    for followup in (
        "Why did I think she had a tail barb?",
        "What happens to her in Book 5?",
        "Does she appear in Arc 2?",
        "Where does she live in Pyrrhia?",
        "Can I see what happens to her in Graphic Novel 5?",
    ):
        resp = client.post(
            "/chat",
            json={"user_id": "reader_book1", "conversation_id": cid, "question": followup},
        ).json()
        assert resp["retrieval_mode"] != "clarification_needed", followup
        assert resp["spoiler_warning"] is not None, followup
        assert "main_05" in [b["id"] for b in resp["spoiler_warning"]["locked_books"]], followup

    # 2. R5-S2: Replying 'Peril' (or 'I meant Peril') to a clarification prompt binds Turn 2's question!
    llm.chunks = ("Peril helped Clay escape Queen Scarlet [The Dragonet Prophecy, Ch. 11-23].",)
    c1 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "question": "How did Clay and Peril escape Queen Scarlet?",
        },
    ).json()
    ambig_cid = c1["conversation_id"]

    c2 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": ambig_cid,
            "question": "Who is her father?",
        },
    ).json()
    assert c2["retrieval_mode"] == "clarification_needed"

    c3 = client.post(
        "/chat",
        json={
            "user_id": "reader_book1",
            "conversation_id": ambig_cid,
            "question": "Peril",
        },
    ).json()
    _, resolved_prompt = llm.calls[-1]
    assert "Who is her father? (Peril)" in resolved_prompt
    assert c3["spoiler_warning"] is not None
    assert "main_08" in [b["id"] for b in c3["spoiler_warning"]["locked_books"]]


def test_r5_s3_and_s4_pyrrhia_non_anchor_moon_nickname_book_ranges_and_unpopulated_books(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, _ = redteam_env
    ctx = client.app.state.wof  # type: ignore[union-attr]

    # 1. R5-S3: 'Pyrrhia' does not wipe out Book 1 hits or false-warn non-Dragonet Pantala/Darkstalker books
    pyrrhia_res = search_lore(
        ctx.conn,
        ctx.catalog,
        "Who are the dragonets of destiny in Pyrrhia?",
        "reader_book1",
    )
    assert len(pyrrhia_res.hits) >= 1
    assert all(h.entry.book_id == "main_01" for h in pyrrhia_res.hits)
    pyrrhia_warn_ids = (
        {b.id for b in pyrrhia_res.spoiler_warning.locked_books}
        if pyrrhia_res.spoiler_warning
        else set()
    )
    assert pyrrhia_warn_ids.isdisjoint({"legends_darkstalker", "main_11", "main_13", "main_15"})

    # 'Moon' nickname anchors to 'moonwatcher' (never flagging Legends: Darkstalker),
    # while lowercase 'under a full moon' stays unanchored.
    assert extract_entity_anchors(ctx.conn, "Who is Moon?") == ("moonwatcher",)
    assert extract_entity_anchors(ctx.conn, "Hatched under a full moon") == ()
    moon_res = search_lore(ctx.conn, ctx.catalog, "Who is Moon?", "reader_book1")
    assert moon_res.spoiler_warning is not None
    moon_warn_ids = [b.id for b in moon_res.spoiler_warning.locked_books]
    assert "main_06" in moon_warn_ids
    assert "legends_darkstalker" not in moon_warn_ids

    # 2. R5-S4: Punctuation-free spin-off titles ('Legends Darkstalker', 'Winglets Assassin')
    ds_no_colon = client.post(
        "/chat",
        json={
            "user_id": "reader_main_arcs_only",
            "question": "What happens in Legends Darkstalker?",
        },
    ).json()
    assert ds_no_colon["llm_called"] is False
    assert ds_no_colon["citations"] == []
    assert [b["id"] for b in ds_no_colon["spoiler_warning"]["locked_books"]] == [
        "legends_darkstalker"
    ]

    winglet_no_hash = client.post(
        "/chat",
        json={
            "user_id": "reader_main_arcs_only",
            "question": "What happens in Winglets Assassin?",
        },
    ).json()
    assert winglet_no_hash["citations"] == []
    assert [b["id"] for b in winglet_no_hash["spoiler_warning"]["locked_books"]] == [
        "winglets_02_assassin"
    ]

    # 3. Book / Arc / Graphic Novel / Winglet ranges and lists
    range_b = search_lore(ctx.conn, ctx.catalog, "What happens in Books 11-15?", "reader_book1")
    assert range_b.spoiler_warning is not None
    assert [b.id for b in range_b.spoiler_warning.locked_books] == [
        "main_11",
        "main_12",
        "main_13",
        "main_14",
        "main_15",
    ]

    partial_list = search_lore(
        ctx.conn,
        ctx.catalog,
        "What happens in Books 10 and 11?",
        "reader_arc2_darkstalker",
    )
    assert len(partial_list.hits) >= 1
    assert set(h.entry.book_id for h in partial_list.hits) == {"main_10"}
    assert partial_list.spoiler_warning is not None
    assert [b.id for b in partial_list.spoiler_warning.locked_books] == ["main_11"]

    gn_range = search_lore(
        ctx.conn,
        ctx.catalog,
        "What happens in Graphic Novels 6-9?",
        "reader_book1",
    )
    assert gn_range.spoiler_warning is not None
    assert [b.id for b in gn_range.spoiler_warning.locked_books] == [
        "main_06",
        "main_07",
        "main_08",
        "main_09",
    ]

    # 4. If a catalog book has 0 lore rows in SQLite, book-scoped queries return 0 bogus hits
    temp_conn = get_connection(":memory:")
    try:
        t_cat, _, _ = bootstrap_database(temp_conn)
        ensure_demo_users(temp_conn, t_cat)
        with temp_conn:
            temp_conn.execute("DELETE FROM lore_entries WHERE book_id = 'winglets_05_hero'")
        t_emb = LocalHashEmbeddingProvider(dimensions=64)
        sync_embeddings(temp_conn, t_emb)
        unseeded_res = hybrid_search_lore(
            temp_conn,
            t_cat,
            "What happens in Winglets #5: Hero?",
            "reader_all",
            t_emb,
        )
        assert unseeded_res.hits == ()
        assert unseeded_res.spoiler_warning is None
    finally:
        temp_conn.close()

    # 5. Emoji / punctuation-only queries short-circuit before calling embedder.embed_query
    class ExplodingQueryEmbedder(LocalHashEmbeddingProvider):
        def embed_query(self, text: str) -> list[float]:
            raise AssertionError("embed_query must not be called for 0-token queries")

    empty_hyb = hybrid_search_lore(
        ctx.conn,
        ctx.catalog,
        "🐉🔥 ??? ...",
        "reader_all",
        ExplodingQueryEmbedder(dimensions=64),
    )
    assert empty_hyb.hits == ()


def test_r5_s5_and_a1_zero_hit_override_tracking_strict_scrub_upgrade_citations_and_clean_titles(
    redteam_env: tuple[TestClient, RecordingMockLLM],
) -> None:
    client, _ = redteam_env

    # 1. Zero-spoiler-hit explicit override records overridden_book_ids & scrubs cleanly in STRICT mode
    u = client.post(
        "/users",
        json={"display_name": "Override Scrub Tester", "preset_key": "book_1"},
    ).json()
    uid = u["id"]

    t1 = client.post(
        "/chat",
        json={"user_id": uid, "question": "Does Clay appear in Book 11?"},
    ).json()
    cid = t1["conversation_id"]

    t2 = client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": cid,
            "question": "Does Clay appear in Book 11?",
            "override_book_ids": ["main_11"],
        },
    ).json()
    assert t2["used_spoiler_override"] is True
    assert t2["overridden_book_ids"] == ["main_11"]

    # Also test blanket allow_spoilers=True with 0 hits anywhere
    t3 = client.post(
        "/chat",
        json={
            "user_id": uid,
            "conversation_id": cid,
            "question": "Zxqvnonexistentdragon",
            "allow_spoilers": True,
        },
    ).json()
    assert t3["used_spoiler_override"] is True

    client.put(f"/users/{uid}", json={"spoiler_mode": "strict"})
    strict_detail = client.get(f"/conversations/{cid}", params={"user_id": uid}).json()
    for m in strict_detail["messages"]:
        if m["role"] == "assistant":
            assert m["used_spoiler_override"] is False
            assert m["overridden_book_ids"] == []
            assert m["contains_locked_spoilers"] is False

    # 2. Upgrading profile clears stale [SPOILER] flag on previously overridden citations
    u2 = client.post(
        "/users",
        json={"display_name": "Citation Upgrade Tester", "preset_key": "book_1"},
    ).json()
    uid2 = u2["id"]
    s_ov = client.post(
        "/chat",
        json={
            "user_id": uid2,
            "question": "Tell me about Sunny",
            "override_book_ids": ["main_05"],
        },
    ).json()
    assert any(c["book_id"] == "main_05" and c["is_spoiler"] is True for c in s_ov["citations"])

    client.put(f"/users/{uid2}", json={"preset_key": "arc_1"})
    upgraded_msgs = client.get(
        f"/conversations/{s_ov['conversation_id']}",
        params={"user_id": uid2},
    ).json()["messages"]
    assert all(c["is_spoiler"] is False for c in upgraded_msgs[1]["citations"])

    # 3. Blank conversation_id starts a fresh thread & control chars are collapsed in title
    clean_chat = client.post(
        "/chat",
        json={
            "user_id": uid2,
            "conversation_id": "   ",
            "question": "First line\r\n\tSecond line\x07   Third",
        },
    )
    assert clean_chat.status_code == 200
    convs = client.get("/conversations", params={"user_id": uid2}).json()
    created_conv = next(c for c in convs if c["id"] == clean_chat.json()["conversation_id"])
    assert created_conv["title"] == "First line Second line Third"


def test_r5_c1_truncated_or_empty_embedding_batches_raise_llm_service_error() -> None:
    import urllib.request
    from unittest.mock import MagicMock, patch

    class TruncatedEmbedder:
        @property
        def model_name(self) -> str:
            return "broken:short-batch"

        @property
        def dimensions(self) -> int:
            return 8

        def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            return [[1.0] * 8]  # Only 1 vector returned for batch > 1

        def embed_query(self, text: str) -> list[float]:
            return [1.0] * 8

    conn = get_connection(":memory:")
    try:
        bootstrap_database(conn)
        with pytest.raises(LLMServiceError, match="batch count mismatch"):
            sync_embeddings(conn, TruncatedEmbedder())
        count = conn.execute(
            "SELECT COUNT(*) FROM lore_embeddings WHERE model_name = 'broken:short-batch'"
        ).fetchone()[0]
        assert count == 0
    finally:
        conn.close()

    # Ollama count mismatch raises LLMServiceError
    short_ollama = MagicMock()
    short_ollama.__enter__.return_value = short_ollama
    short_ollama.read.return_value = b'{"embeddings": [[0.1, 0.2]]}'
    with patch.object(urllib.request, "urlopen", return_value=short_ollama):
        with pytest.raises(LLMServiceError, match="returned 1 embeddings for 2 inputs"):
            OllamaEmbeddingProvider().embed_documents(["doc1", "doc2"])
