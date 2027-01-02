"""FastAPI application factory and REST + Server-Sent Events (SSE) endpoints."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from wof_assistant import __version__
from wof_assistant.api.schemas import (
    BookSchema,
    ChatMessageSchema,
    ChatRequest,
    ChatResponse,
    CitationSchema,
    ConversationDetailSchema,
    ConversationSchema,
    CreateUserRequest,
    HealthResponse,
    PresetSchema,
    SpoilerWarningSchema,
    UpdateUserRequest,
    UserProfileSchema,
)
from wof_assistant.catalog import BookCatalog
from wof_assistant.cli import ensure_demo_users
from wof_assistant.config import Settings, load_settings
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import (
    Book,
    ChatMessage,
    Citation,
    ConfigurationError,
    Conversation,
    ConversationOwnershipError,
    LLMServiceError,
    PresetProfileError,
    RAGResponse,
    SeriesGroup,
    SpoilerMode,
    SpoilerPolicyError,
    SpoilerWarning,
    UserProfile,
)
from wof_assistant.providers import (
    EmbeddingProvider,
    LLMClient,
    LocalHashEmbeddingProvider,
    create_embedding_provider,
    create_llm_client,
)
from wof_assistant.rag import (
    ask_lore_assistant,
    filter_safe_conversation_history,
    stream_lore_assistant,
)
from wof_assistant.repository import (
    append_message,
    count_lore_entries,
    create_conversation,
    create_user,
    delete_conversation,
    delete_user,
    get_conversation,
    get_user,
    list_conversations,
    list_messages,
    list_users,
    update_user_progress,
)
from wof_assistant.vectors import sync_embeddings
from wof_assistant.web import FAVICON_ICO_PATH, INDEX_HTML_PATH, STATIC_DIR

_SLUG_RE = re.compile(r"[^a-z0-9]+")


class _UnconfiguredFallbackLLM:
    """Fallback client used when no API key is set so `/chat` still returns canon lore."""

    def __init__(self, reason: str) -> None:
        self._reason = reason

    @property
    def model_name(self) -> str:
        return "unconfigured:retrieval-only"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        raise LLMServiceError(self._reason)


@dataclass
class AppContext:
    """Thread-safe container holding shared database, catalog, and AI clients."""

    settings: Settings
    conn: sqlite3.Connection
    catalog: BookCatalog
    llm_client: LLMClient
    embedder: EmbeddingProvider
    ai_ready: bool
    provider_warning: str | None
    lock: threading.RLock
    owns_connection: bool


def create_app(
    settings: Settings | None = None,
    *,
    conn: sqlite3.Connection | None = None,
    catalog: BookCatalog | None = None,
    llm_client: LLMClient | None = None,
    embedder: EmbeddingProvider | None = None,
) -> FastAPI:
    """Build and configure the Wings of Fire FastAPI application.

    Accepts optional injected `conn`, `catalog`, `llm_client`, and `embedder`
    so unit tests can run 100% offline against an in-memory SQLite database.
    """
    active_settings = settings or load_settings()
    owns_connection = conn is None
    active_conn = conn or get_connection(
        active_settings.db_path,
        check_same_thread=False,
    )
    active_catalog, _, _ = bootstrap_database(active_conn, catalog=catalog)
    ensure_demo_users(active_conn, active_catalog)

    provider_warning: str | None = None
    ai_ready = True

    if llm_client is not None and embedder is not None:
        active_llm = llm_client
        active_embedder = embedder
        sync_embeddings(active_conn, active_embedder)
    else:
        try:
            active_llm = llm_client or create_llm_client(active_settings)
            active_embedder = embedder or create_embedding_provider(active_settings)
            sync_embeddings(active_conn, active_embedder)
        except (ConfigurationError, LLMServiceError) as exc:
            ai_ready = False
            provider_warning = str(exc)
            active_llm = llm_client or _UnconfiguredFallbackLLM(provider_warning)
            active_embedder = embedder or LocalHashEmbeddingProvider()
            sync_embeddings(active_conn, active_embedder)

    ctx = AppContext(
        settings=active_settings,
        conn=active_conn,
        catalog=active_catalog,
        llm_client=active_llm,
        embedder=active_embedder,
        ai_ready=ai_ready,
        provider_warning=provider_warning,
        lock=threading.RLock(),
        owns_connection=owns_connection,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.wof = ctx
        try:
            yield
        finally:
            if ctx.owns_connection:
                ctx.conn.close()

    app = FastAPI(
        title="Wings of Fire Lore Assistant API",
        version=__version__,
        description=(
            "Mobile-ready REST + Server-Sent Events API for spoiler-safe "
            "Wings of Fire lore retrieval and grounded RAG."
        ),
        lifespan=lifespan,
    )
    app.state.wof = ctx

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if STATIC_DIR.is_dir():
        app.mount(
            "/static",
            StaticFiles(directory=str(STATIC_DIR)),
            name="static",
        )

    _register_routes(app)
    return app


def _ctx(request: Request) -> AppContext:
    return request.app.state.wof  # type: ignore[no-any-return]


def _register_routes(app: FastAPI) -> None:
    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def get_web_ui() -> FileResponse:
        if not INDEX_HTML_PATH.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Web UI assets not found.",
            )
        return FileResponse(
            INDEX_HTML_PATH,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    def get_favicon() -> Response:
        if FAVICON_ICO_PATH.is_file():
            return FileResponse(
                FAVICON_ICO_PATH,
                media_type="image/x-icon",
                headers={"Cache-Control": "public, max-age=86400"},
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def get_health(request: Request) -> HealthResponse:
        ctx = _ctx(request)
        with ctx.lock:
            lore_total = count_lore_entries(ctx.conn)
        return HealthResponse(
            status="ok",
            version=__version__,
            llm_provider=ctx.settings.llm_provider.value,
            llm_model=ctx.llm_client.model_name,
            embedding_model=ctx.embedder.model_name,
            ai_ready=ctx.ai_ready,
            provider_warning=ctx.provider_warning,
            book_count=len(ctx.catalog.all_books),
            lore_entry_count=lore_total,
        )

    @app.get("/books", response_model=list[BookSchema], tags=["Catalog"])
    def get_books(
        request: Request,
        series_group: SeriesGroup | None = Query(default=None),
    ) -> list[BookSchema]:
        ctx = _ctx(request)
        books = (
            ctx.catalog.by_group(series_group)
            if series_group is not None
            else ctx.catalog.all_books
        )
        return [_to_book_schema(b) for b in books]

    @app.get("/books/{book_id}", response_model=BookSchema, tags=["Catalog"])
    def get_book_by_id(book_id: str, request: Request) -> BookSchema:
        ctx = _ctx(request)
        try:
            book = ctx.catalog.get(book_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown book_id: {book_id!r}",
            ) from exc
        return _to_book_schema(book)

    @app.get("/presets", response_model=list[PresetSchema], tags=["Catalog"])
    def get_presets(request: Request) -> list[PresetSchema]:
        ctx = _ctx(request)
        out: list[PresetSchema] = []
        for key, label in ctx.catalog.list_presets():
            ids = sorted(
                ctx.catalog.preset_book_ids(key),
                key=lambda bid: ctx.catalog.get(bid).reading_order,
            )
            out.append(
                PresetSchema(
                    key=key,
                    label=label,
                    book_ids=ids,
                    book_count=len(ids),
                )
            )
        return out

    @app.get("/users", response_model=list[UserProfileSchema], tags=["Profiles"])
    def get_users(request: Request) -> list[UserProfileSchema]:
        ctx = _ctx(request)
        with ctx.lock:
            profiles = list_users(ctx.conn)
        return [_to_user_schema(p, ctx.catalog) for p in profiles]

    @app.get("/users/{user_id}", response_model=UserProfileSchema, tags=["Profiles"])
    def get_user_by_id(user_id: str, request: Request) -> UserProfileSchema:
        ctx = _ctx(request)
        with ctx.lock:
            try:
                profile = get_user(ctx.conn, user_id)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown user_id: {user_id!r}",
                ) from exc
        return _to_user_schema(profile, ctx.catalog)

    @app.post(
        "/users",
        response_model=UserProfileSchema,
        status_code=status.HTTP_201_CREATED,
        tags=["Profiles"],
    )
    def post_user(payload: CreateUserRequest, request: Request) -> UserProfileSchema:
        ctx = _ctx(request)
        with ctx.lock:
            existing_ids = {u.id for u in list_users(ctx.conn)}
            if payload.user_id is not None:
                clean_id = payload.user_id.strip()
                if not clean_id:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="user_id cannot be blank when provided.",
                    )
                if clean_id in existing_ids:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"user_id {clean_id!r} already exists.",
                    )
                target_id = clean_id
            else:
                raw_slug = _SLUG_RE.sub("_", payload.display_name.lower()).strip("_") or "reader"
                slug = raw_slug[:48].rstrip("_") or "reader"
                target_id = f"custom_{slug}"
                suffix = 2
                while target_id in existing_ids:
                    target_id = f"custom_{slug}_{suffix}"
                    suffix += 1

            selected_books = _resolve_requested_books(
                ctx.catalog,
                base_ids=set(),
                preset_key=payload.preset_key,
                explicit_ids=payload.unlocked_book_ids,
                add_ids=payload.add_book_ids,
                remove_ids=payload.remove_book_ids,
            )

            raw_desc = (payload.description or "").strip()
            description = (
                ctx.catalog.summarize_unlocked_books(selected_books)
                if not raw_desc or raw_desc.lower() == "auto"
                else raw_desc
            )

            try:
                created = create_user(
                    ctx.conn,
                    ctx.catalog,
                    user_id=target_id,
                    display_name=payload.display_name.strip(),
                    unlocked_book_ids=selected_books,
                    spoiler_mode=payload.spoiler_mode,
                    is_preset=False,
                    description=description,
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

        return _to_user_schema(created, ctx.catalog)

    @app.put("/users/{user_id}", response_model=UserProfileSchema, tags=["Profiles"])
    def put_user(
        user_id: str,
        payload: UpdateUserRequest,
        request: Request,
    ) -> UserProfileSchema:
        ctx = _ctx(request)
        with ctx.lock:
            try:
                current = get_user(ctx.conn, user_id)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown user_id: {user_id!r}",
                ) from exc

            if current.is_preset:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Preset profile {user_id!r} is built-in and cannot be modified.",
                )

            selected_books = _resolve_requested_books(
                ctx.catalog,
                base_ids=set(current.unlocked_book_ids),
                preset_key=payload.preset_key,
                explicit_ids=payload.unlocked_book_ids,
                add_ids=payload.add_book_ids,
                remove_ids=payload.remove_book_ids,
            )

            old_auto = ctx.catalog.summarize_unlocked_books(current.unlocked_book_ids)
            new_desc: str | None = None
            if payload.description is not None:
                stripped = payload.description.strip()
                if (
                    stripped.lower() == "auto"
                    or stripped == ""
                    or (
                        selected_books != current.unlocked_book_ids
                        and stripped == old_auto
                    )
                ):
                    new_desc = ctx.catalog.summarize_unlocked_books(selected_books)
                else:
                    new_desc = stripped
            elif selected_books != current.unlocked_book_ids and not current.is_preset:
                # If books changed and previous description matched the old auto-summary, refresh it!
                if current.description.strip() in {"", old_auto}:
                    new_desc = ctx.catalog.summarize_unlocked_books(selected_books)

            try:
                updated = update_user_progress(
                    ctx.conn,
                    ctx.catalog,
                    user_id,
                    unlocked_book_ids=selected_books,
                    spoiler_mode=payload.spoiler_mode,
                    description=new_desc,
                )
            except PresetProfileError as exc:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=str(exc),
                ) from exc
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

        return _to_user_schema(updated, ctx.catalog)

    @app.delete(
        "/users/{user_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        tags=["Profiles"],
    )
    def remove_user(user_id: str, request: Request) -> Response:
        ctx = _ctx(request)
        with ctx.lock:
            try:
                deleted = delete_user(ctx.conn, user_id)
            except PresetProfileError as exc:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=str(exc),
                ) from exc

        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown user_id: {user_id!r}",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/chat", response_model=ChatResponse, tags=["Chat"])
    def post_chat(payload: ChatRequest, request: Request) -> ChatResponse:
        ctx = _ctx(request)
        question = payload.question.strip()
        if not question:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Question cannot be blank.",
            )

        with ctx.lock:
            user, conv, safe_history = _prepare_chat_turn(ctx, payload)

        # Run LLM generation outside `ctx.lock` (passing `db_lock=ctx.lock` for the
        # fast SQLite retrieval phase) so concurrent `/users`, `/conversations`, and
        # `/health` requests across desktop/mobile never block on slow network calls.
        try:
            rag_resp = ask_lore_assistant(
                ctx.conn,
                ctx.catalog,
                question,
                user.id,
                llm_client=ctx.llm_client,
                embedder=ctx.embedder,
                allow_spoilers=payload.allow_spoilers,
                override_book_ids=payload.override_book_ids,
                conversation_history=safe_history,
                limit=payload.limit,
                db_lock=ctx.lock,
            )
        except SpoilerPolicyError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(exc),
            ) from exc

        with ctx.lock:
            try:
                get_user(ctx.conn, user.id)
                if conv is not None:
                    get_conversation(ctx.conn, conv.id)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Target profile or conversation was deleted while generating response.",
                ) from exc

            active_conv = conv or create_conversation(
                ctx.conn,
                user.id,
                title=question[:80],
            )
            user_msg, assistant_msg = _persist_chat_turn(
                ctx,
                active_conv.id,
                question,
                rag_resp,
            )

        return _to_chat_response(active_conv.id, user_msg.id, assistant_msg.id, rag_resp)

    @app.post("/chat/stream", tags=["Chat"])
    def post_chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
        ctx = _ctx(request)
        question = payload.question.strip()
        if not question:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Question cannot be blank.",
            )

        # Validate user, conversation ownership, override book IDs, and STRICT policy
        # BEFORE starting the HTTP 200 SSE stream so clients get clean 403/404/422 errors,
        # while deferring new Conversation row creation until completion so an aborted
        # stream never leaves a 0-message ghost conversation in SQLite.
        with ctx.lock:
            user, conv, safe_history = _prepare_chat_turn(ctx, payload)

        def event_stream() -> Iterator[str]:
            final_rag: RAGResponse | None = None
            for event in stream_lore_assistant(
                ctx.conn,
                ctx.catalog,
                question,
                user.id,
                llm_client=ctx.llm_client,
                embedder=ctx.embedder,
                allow_spoilers=payload.allow_spoilers,
                override_book_ids=payload.override_book_ids,
                conversation_history=safe_history,
                limit=payload.limit,
                db_lock=ctx.lock,
            ):
                ev_type = event["type"]
                if ev_type == "delta":
                    data = json.dumps({"text": event["text"]})
                    yield f"event: delta\ndata: {data}\n\n"
                elif ev_type == "complete":
                    final_rag = event["response"]  # type: ignore[assignment]

            if final_rag is not None:
                with ctx.lock:
                    try:
                        get_user(ctx.conn, user.id)
                        if conv is not None:
                            get_conversation(ctx.conn, conv.id)
                    except KeyError:
                        # Profile or conversation was deleted mid-stream; exit cleanly
                        # without hitting an unhandled FOREIGN KEY IntegrityError.
                        return

                    active_conv = conv or create_conversation(
                        ctx.conn,
                        user.id,
                        title=question[:80],
                    )
                    user_msg, assistant_msg = _persist_chat_turn(
                        ctx,
                        active_conv.id,
                        question,
                        final_rag,
                    )
                complete_schema = _to_chat_response(
                    active_conv.id,
                    user_msg.id,
                    assistant_msg.id,
                    final_rag,
                )
                yield f"event: complete\ndata: {complete_schema.model_dump_json()}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get(
        "/conversations",
        response_model=list[ConversationSchema],
        tags=["Conversations"],
    )
    def get_conversations(
        request: Request,
        user_id: str = Query(..., min_length=1),
    ) -> list[ConversationSchema]:
        ctx = _ctx(request)
        clean_uid = user_id.strip()
        if not clean_uid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="user_id cannot be blank.",
            )
        with ctx.lock:
            try:
                get_user(ctx.conn, clean_uid)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown user_id: {clean_uid!r}",
                ) from exc
            convs = list_conversations(ctx.conn, user_id=clean_uid)
        return [_to_conversation_schema(c) for c in convs]

    @app.get(
        "/conversations/{conversation_id}",
        response_model=ConversationDetailSchema,
        tags=["Conversations"],
    )
    def get_conversation_detail(
        conversation_id: str,
        request: Request,
        user_id: str = Query(..., min_length=1),
        include_spoilers: bool = Query(default=False),
    ) -> ConversationDetailSchema:
        ctx = _ctx(request)
        clean_uid = user_id.strip()
        if not clean_uid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="user_id cannot be blank.",
            )
        with ctx.lock:
            try:
                user = get_user(ctx.conn, clean_uid)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown user_id: {clean_uid!r}",
                ) from exc

            if include_spoilers and user.spoiler_mode is SpoilerMode.STRICT:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"User {user.id!r} is in STRICT spoiler mode; spoiler reveals are disabled.",
                )

            try:
                conv = get_conversation(ctx.conn, conversation_id)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown conversation_id: {conversation_id!r}",
                ) from exc

            if conv.user_id != user.id:
                err = ConversationOwnershipError(
                    f"Conversation {conv.id!r} belongs to another reader profile."
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=str(err),
                )

            msgs = list_messages(ctx.conn, ctx.catalog, conversation_id)
            base_unlocked = ctx.catalog.resolve_effective_unlocked_ids(
                user.unlocked_book_ids
            )

        return ConversationDetailSchema(
            id=conv.id,
            user_id=conv.user_id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=[
                _to_message_schema(
                    m,
                    user=user,
                    base_unlocked=base_unlocked,
                    include_spoilers=include_spoilers,
                )
                for m in msgs
            ],
        )

    @app.delete(
        "/conversations/{conversation_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        tags=["Conversations"],
    )
    def remove_conversation(
        conversation_id: str,
        request: Request,
        user_id: str = Query(..., min_length=1),
    ) -> Response:
        ctx = _ctx(request)
        clean_uid = user_id.strip()
        if not clean_uid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="user_id cannot be blank.",
            )
        with ctx.lock:
            try:
                user = get_user(ctx.conn, clean_uid)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown user_id: {clean_uid!r}",
                ) from exc

            try:
                conv = get_conversation(ctx.conn, conversation_id)
            except KeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown conversation_id: {conversation_id!r}",
                ) from exc

            if conv.user_id != user.id:
                err = ConversationOwnershipError(
                    f"Conversation {conv.id!r} belongs to another reader profile."
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=str(err),
                )

            delete_conversation(ctx.conn, conversation_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)


def _resolve_requested_books(
    catalog: BookCatalog,
    *,
    base_ids: set[str],
    preset_key: str | None,
    explicit_ids: list[str] | None,
    add_ids: list[str],
    remove_ids: list[str],
) -> set[str]:
    # 1. Validate every raw caller-supplied book_id BEFORE set arithmetic so typos
    # in `remove_ids`, `unlocked_book_ids` alongside `preset_key`, or cancelled-out
    # add+remove pairs never slip past silently.
    for group in (explicit_ids or [], add_ids, remove_ids):
        for bid in group:
            if bid not in catalog:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown book_id: {bid!r}",
                )

    if preset_key is not None and explicit_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Cannot specify both preset_key and non-empty unlocked_book_ids; "
                "use add_book_ids or remove_book_ids to customize a preset."
            ),
        )

    overlap = sorted(set(add_ids) & set(remove_ids))
    if overlap:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Conflicting book_id(s) present in both add_book_ids and "
                f"remove_book_ids: {overlap}"
            ),
        )

    # 2. Resolve base book set, then apply validated additions and removals.
    if preset_key is not None:
        try:
            selected = set(catalog.preset_book_ids(preset_key))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
    elif explicit_ids is not None:
        selected = set(explicit_ids)
    else:
        selected = set(base_ids)

    selected.update(add_ids)
    selected.difference_update(remove_ids)
    return selected


def _prepare_chat_turn(
    ctx: AppContext,
    payload: ChatRequest,
) -> tuple[UserProfile, Conversation | None, list[tuple[str, str]]]:
    try:
        user = get_user(ctx.conn, payload.user_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown user_id: {payload.user_id!r}",
        ) from exc

    for bid in payload.override_book_ids:
        if bid not in ctx.catalog:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unknown override book_id: {bid!r}",
            )

    if (payload.allow_spoilers or payload.override_book_ids) and (
        user.spoiler_mode is SpoilerMode.STRICT
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User {user.id!r} is in STRICT spoiler mode; spoiler overrides are disabled.",
        )

    conv: Conversation | None
    if payload.conversation_id is not None:
        try:
            conv = get_conversation(ctx.conn, payload.conversation_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown conversation_id: {payload.conversation_id!r}",
            ) from exc
        if conv.user_id != user.id:
            err = ConversationOwnershipError(
                f"Conversation {conv.id!r} belongs to another reader profile."
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(err),
            )
        prior_messages = list_messages(ctx.conn, ctx.catalog, conv.id)
    else:
        conv = None
        prior_messages = []

    base_unlocked = ctx.catalog.resolve_effective_unlocked_ids(user.unlocked_book_ids)
    if payload.allow_spoilers:
        allowed_now = frozenset(b.id for b in ctx.catalog.all_books)
    elif payload.override_book_ids:
        allowed_now = base_unlocked | ctx.catalog.resolve_effective_unlocked_ids(
            payload.override_book_ids
        )
    else:
        allowed_now = base_unlocked

    safe_history = filter_safe_conversation_history(prior_messages, allowed_now)
    return user, conv, safe_history


def _persist_chat_turn(
    ctx: AppContext,
    conversation_id: str,
    question: str,
    rag_resp: RAGResponse,
) -> tuple[ChatMessage, ChatMessage]:
    user_msg = append_message(
        ctx.conn,
        ctx.catalog,
        conversation_id=conversation_id,
        role="user",
        content=question,
    )
    assistant_msg = append_message(
        ctx.conn,
        ctx.catalog,
        conversation_id=conversation_id,
        role="assistant",
        content=rag_resp.answer,
        citations=rag_resp.citations,
        spoiler_warning=rag_resp.spoiler_warning,
        used_spoiler_override=rag_resp.used_spoiler_override,
        overridden_book_ids=rag_resp.overridden_book_ids,
        degraded_error=rag_resp.degraded_error,
    )
    return user_msg, assistant_msg


def _to_book_schema(book: Book) -> BookSchema:
    return BookSchema(
        id=book.id,
        title=book.title,
        series_group=book.series_group,
        book_number=book.book_number,
        release_year=book.release_year,
        pov_character=book.pov_character,
        reading_order=book.reading_order,
        adapts_book_id=book.adapts_book_id,
        is_graphic_novel=book.is_graphic_novel,
    )


def _to_user_schema(profile: UserProfile, catalog: BookCatalog) -> UserProfileSchema:
    effective = catalog.resolve_effective_unlocked_ids(profile.unlocked_book_ids)
    saved_sorted = sorted(
        profile.unlocked_book_ids,
        key=lambda bid: catalog.get(bid).reading_order,
    )
    auto_desc = catalog.summarize_unlocked_books(profile.unlocked_book_ids)
    raw_saved = profile.description.strip()
    desc = raw_saved or auto_desc
    is_auto = (not profile.is_preset) and (raw_saved in {"", auto_desc})
    return UserProfileSchema(
        id=profile.id,
        display_name=profile.display_name,
        description=desc,
        is_auto_description=is_auto,
        spoiler_mode=profile.spoiler_mode,
        is_preset=profile.is_preset,
        unlocked_book_ids=saved_sorted,
        unlocked_count=len(saved_sorted),
        effective_unlocked_count=len(effective),
    )


def _to_citation_schema(citation: Citation) -> CitationSchema:
    return CitationSchema(
        entry_id=citation.entry_id,
        book_id=citation.book_id,
        book_title=citation.book_title,
        chapter=citation.chapter,
        title=citation.title,
        is_spoiler=citation.is_spoiler,
    )


def _to_filtered_warning_schema(
    warning: SpoilerWarning | None,
    base_unlocked: frozenset[str],
) -> SpoilerWarningSchema | None:
    """Filter persisted warnings against the user's current unlocked books.

    If the reader subsequently upgraded their profile and unlocked all previously
    warned books, suppress the stale Spoiler Curtain completely.
    """
    if warning is None:
        return None
    still_locked = [b for b in warning.locked_books if b.id not in base_unlocked]
    if not still_locked:
        return None
    total_orig = len(warning.locked_books)
    hit_count = (
        warning.locked_hit_count
        if len(still_locked) == total_orig
        else max(len(still_locked), warning.locked_hit_count - (total_orig - len(still_locked)))
    )
    return SpoilerWarningSchema(
        locked_books=[_to_book_schema(b) for b in still_locked],
        locked_hit_count=hit_count,
    )


def _to_chat_response(
    conversation_id: str,
    user_message_id: str,
    assistant_message_id: str,
    rag_resp: RAGResponse,
) -> ChatResponse:
    return ChatResponse(
        conversation_id=conversation_id,
        user_message_id=user_message_id,
        assistant_message_id=assistant_message_id,
        question=rag_resp.question,
        answer=rag_resp.answer,
        citations=[_to_citation_schema(c) for c in rag_resp.citations],
        spoiler_warning=(
            None
            if rag_resp.spoiler_warning is None
            else SpoilerWarningSchema(
                locked_books=[_to_book_schema(b) for b in rag_resp.spoiler_warning.locked_books],
                locked_hit_count=rag_resp.spoiler_warning.locked_hit_count,
            )
        ),
        used_spoiler_override=rag_resp.used_spoiler_override,
        overridden_book_ids=list(rag_resp.overridden_book_ids),
        retrieval_mode=rag_resp.retrieval_mode,
        llm_called=rag_resp.llm_called,
        degraded_error=rag_resp.degraded_error,
    )


def _to_message_schema(
    msg: ChatMessage,
    *,
    user: UserProfile,
    base_unlocked: frozenset[str],
    include_spoilers: bool = False,
) -> ChatMessageSchema:
    locked_cited_titles: list[str] = []
    citations_out: list[CitationSchema] = []
    for c in msg.citations:
        currently_locked = c.book_id not in base_unlocked
        if currently_locked and c.book_title not in locked_cited_titles:
            locked_cited_titles.append(c.book_title)
        citations_out.append(
            CitationSchema(
                entry_id=c.entry_id,
                book_id=c.book_id,
                book_title=c.book_title,
                chapter=c.chapter,
                title=c.title,
                is_spoiler=currently_locked,
            )
        )

    has_locked_override = any(bid not in base_unlocked for bid in msg.overridden_book_ids)
    has_untracked_strict_override = (
        user.spoiler_mode is SpoilerMode.STRICT
        and msg.used_spoiler_override
        and not msg.overridden_book_ids
    )
    contains_locked = (
        bool(locked_cited_titles)
        or has_locked_override
        or has_untracked_strict_override
    )

    # Dynamic self-shielding when viewing a profile's own past thread:
    # - In STRICT mode, redact ANY message whose cited/overridden books are now locked
    #   (and suppress locked-book warnings).
    # - In WARN_AND_CONFIRM mode, keep explicitly accepted one-time reveals visible,
    #   but redact prior non-override replies whose cited books were subsequently
    #   re-locked by a profile downgrade unless `include_spoilers=true` is passed.
    should_redact = False
    if msg.role == "assistant" and contains_locked and not include_spoilers:
        if user.spoiler_mode is SpoilerMode.STRICT:
            should_redact = True
        elif not msg.used_spoiler_override:
            should_redact = True

    if should_redact:
        if user.spoiler_mode is SpoilerMode.STRICT or not locked_cited_titles:
            content = (
                "[Hidden by Spoiler Shield: this earlier reply cites books that are "
                "currently locked for this profile.]"
            )
        else:
            joined = ", ".join(locked_cited_titles)
            content = (
                f"[Hidden by Spoiler Shield: this earlier reply cites now-locked "
                f"book(s) ({joined}). Pass include_spoilers=true to view.]"
            )
    else:
        content = msg.content

    warning_schema = (
        None
        if user.spoiler_mode is SpoilerMode.STRICT
        else _to_filtered_warning_schema(msg.spoiler_warning, base_unlocked)
    )
    strict_scrub = should_redact and user.spoiler_mode is SpoilerMode.STRICT

    return ChatMessageSchema(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=content,
        citations=[] if should_redact else citations_out,
        spoiler_warning=warning_schema,
        used_spoiler_override=False if strict_scrub else msg.used_spoiler_override,
        overridden_book_ids=[] if strict_scrub else list(msg.overridden_book_ids),
        contains_locked_spoilers=False if strict_scrub else contains_locked,
        is_redacted=should_redact,
        degraded_error=msg.degraded_error,
        created_at=msg.created_at,
    )


def _to_conversation_schema(conv: Conversation) -> ConversationSchema:
    return ConversationSchema(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )
