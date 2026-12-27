"""Core domain models for the Wings of Fire Lore Assistant.

All models use frozen dataclasses and Enums so data flowing between the
database, search engine, API, and UI has strict, self-documenting types.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SeriesGroup(str, Enum):
    """Canonical Wings of Fire publication groups."""

    ARC_1 = "arc_1"
    ARC_2 = "arc_2"
    ARC_3 = "arc_3"
    ARC_4 = "arc_4"
    LEGENDS = "legends"
    WINGLETS = "winglets"
    GUIDE = "guide"
    GRAPHIC_NOVEL = "graphic_novel"


class SpoilerMode(str, Enum):
    """Controls how the assistant behaves when locked books match a query."""

    # Answers safely, warns which locked books hold more info, and allows
    # explicit one-time spoiler overrides without altering saved progress.
    WARN_AND_CONFIRM = "warn_and_confirm"

    # Hard shield: hides locked-book notices and rejects spoiler overrides.
    STRICT = "strict"


@dataclass(frozen=True)
class Book:
    """A single Wings of Fire publication in the canonical catalog."""

    id: str
    title: str
    series_group: SeriesGroup
    book_number: int | None
    release_year: int
    pov_character: str | None
    reading_order: int
    adapts_book_id: str | None = None

    @property
    def is_graphic_novel(self) -> bool:
        return self.series_group is SeriesGroup.GRAPHIC_NOVEL


@dataclass(frozen=True)
class UserProfile:
    """A reader's saved spoiler preferences and unlocked book set."""

    id: str
    display_name: str
    spoiler_mode: SpoilerMode
    unlocked_book_ids: frozenset[str]
    is_preset: bool = False
    description: str = ""


@dataclass(frozen=True)
class LoreEntry:
    """A single book-scoped lore passage stored in the knowledge base."""

    id: str
    book_id: str
    chapter: str
    title: str
    content: str
    entity_tags: tuple[str, ...]


@dataclass(frozen=True)
class LoreHit:
    """A matched lore entry returned by the search engine."""

    entry: LoreEntry
    book: Book
    score: float
    is_spoiler: bool = False


@dataclass(frozen=True)
class SpoilerWarning:
    """Metadata-only notice describing which locked books contain more info.

    Notice this intentionally contains NO lore text—only the books that would
    be spoiled if the user explicitly chooses to reveal spoilers.
    """

    locked_books: tuple[Book, ...]
    locked_hit_count: int


@dataclass(frozen=True)
class SearchResult:
    """Complete result of a spoiler-aware lore query."""

    query: str
    hits: tuple[LoreHit, ...]
    spoiler_warning: SpoilerWarning | None
    used_spoiler_override: bool = False
    overridden_book_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Citation:
    """A structured source reference backing an assistant response."""

    entry_id: str
    book_id: str
    book_title: str
    chapter: str
    title: str
    is_spoiler: bool = False


@dataclass(frozen=True)
class RAGResponse:
    """Complete answer returned by the Spoiler-Safe RAG orchestrator."""

    question: str
    answer: str
    citations: tuple[Citation, ...]
    spoiler_warning: SpoilerWarning | None
    used_spoiler_override: bool = False
    overridden_book_ids: tuple[str, ...] = ()
    retrieved_hits: tuple[LoreHit, ...] = ()
    retrieval_mode: str = "hybrid"
    llm_called: bool = False
    degraded_error: str | None = None


@dataclass(frozen=True)
class Conversation:
    """A persisted multi-turn chat thread owned by a specific reader profile."""

    id: str
    user_id: str
    title: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ChatMessage:
    """A single persisted user or assistant message within a Conversation."""

    id: str
    conversation_id: str
    role: str
    content: str
    citations: tuple[Citation, ...] = ()
    spoiler_warning: SpoilerWarning | None = None
    used_spoiler_override: bool = False
    overridden_book_ids: tuple[str, ...] = ()
    degraded_error: str | None = None
    created_at: str = ""


class SpoilerPolicyError(PermissionError):
    """Raised when a spoiler override is requested for a STRICT-mode user."""


class PresetProfileError(PermissionError):
    """Raised when attempting to delete a protected built-in preset profile."""


class ConversationOwnershipError(PermissionError):
    """Raised when accessing or posting to a conversation owned by another user profile."""


class ConfigurationError(RuntimeError):
    """Raised when required provider settings (such as GEMINI_API_KEY) are missing."""


class LLMServiceError(RuntimeError):
    """Raised when an upstream LLM or embedding API fails (e.g. 503 high demand or 429 quota)."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
