"""Typed Pydantic request/response schemas for the Wings of Fire REST + SSE API.

These schemas form the strict JSON contract shared by the Phase 4 local web UI,
interactive OpenAPI docs (`/docs`), and the Phase 6 React / mobile clients.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from wof_assistant.models import SeriesGroup, SpoilerMode


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    llm_provider: str
    llm_model: str
    embedding_model: str
    ai_ready: bool
    provider_warning: str | None = None
    book_count: int
    lore_entry_count: int


class BookSchema(BaseModel):
    id: str
    title: str
    series_group: SeriesGroup
    book_number: int | None = None
    release_year: int
    pov_character: str | None = None
    reading_order: int
    adapts_book_id: str | None = None
    is_graphic_novel: bool


class PresetSchema(BaseModel):
    key: str
    label: str
    book_ids: list[str]
    book_count: int


class UserProfileSchema(BaseModel):
    id: str
    display_name: str
    description: str
    spoiler_mode: SpoilerMode
    is_preset: bool
    unlocked_book_ids: list[str]
    unlocked_count: int
    effective_unlocked_count: int


class CreateUserRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=80)
    user_id: str | None = Field(default=None, max_length=80)
    preset_key: str | None = None
    unlocked_book_ids: list[str] = Field(default_factory=list)
    add_book_ids: list[str] = Field(default_factory=list)
    remove_book_ids: list[str] = Field(default_factory=list)
    spoiler_mode: SpoilerMode = SpoilerMode.WARN_AND_CONFIRM
    description: str | None = Field(default=None, max_length=200)


class UpdateUserRequest(BaseModel):
    unlocked_book_ids: list[str] | None = None
    preset_key: str | None = None
    add_book_ids: list[str] = Field(default_factory=list)
    remove_book_ids: list[str] = Field(default_factory=list)
    spoiler_mode: SpoilerMode | None = None
    description: str | None = Field(default=None, max_length=200)


class CitationSchema(BaseModel):
    entry_id: str
    book_id: str
    book_title: str
    chapter: str
    title: str
    is_spoiler: bool


class SpoilerWarningSchema(BaseModel):
    locked_books: list[BookSchema]
    locked_hit_count: int


class ChatRequest(BaseModel):
    user_id: str = Field(..., min_length=1)
    question: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = None
    allow_spoilers: bool = False
    override_book_ids: list[str] = Field(default_factory=list)
    limit: int = Field(default=5, ge=1, le=15)


class ChatResponse(BaseModel):
    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    question: str
    answer: str
    citations: list[CitationSchema]
    spoiler_warning: SpoilerWarningSchema | None = None
    used_spoiler_override: bool
    overridden_book_ids: list[str]
    retrieval_mode: str
    llm_called: bool
    degraded_error: str | None = None


class ChatMessageSchema(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    citations: list[CitationSchema]
    spoiler_warning: SpoilerWarningSchema | None = None
    used_spoiler_override: bool
    overridden_book_ids: list[str]
    degraded_error: str | None = None
    created_at: str


class ConversationSchema(BaseModel):
    id: str
    user_id: str
    title: str
    created_at: str
    updated_at: str


class ConversationDetailSchema(ConversationSchema):
    messages: list[ChatMessageSchema]
