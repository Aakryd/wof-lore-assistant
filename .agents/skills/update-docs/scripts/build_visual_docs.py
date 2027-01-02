"""Portable pure-Python vector PDF 1.4 & Word (.docx) visual documentation builder.

Tracked inside `.agents/skills/update-docs/scripts/build_visual_docs.py` so `/update-docs`
can regenerate all visual architecture, roadmap, UI, modal, and workflow documents on
any Windows, macOS, or Linux machine without browser or external font dependencies.
"""

from __future__ import annotations

import argparse
import math
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

REPO_ROOT = Path(__file__).resolve().parents[4]
DOCS_DIR = REPO_ROOT / "docs"
MASTER_PDF_PATH = DOCS_DIR / "wof_architecture_roadmap_ui_and_modals.pdf"
PHASE4_DIR = DOCS_DIR / "phase4_design"
PHASE4_PDF_PATH = PHASE4_DIR / "phase4_architecture_and_ui_preview.pdf"
PHASE4_DOCX_PATH = PHASE4_DIR / "phase4_architecture_and_ui_preview.docx"


def detect_version() -> str:
    init_file = REPO_ROOT / "src" / "wof_assistant" / "__init__.py"
    if init_file.is_file():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', init_file.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return "0.4.2"


def _pdf_esc(text: str) -> str:
    replacements = {
        "—": "--",
        "–": "-",
        "→": "->",
        "←": "<-",
        "↔": "<->",
        "·": "|",
        "✓": "[x]",
        "“": '"',
        "”": '"',
        "’": "'",
        "…": "...",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class PdfCanvas:
    """Top-left coordinate wrapper (0,0 = top-left; 612,792 = bottom-right)."""

    W = 612.0
    H = 792.0

    def __init__(self) -> None:
        self.ops: list[str] = []

    def _y(self, top_y: float) -> float:
        return self.H - top_y

    def rect(
        self,
        x: float,
        top_y: float,
        w: float,
        h: float,
        *,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_width: float = 1.0,
    ) -> None:
        by = self.H - (top_y + h)
        self.ops.append("q")
        self.ops.append(f"{line_width:.2f} w")
        if fill is not None:
            self.ops.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke is not None:
            self.ops.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG")
        mode = "B" if (fill and stroke) else ("f" if fill else "S")
        self.ops.append(f"{x:.2f} {by:.2f} {w:.2f} {h:.2f} re {mode}")
        self.ops.append("Q")

    def text(
        self,
        x: float,
        top_y: float,
        content: str,
        *,
        font: str = "F1",
        size: float = 9.0,
        color: tuple[float, float, float] = (0.12, 0.14, 0.18),
    ) -> None:
        by = self._y(top_y)
        self.ops.append("q")
        self.ops.append(f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg")
        self.ops.append(f"BT /{font} {size:.2f} Tf {x:.2f} {by:.2f} Td ({_pdf_esc(content)}) Tj ET")
        self.ops.append("Q")

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: tuple[float, float, float] = (0.35, 0.42, 0.55),
        width: float = 1.1,
        dashed: bool = False,
    ) -> None:
        self.ops.append("q")
        self.ops.append(f"{width:.2f} w")
        if dashed:
            self.ops.append("[3 3] 0 d")
        self.ops.append(f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG")
        self.ops.append(f"{x1:.2f} {self._y(y1):.2f} m {x2:.2f} {self._y(y2):.2f} l S")
        self.ops.append("Q")

    def arrow(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: tuple[float, float, float] = (0.28, 0.35, 0.48),
        width: float = 1.2,
    ) -> None:
        self.line(x1, y1, x2, y2, color=color, width=width)
        angle = math.atan2(y2 - y1, x2 - x1)
        head = 5.2
        a1 = angle + math.pi * 0.82
        a2 = angle - math.pi * 0.82
        hx1, hy1 = x2 + head * math.cos(a1), y2 + head * math.sin(a1)
        hx2, hy2 = x2 + head * math.cos(a2), y2 + head * math.sin(a2)
        self.ops.append("q")
        self.ops.append(f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg")
        self.ops.append(
            f"{x2:.2f} {self._y(y2):.2f} m "
            f"{hx1:.2f} {self._y(hy1):.2f} l "
            f"{hx2:.2f} {self._y(hy2):.2f} l f"
        )
        self.ops.append("Q")

    def box_node(
        self,
        x: float,
        top_y: float,
        w: float,
        h: float,
        lines: list[str],
        *,
        fill: tuple[float, float, float] = (1.0, 1.0, 1.0),
        stroke: tuple[float, float, float] = (0.30, 0.38, 0.54),
        title_color: tuple[float, float, float] = (0.10, 0.13, 0.20),
        body_color: tuple[float, float, float] = (0.28, 0.33, 0.42),
        font_size: float = 7.8,
    ) -> None:
        self.rect(x, top_y, w, h, fill=fill, stroke=stroke, line_width=1.1)
        line_h = font_size + 2.6
        total_h = len(lines) * line_h
        start_y = top_y + (h - total_h) / 2.0 + font_size - 1.0
        for i, ln in enumerate(lines):
            self.text(
                x + 6,
                start_y + i * line_h,
                ln,
                font="F2" if i == 0 else "F1",
                size=font_size if i > 0 else font_size + 0.4,
                color=title_color if i == 0 else body_color,
            )

    def stream_bytes(self) -> bytes:
        return "\n".join(self.ops).encode("latin-1")


def write_pdf(pages: list[PdfCanvas], out_path: Path) -> None:
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_f1 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font_f2 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    font_f3 = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")

    pages_placeholder_idx = add_obj(b"")
    page_ids: list[int] = []

    for canvas in pages:
        stream_data = canvas.stream_bytes()
        content_id = add_obj(
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
            + stream_data
            + b"\nendstream"
        )
        page_dict = (
            f"<< /Type /Page /Parent {pages_placeholder_idx} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_f1} 0 R /F2 {font_f2} 0 R /F3 {font_f3} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("latin-1")
        page_ids.append(add_obj(page_dict))

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_idx - 1] = (
        f"<< /Type /Pages /Kids [{kids_ref}] /Count {len(page_ids)} >>"
    ).encode("latin-1")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_idx} 0 R >>".encode("latin-1"))

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, obj_bytes in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("latin-1"))
        buf.extend(obj_bytes)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(buf))


def _header(c: PdfCanvas, title: str, page: int, total: int, subtitle: str) -> None:
    c.rect(0, 0, 612, 52, fill=(0.08, 0.10, 0.15))
    c.rect(0, 50, 612, 2.5, fill=(0.88, 0.62, 0.24))
    c.text(26, 22, title, font="F2", size=10.6, color=(0.94, 0.68, 0.28))
    c.text(26, 38, subtitle, font="F1", size=8.6, color=(0.76, 0.80, 0.89))
    c.text(534, 30, f"Page {page} / {total}", font="F2", size=8.6, color=(0.88, 0.62, 0.24))


MASTER_TITLE = "WINGS OF FIRE LORE ASSISTANT -- MASTER ARCHITECTURE, UI & MODAL HANDBOOK"
PHASE4_TITLE = "WINGS OF FIRE LORE ASSISTANT -- PHASE 4 DESIGN, MODALS & FLOWCHARTS"


def build_page_roadmap_and_architecture(version: str, test_count: int, total: int = 6) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, MASTER_TITLE, 1, total, "7-Phase Engineering Roadmap, EE-to-AI Concept Bridges & System Architecture")

    c.text(
        26,
        72,
        f"1. Seven-Phase Learning & Build Roadmap (Current Milestone: v{version} -- {test_count} / {test_count} Tests Passing)",
        font="F2",
        size=10.2,
        color=(0.10, 0.13, 0.20),
    )

    phases_row1 = [
        ("PHASE 0 [DONE]", "Dev Env & Package", "src/ layout, .venv, Settings,", "logging, pytest & GitHub", (0.91, 0.98, 0.94), (0.18, 0.56, 0.36)),
        ("PHASE 1 [DONE]", "Catalog & FTS5 Shield", "34 books, GN<->Prose map,", "SQLite+FTS5 & 1-time reveal", (0.91, 0.98, 0.94), (0.18, 0.56, 0.36)),
        ("PHASE 2 [DONE]", "Vectors & Hybrid RAG", "float32 cosine, RRF (k=60),", "Gemini/Ollama & 8 presets", (0.91, 0.98, 0.94), (0.18, 0.56, 0.36)),
        ("PHASE 3 [DONE]", "FastAPI + Red-Team", "REST + SSE, private threads,", "pronoun & offline guards", (0.91, 0.98, 0.94), (0.18, 0.56, 0.36)),
    ]
    phases_row2 = [
        (f"PHASE 4 [DONE v{version}]", "Local Web Chat GUI", "Dark/Light/Tribe CSS tokens,", "<dialog> & Hold+Blur Curtain", (0.91, 0.98, 0.94), (0.18, 0.56, 0.36)),
        ("PHASE 5 [NEXT v0.5.0]", "Evals, Lore & Help/(i)", "34-book summaries, Evals,", "Help/(i) UX & IP compliance", (1.00, 0.97, 0.89), (0.85, 0.55, 0.15)),
        ("PHASE 6 [v1.0.0]", "React+TS & Release", "React + TypeScript v2,", "Mobile PWA & v1.0 release", (0.95, 0.96, 0.99), (0.38, 0.45, 0.60)),
        ("PHASE 7 [Post-1.0]", "Compendium & Hybrids", "Dragon Traits/Abilities Tab", "(Prototype) & Hybrid Designs", (0.95, 0.96, 0.99), (0.38, 0.45, 0.60)),
    ]
    for i, (tag, title, d1, d2, fill_c, stroke_c) in enumerate(phases_row1):
        x = 26 + i * 141
        c.box_node(x, 84, 135, 62, [tag, title, d1, d2], fill=fill_c, stroke=stroke_c, font_size=6.8)
        if i < 3:
            c.arrow(x + 135, 115, x + 141, 115, color=stroke_c)

    for j, (tag, title, d1, d2, fill_c, stroke_c) in enumerate(phases_row2):
        x = 26 + j * 141
        c.box_node(x, 156, 135, 60, [tag, title, d1, d2], fill=fill_c, stroke=stroke_c, font_size=6.8)
        if j < 3:
            c.arrow(x + 135, 186, x + 141, 186, color=stroke_c)

    c.rect(26, 226, 560, 74, fill=(0.96, 0.97, 1.00), stroke=(0.32, 0.44, 0.66), line_width=0.9)
    c.text(34, 240, "Electrical Engineering -> CSE & AI Engineering Mental Model Bridges:", font="F2", size=8.4, color=(0.14, 0.24, 0.44))
    bridges = [
        "* Unit Inner Product (a.b / ||a||||b||)  -->  L2-normalized 768-dim float32 Cosine Similarity (vectors.py)",
        "* Bandpass Pre-Filtering / High SNR      -->  SQL WHERE book_id IN (Allowed) BEFORE BM25 or vector scoring (search.py)",
        "* Multi-Sensor Estimator Fusion          -->  Reciprocal Rank Fusion (BM25 + Semantic Vectors, k=60) (hybrid_search.py)",
        "* Hardware Abstraction Layer & FSMs      -->  LLMClient/EmbeddingProvider Protocols + 5-State Spoiler Curtain FSM",
    ]
    for idx, line in enumerate(bridges):
        c.text(34, 254 + idx * 11, line, font="F1", size=7.4, color=(0.18, 0.22, 0.30))

    c.text(26, 322, "2. Complete API-First System Architecture (All Thin Clients Share One Python Engine)", font="F2", size=10.4, color=(0.10, 0.13, 0.20))
    c.rect(26, 334, 560, 424, fill=(0.98, 0.99, 1.00), stroke=(0.30, 0.38, 0.52), line_width=1.1)

    c.rect(38, 348, 536, 72, fill=(0.94, 0.97, 1.00), stroke=(0.32, 0.48, 0.72), line_width=0.9)
    c.text(46, 361, "TIER 1: USER INTERFACES & THIN CLIENTS", font="F2", size=7.8, color=(0.15, 0.28, 0.50))
    c.box_node(46, 368, 122, 44, ["Terminal CLI / TUI", "cli.py (wof-cli)", "RAG & Inspect modes"], fill=(1, 1, 1), font_size=7.1)
    c.box_node(178, 368, 128, 44, ["Web Chat GUI v1", "GET / (HTML/CSS/JS)", "Desktop & Mobile Wi-Fi"], fill=(1.0, 0.97, 0.90), stroke=(0.84, 0.55, 0.16), font_size=7.1)
    c.box_node(316, 368, 122, 44, ["OpenAPI / Swagger", "GET /docs", "Interactive API bench"], fill=(1, 1, 1), font_size=7.1)
    c.box_node(448, 368, 118, 44, ["Phases 6-7 Clients", "React+TS & Mobile PWA", "Compendium & Hybrids"], fill=(0.95, 0.96, 0.98), stroke=(0.50, 0.55, 0.65), font_size=7.0)

    c.rect(164, 440, 410, 64, fill=(0.97, 0.95, 1.00), stroke=(0.46, 0.36, 0.70), line_width=0.9)
    c.text(172, 453, "TIER 2: FASTAPI REST + SSE SERVICE (api/app.py, schemas.py, main.py)", font="F2", size=7.8, color=(0.30, 0.20, 0.52))
    c.box_node(172, 460, 394, 36, [
        "Routes: GET/HEAD / | /health | /books | /presets | /users | /conversations | POST /chat & /chat/stream",
        "Lock-free LLM SSE + SQLite RLock | Pydantic 422 guards | 403 Preset & Private-Thread Isolation",
    ], fill=(1, 1, 1), stroke=(0.46, 0.36, 0.70), font_size=6.7)

    c.arrow(242, 412, 242, 440)
    c.arrow(377, 412, 377, 440)
    c.arrow(507, 412, 507, 440)

    c.rect(38, 524, 536, 86, fill=(0.94, 0.99, 0.96), stroke=(0.20, 0.55, 0.40), line_width=0.9)
    c.text(46, 537, "TIER 3: CORE DOMAIN, HYBRID SPOILER SHIELD & RAG ENGINE", font="F2", size=7.8, color=(0.12, 0.40, 0.28))
    c.box_node(46, 545, 164, 56, [
        "Catalog & Profile Service",
        "catalog.py | repository.py",
        "34 books, GN<->Prose map,",
        "8 presets & immutable guards",
    ], fill=(1, 1, 1), stroke=(0.20, 0.55, 0.40), font_size=7.0)
    c.box_node(222, 545, 170, 56, [
        "Hybrid Spoiler Search",
        "search.py | hybrid_search.py",
        "SQL book pre-filter, BM25 +",
        "Cosine RRF & blind locked peek",
    ], fill=(1, 1, 1), stroke=(0.20, 0.55, 0.40), font_size=7.0)
    c.box_node(404, 545, 162, 56, [
        "Grounded RAG Orchestrator",
        "rag.py",
        "Pronoun clarify/carry, safe",
        "history filter & 0-hit gate",
    ], fill=(1, 1, 1), stroke=(0.20, 0.55, 0.40), font_size=7.0)

    c.arrow(107, 412, 107, 524)
    c.arrow(242, 504, 242, 524)
    c.arrow(485, 504, 485, 524)
    c.arrow(404, 573, 392, 573)

    c.box_node(38, 634, 272, 110, [
        "TIER 4A: UNIFIED SQLITE WAL STORAGE (db.py, vectors.py)",
        "* Single atomic file: data/wof_lore.db (WAL + busy_timeout=5000)",
        "* Relational: books, users, user_unlocked_books",
        "* Lore + Search: lore_entries + trigger-synced lore_entries_fts",
        "* Vector Store: lore_embeddings (float32 blobs + SHA-256 sync)",
        "* Multi-Turn Chat: conversations + messages (ON DELETE CASCADE)",
    ], fill=(0.99, 0.97, 0.93), stroke=(0.60, 0.45, 0.22), font_size=7.1)

    c.box_node(324, 634, 250, 110, [
        "TIER 4B: PLUGGABLE AI PROVIDERS (providers.py)",
        "* Cloud Default: Google Gemini API (google-genai SDK)",
        "  - LLM: gemini-3.5-flash-lite (sync + SSE stream)",
        "  - Vectors: gemini-embedding-001 (768-dim Matryoshka)",
        "* Local GPU/CPU Option: Ollama (llama3.2 + nomic-embed-text)",
        "* Offline Fallback: LocalHashEmbeddingProvider + SQLite FTS5",
    ], fill=(0.96, 0.96, 1.00), stroke=(0.38, 0.38, 0.68), font_size=7.1)

    c.arrow(128, 601, 128, 634)
    c.arrow(265, 601, 265, 634)
    c.arrow(350, 601, 350, 634)
    c.arrow(485, 601, 485, 634)
    return c


def build_page_schema_and_spoiler_workflow(total: int = 6) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, MASTER_TITLE, 2, total, "Database Entity-Relationship (ER) Schema & Defense-in-Depth Spoiler Workflow")

    c.text(26, 72, "1. Unified SQLite WAL Relational + FTS5 + Float32 Vector Schema (db.py)", font="F2", size=10.3, color=(0.10, 0.13, 0.20))
    c.rect(26, 82, 560, 266, fill=(0.99, 0.98, 0.96), stroke=(0.58, 0.45, 0.25), line_width=1.0)

    c.box_node(38, 96, 156, 72, [
        "books (34 canonical rows)",
        "PK id (main_01..gn_darkstalker)",
        "title | series_group | book_number",
        "release_year | reading_order",
        "FK adapts_book_id -> books.id",
    ], fill=(1, 1, 1), stroke=(0.55, 0.42, 0.22), font_size=6.9)
    c.box_node(224, 96, 162, 72, [
        "user_unlocked_books",
        "PK,FK user_id -> users.id",
        "PK,FK book_id -> books.id",
        "(ON DELETE CASCADE)",
        "Exact non-linear reading set",
    ], fill=(1, 1, 1), stroke=(0.55, 0.42, 0.22), font_size=6.9)
    c.box_node(414, 96, 160, 72, [
        "users (6 presets + custom)",
        "PK id (^[A-Za-z0-9_-]{1,64}$)",
        "display_name | description",
        "spoiler_mode (warn | strict)",
        "is_preset (1 = immutable)",
    ], fill=(1, 1, 1), stroke=(0.55, 0.42, 0.22), font_size=6.9)

    c.arrow(224, 132, 194, 132)
    c.arrow(386, 132, 414, 132)

    c.box_node(38, 190, 166, 76, [
        "lore_entries",
        "PK id | FK book_id -> books.id",
        "chapter | title | content",
        "entity_tags_json | entity_tags_text",
        "Triggers: AFTER INS / UPD / DEL",
    ], fill=(1, 1, 1), stroke=(0.22, 0.52, 0.38), font_size=6.9)
    c.box_node(38, 282, 166, 56, [
        "lore_entries_fts (FTS5 Virtual)",
        "porter unicode61 tokenizer",
        "Weighted BM25 (2.0, 1.0, 1.5)",
    ], fill=(0.93, 0.99, 0.95), stroke=(0.22, 0.52, 0.38), font_size=6.9)
    c.box_node(224, 190, 162, 76, [
        "lore_embeddings (Vector Store)",
        "PK,FK entry_id -> lore_entries.id",
        "model_name | dimensions (768)",
        "content_hash (SHA-256 sync)",
        "vector_blob (L2 float32 bytes)",
    ], fill=(0.95, 0.97, 1.00), stroke=(0.30, 0.45, 0.70), font_size=6.9)
    c.box_node(414, 190, 160, 62, [
        "conversations (Private Threads)",
        "PK id | FK user_id -> users.id",
        "title | created_at | updated_at",
        "Created lazily on turn complete",
    ], fill=(1, 1, 1), stroke=(0.45, 0.36, 0.68), font_size=6.9)
    c.box_node(224, 276, 350, 62, [
        "messages (Multi-Turn History & Override Audit Metadata)",
        "PK id | FK conversation_id -> conversations.id (ON DELETE CASCADE) | role (user | assistant)",
        "content | citations_json | spoiler_warning_json | used_spoiler_override | overridden_book_ids_json",
    ], fill=(0.97, 0.96, 1.00), stroke=(0.45, 0.36, 0.68), font_size=6.9)

    c.arrow(116, 190, 116, 168)
    c.arrow(116, 266, 116, 282)
    c.arrow(224, 228, 204, 228)
    c.arrow(494, 190, 494, 168)
    c.arrow(494, 276, 494, 252)

    c.text(26, 370, "2. Defense-in-Depth Spoiler Shield & Conversational Retrieval Workflow", font="F2", size=10.3, color=(0.10, 0.13, 0.20))
    c.rect(26, 380, 560, 376, fill=(0.96, 0.98, 1.00), stroke=(0.30, 0.42, 0.62), line_width=1.0)

    steps = [
        (40, 396, 250, 52, ["Step 1: Request & STRICT Policy Gate", "Check user_id, book_ids & thread ownership (403).", "If override requested in STRICT mode -> 403 block."], (1, 1, 1), (0.45, 0.36, 0.68)),
        (320, 396, 252, 52, ["Step 2: Safe Multi-Turn History Filter", "Exclude prior one-time spoiler overrides AND any", "earlier turn citing books re-locked on downgrade."], (1, 1, 1), (0.45, 0.36, 0.68)),
        (40, 468, 250, 58, ["Step 3: Multi-Turn Pronoun Resolution", "Pronoun ('her'/'him') with 1 safe entity -> Carry entity.", "0 or 2+ entities ('Clay, Peril, Scarlet') -> Ask to clarify!"], (1.0, 0.98, 0.91), (0.82, 0.54, 0.16)),
        (320, 468, 252, 58, ["Step 4: Effective Book Horizon Expansion", "Bidirectional Graphic Novel <-> Prose equivalence", "(e.g. gn_01..gn_05 unlocks main_01..main_05 lore)."], (1, 1, 1), (0.22, 0.55, 0.42)),
        (40, 546, 250, 62, ["Step 5A: SQL Pre-Filtered Hybrid RRF", "WHERE book_id IN (Allowed) on FTS5 BM25 & vectors.", "Disambiguates 'hope'/'sky'/'blue' & singular '*wing'."], (0.93, 0.99, 0.95), (0.22, 0.55, 0.42)),
        (320, 546, 252, 62, ["Step 5B: Locked-Book & Explicit Ref Peek", "SELECT book_id, COUNT(*) + 'Book 11'/Arc/Title refs.", "Phrase-exact royal anchors ('Queen Scarlet' -> 2 books)."], (1.0, 0.97, 0.90), (0.82, 0.54, 0.16)),
        (40, 628, 250, 54, ["Step 6A: 0-Hit & Offline Safety Nets", "0 unlocked hits -> Skip LLM (0% pretraining leak!).", "Wi-Fi drop / HTTP 503 -> Local SQLite FTS5 passages."], (1.0, 0.95, 0.94), (0.78, 0.32, 0.28)),
        (320, 628, 252, 54, ["Step 6B: Grounded <lore_context> Stream", "Gemini answers strictly from unlocked context tags", "with inline [Book Title, Chapter] source citations."], (1, 1, 1), (0.28, 0.46, 0.72)),
    ]
    for x, y, w, h, lines, fc, sc in steps:
        c.box_node(x, y, w, h, lines, fill=fc, stroke=sc, font_size=7.0)

    c.arrow(290, 422, 320, 422)
    c.line(446, 448, 446, 458)
    c.line(446, 458, 165, 458)
    c.arrow(165, 458, 165, 468)
    c.arrow(290, 497, 320, 497)
    c.line(446, 526, 446, 536)
    c.line(446, 536, 165, 536)
    c.arrow(165, 536, 165, 546)
    c.arrow(446, 526, 446, 546)
    c.arrow(165, 608, 165, 628)
    c.line(225, 608, 225, 618)
    c.line(225, 618, 390, 618)
    c.arrow(390, 618, 390, 628)

    c.box_node(40, 698, 532, 46, [
        "Step 7: Stateless One-Time Override Isolation",
        "Holding the Web Curtain Seal (or typing uppercase 'Y' in CLI) re-queries with override_book_ids for THAT turn only.",
        "Saved UserProfile reading progress is NEVER mutated, and Turn N+1 returns immediately to spoiler-safe filtering.",
    ], fill=(0.94, 0.96, 1.00), stroke=(0.28, 0.42, 0.66), font_size=7.0)
    c.arrow(165, 682, 165, 698)
    c.arrow(446, 682, 446, 698)
    return c


def build_page_ui_preview(header_title: str, page_num: int, total: int) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, header_title, page_num, total, "Visual UI Preview: Desktop Dark Obsidian Layout, Hold-to-Unseal Curtain & Theme Tokens")

    c.text(28, 72, "1. Full Web Application Layout Preview (Default Dark Mode: NightWing Obsidian)", font="F2", size=10.5, color=(0.10, 0.13, 0.20))
    c.text(28, 86, "Served at http://127.0.0.1:8000/ (Desktop & Mobile Wi-Fi) with zero external build dependencies.", font="F1", size=8.5, color=(0.32, 0.37, 0.46))

    wx, wy, ww, wh = 28, 98, 556, 368
    c.rect(wx, wy, ww, wh, fill=(0.06, 0.07, 0.10), stroke=(0.24, 0.29, 0.40), line_width=1.4)
    c.rect(wx, wy, ww, 22, fill=(0.11, 0.13, 0.19), stroke=(0.20, 0.24, 0.34), line_width=0.8)
    c.rect(wx + 10, wy + 7, 7, 7, fill=(0.90, 0.43, 0.32))
    c.rect(wx + 22, wy + 7, 7, 7, fill=(0.95, 0.72, 0.25))
    c.rect(wx + 34, wy + 7, 7, 7, fill=(0.32, 0.72, 0.53))
    c.rect(wx + 60, wy + 4, 240, 14, fill=(0.07, 0.08, 0.12), stroke=(0.22, 0.27, 0.38), line_width=0.6)
    c.text(wx + 68, wy + 14, "http://127.0.0.1:8000/   (or LAN IP on mobile)", font="F3", size=7.2, color=(0.68, 0.74, 0.86))

    sx, sy, sw, sh = wx, wy + 22, 162, wh - 22
    c.rect(sx, sy, sw, sh, fill=(0.09, 0.11, 0.15), stroke=(0.20, 0.24, 0.34), line_width=0.8)
    c.text(sx + 10, sy + 18, "WINGS OF FIRE", font="F2", size=9.2, color=(0.88, 0.62, 0.24))
    c.text(sx + 10, sy + 29, "Spoiler-Safe Lore Assistant", font="F1", size=7.0, color=(0.62, 0.67, 0.78))

    c.rect(sx + 8, sy + 38, sw - 16, 86, fill=(0.12, 0.15, 0.21), stroke=(0.22, 0.27, 0.38), line_width=0.8)
    c.text(sx + 14, sy + 50, "READER PROFILE", font="F2", size=6.5, color=(0.62, 0.67, 0.78))
    c.text(sx + 92, sy + 50, "PRESET | LOCKED", font="F3", size=5.8, color=(0.88, 0.62, 0.24))
    c.rect(sx + 14, sy + 56, sw - 28, 17, fill=(0.16, 0.19, 0.27), stroke=(0.28, 0.34, 0.48), line_width=0.7)
    c.text(sx + 18, sy + 67, "[preset] Book 1 Reader (1)", font="F2", size=6.8, color=(0.94, 0.95, 0.98))
    c.text(sx + 14, sy + 84, "Finished Book 1 only; warns", font="F1", size=6.5, color=(0.64, 0.69, 0.80))
    c.text(sx + 14, sy + 93, "before spoiling later books.", font="F1", size=6.5, color=(0.64, 0.69, 0.80))
    c.rect(sx + 14, sy + 101, 56, 16, fill=(0.16, 0.19, 0.27), stroke=(0.28, 0.34, 0.48), line_width=0.6)
    c.text(sx + 25, sy + 112, "+ New", font="F2", size=6.6, color=(0.92, 0.94, 0.98))
    c.rect(sx + 74, sy + 101, 74, 16, fill=(0.16, 0.19, 0.27), stroke=(0.28, 0.34, 0.48), line_width=0.6)
    c.text(sx + 82, sy + 112, "Clone Preset", font="F2", size=6.6, color=(0.92, 0.94, 0.98))

    c.text(sx + 10, sy + 140, "PRIVATE THREADS", font="F2", size=6.6, color=(0.62, 0.67, 0.78))
    c.rect(sx + 98, sy + 131, 56, 14, fill=(0.88, 0.62, 0.24))
    c.text(sx + 103, sy + 141, "+ New Chat", font="F2", size=6.4, color=(0.08, 0.07, 0.04))
    c.rect(sx + 8, sy + 150, sw - 16, 22, fill=(0.16, 0.19, 0.27), stroke=(0.88, 0.62, 0.24), line_width=1.0)
    c.text(sx + 14, sy + 164, "Tell me about Sunny", font="F2", size=7.0, color=(0.95, 0.96, 0.99))
    c.rect(sx + 8, sy + 177, sw - 16, 22, fill=(0.11, 0.13, 0.19), stroke=(0.22, 0.27, 0.38), line_width=0.7)
    c.text(sx + 14, sy + 191, "Clay, Peril & Queen Scarlet", font="F1", size=6.8, color=(0.74, 0.79, 0.88))

    mx, my, mw = sx + sw, sy, ww - sw
    c.rect(mx, my, mw, 28, fill=(0.12, 0.15, 0.21), stroke=(0.20, 0.24, 0.34), line_width=0.8)
    c.rect(mx + 10, my + 6, 148, 16, fill=(0.16, 0.19, 0.27), stroke=(0.26, 0.32, 0.45), line_width=0.6)
    c.text(mx + 16, my + 17, "1 / 34 Books (Eff: 2) | Warn & Confirm", font="F1", size=6.5, color=(0.90, 0.93, 0.98))
    c.rect(mx + 164, my + 6, 110, 16, fill=(0.16, 0.19, 0.27), stroke=(0.26, 0.32, 0.45), line_width=0.6)
    c.rect(mx + 170, my + 11, 5, 5, fill=(0.32, 0.72, 0.53))
    c.text(mx + 179, my + 17, "Gemini 3.5 | Hybrid RRF", font="F1", size=6.4, color=(0.90, 0.93, 0.98))
    c.rect(mx + 282, my + 6, 102, 16, fill=(0.16, 0.19, 0.27), stroke=(0.88, 0.62, 0.24), line_width=0.7)
    c.text(mx + 288, my + 17, "Theme: Dark (Obsidian)", font="F2", size=6.4, color=(0.94, 0.75, 0.38))

    c.rect(mx + 215, my + 38, 165, 24, fill=(0.88, 0.62, 0.24))
    c.text(mx + 226, my + 53, "Tell me about Sunny", font="F2", size=8.0, color=(0.08, 0.06, 0.03))

    ax, ay, aw, ah = mx + 12, my + 70, mw - 24, 224
    c.rect(ax, ay, aw, ah, fill=(0.12, 0.15, 0.21), stroke=(0.24, 0.29, 0.42), line_width=0.9)
    c.text(ax + 10, ay + 15, "Lore Scholar", font="F2", size=7.8, color=(0.88, 0.62, 0.24))
    c.rect(ax + 210, ay + 5, 150, 14, fill=(0.16, 0.19, 0.27), stroke=(0.26, 0.32, 0.45), line_width=0.6)
    c.text(ax + 216, ay + 15, "[The Dragonet Prophecy, Ch. 1-5]", font="F3", size=6.4, color=(0.75, 0.80, 0.90))
    c.text(ax + 10, ay + 31, "In Book 1, Sunny is raised under the mountain alongside Clay, Tsunami, Glory, and Starflight.", font="F1", size=7.4, color=(0.92, 0.94, 0.98))
    c.text(ax + 10, ay + 42, "Unlike typical SandWings, she has golden scales, green eyes, and lacks a venomous tail barb--", font="F1", size=7.4, color=(0.92, 0.94, 0.98))
    c.text(ax + 10, ay + 53, "leaving her true parentage unknown as of Book 1.", font="F1", size=7.4, color=(0.92, 0.94, 0.98))

    cx, cy, cw, ch = ax + 10, ay + 64, aw - 20, 148
    c.rect(cx, cy, cw, ch, fill=(0.16, 0.15, 0.14), stroke=(0.88, 0.62, 0.24), line_width=1.0)
    c.rect(cx + 8, cy + 8, cw - 16, 26, fill=(0.13, 0.14, 0.18), stroke=(0.24, 0.27, 0.35), line_width=0.5)
    c.text(cx + 14, cy + 19, "FROSTED CURTAIN PREVIEW (BLURRED IN CSS: filter: blur(5px))", font="F2", size=6.4, color=(0.56, 0.60, 0.70))
    c.text(cx + 14, cy + 29, "Shielded canon passages (2 matches) exist in Book 5: The Brightest Night & Legends: Darkstalker...", font="F1", size=6.3, color=(0.45, 0.49, 0.58))
    c.text(cx + 8, cy + 48, "Spoiler Shield Curtain -- Toggle which locked books to reveal for THIS question only:", font="F2", size=7.1, color=(0.96, 0.66, 0.38))

    c.rect(cx + 8, cy + 56, 150, 18, fill=(0.88, 0.62, 0.24))
    c.text(cx + 14, cy + 68, "[x] Book 5: The Brightest Night", font="F2", size=6.9, color=(0.08, 0.06, 0.03))
    c.rect(cx + 164, cy + 56, 132, 18, fill=(0.88, 0.62, 0.24))
    c.text(cx + 170, cy + 68, "[x] Legends: Darkstalker", font="F2", size=6.9, color=(0.08, 0.06, 0.03))

    hb_x, hb_y, hb_w, hb_h = cx + 8, cy + 82, cw - 16, 26
    c.rect(hb_x, hb_y, hb_w, hb_h, fill=(0.11, 0.13, 0.19), stroke=(0.88, 0.62, 0.24), line_width=1.1)
    c.rect(hb_x + 1, hb_y + 1, hb_w * 0.44, hb_h - 2, fill=(0.42, 0.33, 0.16))
    c.text(hb_x + 42, hb_y + 16, "Press & Hold 1.1s to Unseal Curtain (2 books | Releasing early cancels!)", font="F2", size=7.3, color=(0.96, 0.97, 0.99))
    c.text(cx + 8, cy + 123, "Why #2 + #3 works: Impossible to fat-finger while scrolling on a phone, lets you uncheck", font="F1", size=6.7, color=(0.74, 0.78, 0.86))
    c.text(cx + 8, cy + 134, "later books you don't want spoiled, and adds a 1-click 'Re-Blur Curtain' button after unsealing.", font="F1", size=6.7, color=(0.74, 0.78, 0.86))

    fy = wy + wh - 36
    c.rect(mx, fy, mw, 36, fill=(0.12, 0.15, 0.21), stroke=(0.20, 0.24, 0.34), line_width=0.8)
    c.rect(mx + 10, fy + 7, mw - 86, 22, fill=(0.16, 0.19, 0.27), stroke=(0.26, 0.32, 0.45), line_width=0.7)
    c.text(mx + 16, fy + 21, "Ask a Wings of Fire lore question (Enter to send)...", font="F1", size=7.1, color=(0.60, 0.65, 0.76))
    c.rect(mx + mw - 70, fy + 7, 60, 22, fill=(0.88, 0.62, 0.24))
    c.text(mx + mw - 58, fy + 21, "Ask Lore", font="F2", size=7.3, color=(0.08, 0.06, 0.03))

    c.text(28, 488, "2. Post-Unseal Re-Blur State & Extensible Multi-Theme Token Palettes", font="F2", size=10.5, color=(0.10, 0.13, 0.20))
    c.rect(28, 500, 270, 130, fill=(0.12, 0.15, 0.21), stroke=(0.88, 0.62, 0.24), line_width=1.1)
    c.text(38, 517, "After 1.1s Hold: Unsealed + Re-Blurrable", font="F2", size=8.6, color=(0.94, 0.68, 0.28))
    c.rect(210, 507, 80, 16, fill=(0.18, 0.22, 0.31), stroke=(0.35, 0.42, 0.56), line_width=0.7)
    c.text(217, 518, "Re-Blur Curtain", font="F2", size=6.8, color=(0.94, 0.95, 0.98))
    c.text(38, 536, "[The Brightest Night, Ch. 10-28] [SPOILER]", font="F3", size=6.9, color=(0.96, 0.66, 0.38))
    c.text(38, 548, "Sunny is a SandWing-NightWing hybrid: daughter of", font="F1", size=7.4, color=(0.92, 0.94, 0.98))
    c.text(38, 559, "Queen Thorn and NightWing animus Stonemover.", font="F1", size=7.4, color=(0.92, 0.94, 0.98))
    c.text(38, 578, "* Saved profile stays at Book 1 (stateless override).", font="F1", size=7.1, color=(0.68, 0.75, 0.86))
    c.text(38, 590, "* Next turn excludes this spoiler from LLM history.", font="F1", size=7.1, color=(0.68, 0.75, 0.86))
    c.text(38, 602, "* Re-Blur toggles CSS blur locally (0 extra API calls).", font="F1", size=7.1, color=(0.68, 0.75, 0.86))
    c.text(38, 614, "* Reopening old threads starts past reveals blurred.", font="F1", size=7.1, color=(0.68, 0.75, 0.86))

    c.rect(314, 500, 270, 130, fill=(0.98, 0.96, 0.93), stroke=(0.75, 0.68, 0.56), line_width=1.1)
    c.text(324, 517, "Light Mode (SandWing Parchment) & Tribe Tokens", font="F2", size=8.5, color=(0.45, 0.25, 0.07))
    c.text(324, 533, "Every color uses semantic CSS variables on <html data-theme>:", font="F1", size=7.2, color=(0.25, 0.21, 0.16))
    swatches = [
        (324, 544, (0.08, 0.10, 0.15), (0.88, 0.62, 0.24), "dark (Default)", "NightWing Obsidian + Amber"),
        (324, 565, (0.98, 0.96, 0.93), (0.71, 0.40, 0.11), "light", "SandWing Parchment + Bronze"),
        (324, 586, (0.04, 0.15, 0.23), (0.18, 0.77, 0.71), "seawing", "Deep Sea + Bioluminescent Teal"),
        (324, 607, (0.06, 0.16, 0.13), (0.32, 0.72, 0.53), "rainwing", "Rainforest Canopy + Emerald"),
    ]
    for sx_i, sy_i, bg_c, ac_c, key_lbl, desc_lbl in swatches:
        c.rect(sx_i, sy_i, 16, 14, fill=bg_c, stroke=(0.45, 0.45, 0.45), line_width=0.6)
        c.rect(sx_i + 18, sy_i, 10, 14, fill=ac_c, stroke=(0.45, 0.45, 0.45), line_width=0.6)
        c.text(sx_i + 34, sy_i + 10, f"{key_lbl}: {desc_lbl}", font="F2", size=7.1, color=(0.18, 0.15, 0.11))

    c.rect(28, 646, 556, 108, fill=(0.95, 0.97, 1.00), stroke=(0.30, 0.42, 0.62), line_width=1.0)
    c.text(38, 663, "3. Key Interactive Features Included in Phase 4", font="F2", size=9.2, color=(0.12, 0.20, 0.36))
    bullets = [
        "1. Profile & Book-Picker Modal (<dialog>): Switch profiles, clone protected [preset] profiles into editable [custom] copies,",
        "   load any of the 8 presets, or toggle individual books/groups across all 34 Wings of Fire publications.",
        "2. Private Per-Profile Threads: Conversations are strictly isolated per profile (403 cross-profile guard) with dynamic",
        "   self-redaction if a profile later downgrades its unlocked books or switches to Strict Shield mode.",
        "3. Live SSE Token Streaming + Offline Resilience: Streams real-time tokens from POST /chat/stream via ReadableStream,",
        "   prompts for clarification on ambiguous pronouns, and degrades gracefully to local SQLite FTS5 if Wi-Fi drops.",
    ]
    for idx, b_line in enumerate(bullets):
        c.text(38, 680 + idx * 12, b_line, font="F1", size=7.6, color=(0.18, 0.23, 0.32))
    return c


def build_page_modals_and_mobile(header_title: str, page_num: int, total: int) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, header_title, page_num, total, "Visual Previews of All Modals (<dialog>), Mobile Slide-Over Drawer & Special UI States")

    c.text(26, 70, "1. Modal Preview A: Custom Reader Profile & 34-Book Horizon Picker (<dialog id='profileDialog'>)", font="F2", size=10.0, color=(0.10, 0.13, 0.20))
    c.text(26, 83, "Opens on '+ New', 'Edit Books' (custom), or 'Clone Preset' (read-only presets). Supports Esc & backdrop click to close.", font="F1", size=8.1, color=(0.32, 0.37, 0.46))

    c.rect(26, 92, 560, 326, fill=(0.06, 0.08, 0.12), stroke=(0.24, 0.30, 0.42), line_width=1.1)
    mx, my, mw, mh = 54, 104, 504, 302
    c.rect(mx, my, mw, mh, fill=(0.12, 0.15, 0.21), stroke=(0.88, 0.62, 0.24), line_width=1.2)
    c.rect(mx, my, mw, 26, fill=(0.10, 0.12, 0.17), stroke=(0.22, 0.27, 0.38), line_width=0.7)
    c.text(mx + 12, my + 17, "Create / Edit Custom Reader Profile", font="F2", size=9.0, color=(0.94, 0.68, 0.28))
    c.rect(mx + mw - 26, my + 5, 16, 16, fill=(0.16, 0.19, 0.27), stroke=(0.30, 0.36, 0.48), line_width=0.6)
    c.text(mx + mw - 21, my + 16, "X", font="F2", size=7.2, color=(0.88, 0.90, 0.95))

    c.text(mx + 12, my + 40, "Profile Display Name", font="F2", size=7.0, color=(0.82, 0.86, 0.94))
    c.rect(mx + 12, my + 45, 228, 19, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.7)
    c.text(mx + 18, my + 57, "Dakota -- Main Arcs 1-4 + Darkstalker", font="F1", size=7.1, color=(0.95, 0.96, 0.99))

    c.text(mx + 252, my + 40, "Spoiler Shield Mode", font="F2", size=7.0, color=(0.82, 0.86, 0.94))
    c.rect(mx + 252, my + 45, 240, 19, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.7)
    c.text(mx + 258, my + 57, "Warn & Confirm (Frosted Curtain + Hold)  [v]", font="F1", size=7.0, color=(0.95, 0.96, 0.99))

    c.text(mx + 12, my + 77, "Brief Description (Optional -- leave blank to auto-summarize selected books)", font="F2", size=6.9, color=(0.82, 0.86, 0.94))
    c.rect(mx + 12, my + 82, 480, 18, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.7)
    c.text(mx + 18, my + 94, "Auto-generated: Main Arcs 1-4 + 1 Legend", font="F1", size=6.9, color=(0.64, 0.70, 0.82))

    c.rect(mx + 12, my + 107, 480, 24, fill=(0.09, 0.11, 0.15), stroke=(0.24, 0.29, 0.40), line_width=0.7)
    c.rect(mx + 18, my + 111, 192, 16, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.6)
    c.text(mx + 24, my + 122, "All Main Arcs 1-4 Only (16)   [v]", font="F1", size=6.7, color=(0.92, 0.94, 0.98))
    c.rect(mx + 216, my + 111, 68, 16, fill=(0.18, 0.22, 0.32), stroke=(0.32, 0.39, 0.54), line_width=0.6)
    c.text(mx + 224, my + 122, "Load Preset", font="F2", size=6.6, color=(0.92, 0.94, 0.98))
    c.rect(mx + 290, my + 111, 56, 16, fill=(0.18, 0.22, 0.32), stroke=(0.32, 0.39, 0.54), line_width=0.6)
    c.text(mx + 299, my + 122, "Clear All", font="F2", size=6.6, color=(0.92, 0.94, 0.98))
    c.text(mx + 356, my + 122, "17 / 34 (27 effective)", font="F2", size=7.1, color=(0.94, 0.68, 0.28))

    c.rect(mx + 12, my + 137, 235, 124, fill=(0.09, 0.11, 0.15), stroke=(0.24, 0.29, 0.40), line_width=0.7)
    c.text(mx + 18, my + 150, "Arc 1 -- Dragonet Prophecy (1-5)", font="F2", size=7.0, color=(0.94, 0.68, 0.28))
    c.rect(mx + 178, my + 141, 62, 13, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.5)
    c.text(mx + 182, my + 150, "Uncheck Group", font="F1", size=5.8, color=(0.86, 0.89, 0.95))
    for bi, btxt in enumerate([
        "[x] Book 1: The Dragonet Prophecy",
        "[x] Book 2: The Lost Heir",
        "[x] Book 3: The Hidden Kingdom",
        "[x] Book 4: The Dark Secret",
        "[x] Book 5: The Brightest Night",
    ]):
        c.text(mx + 20, my + 167 + bi * 17, btxt, font="F1", size=6.9, color=(0.90, 0.93, 0.98))

    c.rect(mx + 257, my + 137, 235, 124, fill=(0.09, 0.11, 0.15), stroke=(0.24, 0.29, 0.40), line_width=0.7)
    c.text(mx + 263, my + 150, "Arc 4, Legends, Winglets & GNs", font="F2", size=7.0, color=(0.94, 0.68, 0.28))
    c.rect(mx + 426, my + 141, 58, 13, fill=(0.16, 0.20, 0.28), stroke=(0.28, 0.35, 0.48), line_width=0.5)
    c.text(mx + 432, my + 150, "Select Group", font="F1", size=5.8, color=(0.86, 0.89, 0.95))
    for bi, btxt in enumerate([
        "[x] Book 16: The Hybrid Prince (Arc 4)",
        "[x] Legends: Darkstalker",
        "[ ] Legends: Dragonslayer",
        "[ ] Winglets #1-#5 (Prisoners..Hero)",
        "[ ] A Guide to the Dragon World / GNs",
    ]):
        col = (0.90, 0.93, 0.98) if btxt.startswith("[x]") else (0.58, 0.64, 0.75)
        c.text(mx + 265, my + 167 + bi * 17, btxt, font="F1", size=6.9, color=col)

    c.rect(mx, my + mh - 32, mw, 32, fill=(0.10, 0.12, 0.17), stroke=(0.22, 0.27, 0.38), line_width=0.7)
    c.rect(mx + mw - 148, my + mh - 25, 58, 18, fill=(0.18, 0.22, 0.31), stroke=(0.32, 0.39, 0.52), line_width=0.6)
    c.text(mx + mw - 133, my + mh - 13, "Cancel", font="F2", size=7.1, color=(0.92, 0.94, 0.98))
    c.rect(mx + mw - 82, my + mh - 25, 70, 18, fill=(0.88, 0.62, 0.24))
    c.text(mx + mw - 69, my + mh - 13, "Save Profile", font="F2", size=7.1, color=(0.08, 0.06, 0.03))

    c.text(26, 438, "2. Modal Preview B: Delete Confirmation (<dialog>)", font="F2", size=9.5, color=(0.10, 0.13, 0.20))
    c.rect(26, 448, 268, 132, fill=(0.12, 0.15, 0.21), stroke=(0.90, 0.43, 0.32), line_width=1.1)
    c.rect(26, 448, 268, 24, fill=(0.10, 0.12, 0.17), stroke=(0.22, 0.27, 0.38), line_width=0.6)
    c.text(36, 463, "Confirm Delete (<dialog id='confirmDialog'>)", font="F2", size=8.0, color=(0.94, 0.68, 0.28))
    c.text(36, 486, "Permanently delete custom profile 'Dakota -- Main Arcs'", font="F1", size=7.2, color=(0.88, 0.91, 0.97))
    c.text(36, 498, "and its private chat threads? (Preset profiles are", font="F1", size=7.2, color=(0.88, 0.91, 0.97))
    c.text(36, 510, "read-only and hide the Delete button completely.)", font="F1", size=7.2, color=(0.64, 0.70, 0.82))
    c.rect(114, 548, 74, 20, fill=(0.18, 0.22, 0.31), stroke=(0.88, 0.62, 0.24), line_width=0.9)
    c.text(124, 561, "Cancel (Focus)", font="F2", size=6.9, color=(0.95, 0.96, 0.99))
    c.rect(196, 548, 88, 20, fill=(0.90, 0.43, 0.32))
    c.text(204, 561, "Delete Permanently", font="F2", size=6.9, color=(1.0, 1.0, 1.0))

    c.text(312, 438, "3. Mobile Phone Format (<= 768px Slide-Over Drawer)", font="F2", size=9.5, color=(0.10, 0.13, 0.20))
    px, py, pw, ph = 312, 448, 274, 298
    c.rect(px, py, pw, ph, fill=(0.06, 0.07, 0.10), stroke=(0.24, 0.30, 0.42), line_width=1.2)
    c.rect(px, py, pw, 24, fill=(0.12, 0.15, 0.21), stroke=(0.22, 0.27, 0.38), line_width=0.6)
    c.rect(px + 8, py + 4, 58, 16, fill=(0.18, 0.22, 0.31), stroke=(0.88, 0.62, 0.24), line_width=0.7)
    c.text(px + 13, py + 15, "[=] Profiles", font="F2", size=6.6, color=(0.94, 0.72, 0.32))
    c.text(px + 74, py + 15, "1/34 Books | Dark [v]", font="F1", size=6.7, color=(0.84, 0.88, 0.95))

    dw = 168
    c.rect(px, py + 24, dw, ph - 24, fill=(0.10, 0.12, 0.17), stroke=(0.88, 0.62, 0.24), line_width=0.9)
    c.text(px + 10, py + 42, "WINGS OF FIRE", font="F2", size=7.8, color=(0.88, 0.62, 0.24))
    c.text(px + dw - 20, py + 42, "[X]", font="F2", size=7.2, color=(0.80, 0.84, 0.92))
    c.rect(px + 8, py + 52, dw - 16, 48, fill=(0.14, 0.17, 0.24), stroke=(0.26, 0.32, 0.44), line_width=0.6)
    c.text(px + 14, py + 66, "[preset] Book 1 Reader", font="F2", size=6.7, color=(0.95, 0.96, 0.99))
    c.text(px + 14, py + 80, "[+ New]   [Clone Preset]", font="F1", size=6.4, color=(0.88, 0.62, 0.24))
    c.text(px + 10, py + 118, "PRIVATE THREADS (+ New)", font="F2", size=6.4, color=(0.64, 0.70, 0.82))
    c.rect(px + 8, py + 125, dw - 16, 20, fill=(0.16, 0.20, 0.28), stroke=(0.88, 0.62, 0.24), line_width=0.7)
    c.text(px + 14, py + 138, "Tell me about Sunny", font="F2", size=6.6, color=(0.95, 0.96, 0.99))
    c.text(px + 10, py + 170, "* Slides smoothly via CSS", font="F1", size=6.4, color=(0.68, 0.74, 0.85))
    c.text(px + 10, py + 181, "  transform: translateX(0)", font="F1", size=6.4, color=(0.68, 0.74, 0.85))
    c.text(px + 10, py + 195, "* Tap dark backdrop on", font="F1", size=6.4, color=(0.68, 0.74, 0.85))
    c.text(px + 10, py + 206, "  right to dismiss drawer", font="F1", size=6.4, color=(0.68, 0.74, 0.85))
    c.text(px + 10, py + 220, "* 100dvh + 16px mobile inputs", font="F1", size=6.4, color=(0.68, 0.74, 0.85))
    c.text(px + 10, py + 231, "  prevent iOS viewport zoom", font="F1", size=6.4, color=(0.68, 0.74, 0.85))

    c.text(px + dw + 10, py + 66, "(Dimmed", font="F1", size=6.8, color=(0.48, 0.53, 0.64))
    c.text(px + dw + 10, py + 78, "backdrop:", font="F1", size=6.8, color=(0.48, 0.53, 0.64))
    c.text(px + dw + 10, py + 90, "tap here", font="F1", size=6.8, color=(0.48, 0.53, 0.64))
    c.text(px + dw + 10, py + 102, "to close)", font="F1", size=6.8, color=(0.48, 0.53, 0.64))

    c.text(26, 598, "4. Special Chat Card Formats & Agent Slash Workflows", font="F2", size=9.2, color=(0.10, 0.13, 0.20))
    c.rect(26, 608, 268, 138, fill=(0.96, 0.98, 1.00), stroke=(0.32, 0.44, 0.64), line_width=0.9)
    c.text(35, 624, "A. Ambiguous Pronoun Clarification Bubble:", font="F2", size=7.6, color=(0.14, 0.25, 0.45))
    c.text(35, 636, "\"Could you clarify who you mean (Clay, Peril, or Queen", font="F1", size=7.1, color=(0.20, 0.25, 0.34))
    c.text(35, 647, "Scarlet)? Naming them directly keeps answers spoiler-safe.\"", font="F1", size=7.1, color=(0.20, 0.25, 0.34))
    c.text(35, 668, "B. Downgraded-Profile Redacted Reply Card (Citations Scrubbed):", font="F2", size=7.6, color=(0.14, 0.25, 0.45))
    c.text(35, 680, "\"[Hidden by Spoiler Shield: cites now-locked book(s)...]\"", font="F1", size=7.1, color=(0.20, 0.25, 0.34))
    c.text(35, 691, "[View Earlier Now-Locked Reply] <-> [Re-Shield Replies]", font="F1", size=7.1, color=(0.20, 0.25, 0.34))
    c.text(35, 712, "C. /mistakes & /update-docs Interactive Lock Selectors:", font="F2", size=7.6, color=(0.14, 0.25, 0.45))
    c.text(35, 724, "One-time MISTAKES.md override unless /mistakes toggled ON", font="F1", size=7.1, color=(0.20, 0.25, 0.34))
    return c


def build_page_fullstack_flowchart(header_title: str, page_num: int, total: int) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, header_title, page_num, total, "Diagram 1: End-to-End Full-Stack Request & Spoiler Shield Flowchart")

    c.text(28, 72, "End-to-End Request Lifecycle: Browser -> FastAPI -> Hybrid Spoiler Engine -> SQLite WAL", font="F2", size=10.5, color=(0.10, 0.13, 0.20))
    c.text(28, 86, "Follows the numbered arrows from user question submission through pre-filtered retrieval and Hold-to-Unseal.", font="F1", size=8.4, color=(0.32, 0.37, 0.46))

    c.rect(24, 98, 564, 152, fill=(0.95, 0.97, 1.00), stroke=(0.32, 0.46, 0.70), line_width=1.1)
    c.text(32, 112, "LAYER 1: BROWSER CLIENT (HTML5 + CSS Theme Tokens + Vanilla JS ES Module)", font="F2", size=8.2, color=(0.15, 0.27, 0.48))
    c.box_node(34, 122, 122, 46, ["1. Page Boot & Hydrate", "Restore theme & user_id;", "GET /health /books /users"], fill=(1, 1, 1))
    c.box_node(174, 122, 126, 46, ["2. Submit Lore Question", "POST /chat/stream (SSE)", "AbortController + viewEpoch"], fill=(1, 1, 1))
    c.box_node(318, 122, 124, 46, ["8. Render Live Stream", "Append event: delta tokens;", "show [Book, Ch.] citations"], fill=(1, 1, 1))
    c.box_node(460, 122, 118, 46, ["9. Spoiler Warning?", "None / Strict -> Done", "Present -> Show Curtain"], fill=(1.0, 0.97, 0.90), stroke=(0.82, 0.54, 0.16))
    c.arrow(156, 145, 174, 145)
    c.arrow(442, 145, 460, 145)

    c.box_node(184, 186, 180, 52, ["10. Frosted Curtain + Book Pills", "User toggles locked books (1..N)", "& holds Seal button >= 1.1 seconds"], fill=(1.0, 0.97, 0.90), stroke=(0.82, 0.54, 0.16))
    c.box_node(384, 186, 194, 52, ["11. Unsealed + 1-Click Re-Blur", "Streams one-time override_book_ids;", "local CSS Re-Blur / Unblur anytime"], fill=(0.93, 0.99, 0.95), stroke=(0.22, 0.58, 0.38))
    c.arrow(519, 168, 519, 178)
    c.line(519, 178, 274, 178)
    c.arrow(274, 178, 274, 186)
    c.arrow(364, 212, 384, 212)

    c.rect(24, 264, 564, 108, fill=(0.97, 0.96, 1.00), stroke=(0.45, 0.36, 0.68), line_width=1.1)
    c.text(32, 278, "LAYER 2: FASTAPI SECURITY & VALIDATION BOUNDARY (api/app.py & api/schemas.py)", font="F2", size=8.2, color=(0.30, 0.20, 0.52))
    c.box_node(44, 290, 245, 68, [
        "3. Upfront Request & Ownership Guards",
        "* Validate user_id, book_ids & non-blank question (422)",
        "* Enforce per-profile private thread ownership (403 IDOR block)",
        "* Block override_book_ids if profile is in STRICT mode (403)",
    ], fill=(1, 1, 1), stroke=(0.45, 0.36, 0.68))
    c.box_node(318, 290, 252, 68, [
        "4. Multi-Turn History Spoiler Filter",
        "* filter_safe_conversation_history() inspects prior turns",
        "* Excludes prior one-time spoiler overrides AND any turn",
        "  whose cited books were re-locked by a profile downgrade",
    ], fill=(1, 1, 1), stroke=(0.45, 0.36, 0.68))
    c.line(174, 160, 166, 160)
    c.arrow(166, 160, 166, 290)
    c.arrow(289, 324, 318, 324)

    c.rect(24, 386, 564, 250, fill=(0.95, 0.99, 0.97), stroke=(0.22, 0.55, 0.42), line_width=1.1)
    c.text(32, 400, "LAYER 3: HYBRID SPOILER ENGINE & GROUNDED RAG ORCHESTRATOR (rag.py, hybrid_search.py, search.py)", font="F2", size=8.2, color=(0.12, 0.40, 0.28))
    c.box_node(40, 412, 248, 62, [
        "5A. Multi-Turn Pronoun Coreference Check",
        "* Explicit entity named? -> Use question directly",
        "* Pronoun ('her'/'him') + 1 safe antecedent -> Carry entity",
        "* Pronoun + 0 or 2+ antecedents -> Ask user to clarify!",
    ], fill=(1, 1, 1), stroke=(0.22, 0.55, 0.42))
    c.box_node(314, 412, 258, 62, [
        "5B. Hard SQL Book Pre-Filter + GN Equivalence",
        "* Expand unlocked IDs (Graphic Novel <-> Prose mapping)",
        "* Filter WHERE book_id IN (Allowed) BEFORE scoring text",
        "* Locked lore text NEVER enters Python memory or prompts",
    ], fill=(1, 1, 1), stroke=(0.22, 0.55, 0.42))
    c.line(444, 358, 444, 379)
    c.line(444, 379, 301, 379)
    c.line(301, 379, 301, 428)
    c.arrow(301, 428, 288, 428)
    c.arrow(288, 452, 314, 452)

    c.box_node(40, 492, 248, 62, [
        "6A. Hybrid Retrieval (BM25 + Vector RRF, k=60)",
        "* FTS5 Porter keyword rank + float32 dot-product cosine",
        "* Entity-anchor disambiguation ('hope' vs 'Hope', tribes)",
        "* Wi-Fi / 503 outage? -> Offline local SQLite FTS5 fallback",
    ], fill=(1, 1, 1), stroke=(0.22, 0.55, 0.42))
    c.box_node(314, 492, 258, 62, [
        "6B. Locked-Book & Explicit Ref Peek",
        "* SELECT book_id, COUNT(*) + 'Book 11'/Arc/Title refs",
        "* Never reads locked passage text; strips royal prefixes",
        "* Builds SpoilerWarning listing exact locked book titles",
    ], fill=(1.0, 0.98, 0.92), stroke=(0.82, 0.54, 0.16))
    c.line(380, 474, 380, 483)
    c.line(380, 483, 164, 483)
    c.arrow(164, 483, 164, 492)
    c.arrow(443, 474, 443, 492)

    c.box_node(40, 570, 248, 54, [
        "6C. Zero-Hit Pretraining Leak Short-Circuit",
        "* If 0 unlocked passages match (e.g. Pantala in Book 1):",
        "  SKIP Gemini LLM call completely (0% pretraining leak!)",
    ], fill=(1.0, 0.95, 0.94), stroke=(0.78, 0.32, 0.28))
    c.box_node(314, 570, 258, 54, [
        "6D. Grounded Gemini 3.5 Flash-Lite Stream",
        "* Structural <lore_context> vs <reader_question> tags",
        "* Context-only rule + mandatory [Book, Chapter] citations",
    ], fill=(1, 1, 1), stroke=(0.22, 0.55, 0.42))
    c.arrow(164, 554, 164, 570)
    c.line(230, 554, 230, 562)
    c.line(230, 562, 380, 562)
    c.arrow(380, 562, 380, 570)

    c.rect(24, 650, 564, 98, fill=(0.98, 0.96, 0.93), stroke=(0.58, 0.44, 0.24), line_width=1.1)
    c.text(32, 664, "LAYER 4: UNIFIED SQLITE WAL DATABASE (data/wof_lore.db -- Concurrent CLI + Web Access)", font="F2", size=8.2, color=(0.45, 0.30, 0.10))
    c.box_node(40, 676, 532, 58, [
        "7. Atomic Persistence & Deferred Conversation Creation",
        "* Tables: books | users | user_unlocked_books | lore_entries + lore_entries_fts | lore_embeddings | conversations | messages",
        "* Conversation row is created ONLY upon stream completion (zero 0-message ghost conversations if client disconnects early)",
        "* Emits final SSE 'event: complete' payload back to Layer 1 Browser Client (Step 8 above)",
    ], fill=(1, 1, 1), stroke=(0.58, 0.44, 0.24))
    c.arrow(164, 624, 164, 676)
    c.arrow(443, 624, 443, 676)
    return c


def build_page_fsm_and_sequence(header_title: str, page_num: int, total: int) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, header_title, page_num, total, "Combined #2 + #3 Spoiler Curtain Finite State Machine (FSM) & SSE Sequence Protocol")

    c.text(28, 72, "Diagram 2: Finite State Machine (FSM) -- Combined #2 + #3 Hold-to-Unseal Spoiler Curtain", font="F2", size=10.3, color=(0.10, 0.13, 0.20))
    c.text(28, 86, "Models the exact client-side state transitions protecting readers from accidental touchscreen spoiler taps.", font="F1", size=8.3, color=(0.32, 0.37, 0.46))

    c.rect(24, 96, 564, 232, fill=(0.99, 0.98, 0.95), stroke=(0.78, 0.56, 0.22), line_width=1.1)
    c.box_node(38, 118, 152, 62, [
        "STATE 1: FrostedLocked",
        "* Default when spoiler_warning",
        "  exists & mode != strict",
        "* Toggle locked-book chips (1..N)",
    ], fill=(1, 1, 1), stroke=(0.78, 0.56, 0.22))
    c.box_node(230, 118, 152, 62, [
        "STATE 2: HoldingSeal",
        "* 1100ms timer (no contextmenu)",
        "* Gold fill animates 0% -> 100%",
        "* Release/blur < 1.1s -> Reset!",
    ], fill=(1.0, 0.96, 0.86), stroke=(0.85, 0.52, 0.12))
    c.box_node(422, 118, 152, 62, [
        "STATE 3: StreamingReveal",
        "* Hold reaches 1.1s threshold",
        "* POST /chat/stream with",
        "  selected override_book_ids",
    ], fill=(0.94, 0.97, 1.0), stroke=(0.28, 0.46, 0.72))

    c.arrow(190, 138, 230, 138)
    c.text(194, 133, "hold", font="F2", size=6.8, color=(0.35, 0.35, 0.35))
    c.arrow(230, 164, 190, 164, color=(0.78, 0.32, 0.25))
    c.text(196, 174, "< 1.1s", font="F2", size=6.5, color=(0.78, 0.32, 0.25))
    c.arrow(382, 149, 422, 149)
    c.text(386, 143, ">=1.1s", font="F2", size=6.8, color=(0.22, 0.48, 0.30))

    c.box_node(318, 234, 256, 74, [
        "STATE 4: UnblurredSpoiler (Readable)",
        "* Shows revealed [SPOILER] lore + citations",
        "* Saved UserProfile in SQLite is UNCHANGED",
        "* Excluded from Turn N+1 safe LLM prompt history",
    ], fill=(0.93, 0.99, 0.95), stroke=(0.22, 0.58, 0.38))
    c.box_node(38, 234, 232, 74, [
        "STATE 5: ReBlurredCurtain (Privacy)",
        "* CSS filter: blur(7px) hides text locally",
        "* Zero network calls to blur or unblur",
        "* Past reveals start here on thread reload!",
    ], fill=(0.95, 0.96, 0.98), stroke=(0.38, 0.44, 0.56))

    c.arrow(498, 180, 498, 234)
    c.text(504, 210, "SSE complete", font="F1", size=6.8, color=(0.28, 0.46, 0.72))
    c.arrow(318, 258, 270, 258)
    c.text(274, 252, "Re-Blur", font="F2", size=6.8, color=(0.30, 0.35, 0.45))
    c.arrow(270, 286, 318, 286)
    c.text(274, 297, "Unblur", font="F2", size=6.8, color=(0.22, 0.50, 0.34))

    c.text(28, 352, "Diagram 3: Wire-Level HTTP & Server-Sent Events (SSE) Sequence Protocol", font="F2", size=10.3, color=(0.10, 0.13, 0.20))
    c.rect(24, 364, 564, 384, fill=(0.96, 0.98, 1.00), stroke=(0.32, 0.44, 0.64), line_width=1.1)

    for cx_i, label in [
        (88, "Browser Web UI (/)"),
        (232, "FastAPI (wof-api)"),
        (376, "SQLite (WAL DB)"),
        (514, "Gemini 3.5 Flash-Lite"),
    ]:
        c.box_node(cx_i - 54, 376, 108, 26, [label], fill=(0.12, 0.16, 0.24), stroke=(0.12, 0.16, 0.24), title_color=(0.95, 0.72, 0.30), font_size=7.4)
        c.line(cx_i, 402, cx_i, 734, color=(0.62, 0.68, 0.78), width=0.9, dashed=True)

    for x_from, x_to, y_pos, label in [
        (88, 232, 422, "1. GET /health, /books, /presets, /users, /conversations?user_id=..."),
        (232, 376, 444, "2. Read catalog, reader profiles & private user threads"),
        (232, 88, 466, "3. 200 OK JSON (hydrate profile selector, theme & sidebar)"),
        (88, 232, 494, "4. POST /chat/stream {user_id: 'reader_book1', question: 'Tell me about Sunny'}"),
        (232, 376, 516, "5. SQL pre-filtered Hybrid RRF (main_01/gn_01) + Metadata-only locked peek"),
        (232, 514, 538, "6. generate_content_stream (<lore_context> contains Book 1 ONLY)"),
        (514, 232, 560, "7. Stream grounded token chunks ->"),
        (232, 88, 580, "8. SSE 'event: delta' {\"text\": \"...\"} (live typing in bubble)"),
        (232, 376, 602, "9. Create conversation & persist user + safe assistant messages"),
        (232, 88, 624, "10. SSE 'event: complete' {citations, spoiler_warning: [main_05]}"),
        (88, 232, 656, "11. [User holds Seal 1.1s] POST /chat/stream {..., override_book_ids: ['main_05']}"),
        (232, 376, 678, "12. Retrieve Book 1 + Book 5 [SPOILER] (UserProfile row stays Book 1!)"),
        (232, 514, 700, "13. Stream one-time spoiler explanation with [SPOILER] source tags"),
        (232, 88, 722, "14. SSE deltas + complete -> Unblur Curtain & enable 'Re-Blur Curtain'"),
    ]:
        col = (0.18, 0.36, 0.62) if x_from < x_to else (0.18, 0.50, 0.34)
        c.arrow(x_from, y_pos, x_to, y_pos, color=col, width=1.15)
        c.text(min(x_from, x_to) + 8, y_pos - 4, label, font="F1", size=7.1, color=(0.14, 0.18, 0.26))
    return c


def build_page_cli_and_sync(version: str, test_count: int, total: int = 6) -> PdfCanvas:
    c = PdfCanvas()
    _header(c, MASTER_TITLE, 6, total, "Terminal CLI / TUI Interface Format, Swagger OpenAPI XUI & Multi-PC Cloud Sync Workflow")

    c.text(26, 72, "1. Terminal CLI / TUI Format Preview (python -m wof_assistant.cli / wof-cli)", font="F2", size=10.3, color=(0.10, 0.13, 0.20))
    c.text(26, 85, "Shares the exact same SQLite WAL database & Spoiler Shield engine as FastAPI and the Web GUI.", font="F1", size=8.2, color=(0.32, 0.37, 0.46))

    tx, ty, tw, th = 26, 95, 560, 310
    c.rect(tx, ty, tw, th, fill=(0.07, 0.08, 0.11), stroke=(0.25, 0.30, 0.42), line_width=1.2)
    c.rect(tx, ty, tw, 20, fill=(0.14, 0.16, 0.22))
    c.text(tx + 10, ty + 13, "Windows PowerShell -- python -m wof_assistant.cli", font="F3", size=7.4, color=(0.82, 0.86, 0.94))

    term_lines = [
        (f"Wings of Fire Lore Assistant (v{version} -- Hybrid RAG)", (0.94, 0.68, 0.28)),
        ("LLM: gemini:gemini-3.5-flash-lite | Embedder: gemini:gemini-embedding-001:768", (0.68, 0.76, 0.88)),
        ("Loaded 34 books, 23 lore entries (embeddings synced: 0 new, 23 cached)", (0.68, 0.76, 0.88)),
        ("", (0.9, 0.9, 0.9)),
        ("Choose a reader profile:", (0.94, 0.95, 0.98)),
        ("   1. [preset] Book 1 Reader           |   1 book   |  Finished Book 1 only; warns before spoiling", (0.86, 0.90, 0.96)),
        ("   2. [preset] Graphic Novels 1-5      |   5 books  |  Read Graphic Novels 1-5 (unlocks Arc 1 lore)", (0.86, 0.90, 0.96)),
        ("   3. [preset] Arc 1 Reader (Strict)   |   5 books  |  Books 1-5 only; hard shield, offers disabled", (0.86, 0.90, 0.96)),
        ("   4. [preset] Arcs 1-2 + Darkstalker  |  11 books  |  Books 1-10 plus Legends: Darkstalker", (0.86, 0.90, 0.96)),
        ("   5. [preset] Main Arcs 1-4 Only      |  16 books  |  Books 1-16 unlocked; side books locked", (0.86, 0.90, 0.96)),
        ("   6. [preset] All Books Reader        |  34 books  |  Complete catalog unlocked (all 34 entries)", (0.86, 0.90, 0.96)),
        ("   7. [custom] Dakota Custom           |  17 books  |  Main Arcs 1-4 + 1 Legend", (0.52, 0.86, 0.68)),
        ("   N. Create a new custom profile      |   D. Delete a custom profile (Requires uppercase 'Y')", (0.94, 0.68, 0.28)),
        ("", (0.9, 0.9, 0.9)),
        ("Commands: '/switch' | '/new' (+id/-grp) | '/edit' | '/delete' | '/profile' | '/mode' | '/clear' | '/quit'", (0.68, 0.76, 0.88)),
        ("Ask a lore question: Tell me about Sunny", (0.96, 0.97, 0.99)),
        ("  -> Safe Book 1 answer + Sources: [The Dragonet Prophecy (Ch. 1-5)]", (0.82, 0.88, 0.96)),
        ("[SPOILER SHIELD] Additional lore (1 entry) exists in locked book(s): The Brightest Night", (0.96, 0.65, 0.38)),
        ("Type uppercase 'Y' to reveal spoilers from those locked book(s) for THIS question only [n]:", (0.96, 0.65, 0.38)),
        ("(Offline Wi-Fi Drop in either 'rag' or 'inspect' mode -> Automatic 100% local SQLite FTS5 fallback!)", (0.52, 0.86, 0.68)),
    ]
    for idx, (t_str, t_col) in enumerate(term_lines):
        if t_str:
            c.text(tx + 12, ty + 34 + idx * 13.4, t_str, font="F3", size=6.6, color=t_col)

    c.text(26, 428, "2. Multi-PC Sync (/sync-pc), Doc Sync (/update-docs) & Swagger OpenAPI (/docs) Workflows", font="F2", size=10.1, color=(0.10, 0.13, 0.20))
    c.rect(26, 440, 560, 196, fill=(0.96, 0.98, 1.00), stroke=(0.30, 0.44, 0.66), line_width=1.0)

    c.box_node(40, 458, 158, 66, [
        "1. /update-docs & /sync-pc",
        "* Syncs docs, PDFs & MISTAKES",
        f"* Runs full pytest ({test_count}/{test_count})",
        "* Aborts if any test fails",
    ], fill=(1, 1, 1), font_size=7.1)
    c.box_node(226, 458, 162, 66, [
        "2. Secret & Binary Guard",
        "find_forbidden_staged_files():",
        "* Blocks .env*, *.db*, *.sqlite*,",
        "  .venv/, *.pem, *.key, creds",
    ], fill=(1.0, 0.95, 0.94), stroke=(0.80, 0.32, 0.28), font_size=7.1)
    c.box_node(416, 458, 156, 66, [
        "3. GitHub origin/main",
        "* Tracks code, tests, docs/*.pdf,",
        "  MISTAKES.md & .agents/skills",
        "* .gitattributes keeps PDFs binary",
    ], fill=(0.93, 0.99, 0.95), stroke=(0.22, 0.56, 0.38), font_size=7.1)

    c.arrow(198, 491, 226, 491)
    c.arrow(388, 491, 416, 491)

    c.box_node(40, 548, 254, 72, [
        "4. Arriving on Computer B (/sync-pc | wof-sync pull)",
        "* Runs git pull --ff-only origin main",
        "* Checks local .env presence (reminds if missing, never prints)",
        "* Runs pytest -q & reloads docs/project_snapshot.md context",
    ], fill=(1, 1, 1), font_size=7.1)
    c.box_node(318, 548, 254, 72, [
        "5. Interactive Swagger / OpenAPI XUI (GET /docs)",
        "* Auto-generated from Pydantic v2 schemas (api/schemas.py)",
        "* Live 'Try it out' bench for /books, /presets, /users,",
        "  /chat, /chat/stream, and private /conversations?user_id=...",
    ], fill=(1.0, 0.98, 0.92), stroke=(0.82, 0.54, 0.16), font_size=7.1)

    c.line(494, 524, 494, 536)
    c.line(494, 536, 167, 536)
    c.arrow(167, 536, 167, 548)

    c.rect(26, 652, 560, 102, fill=(0.99, 0.97, 0.93), stroke=(0.62, 0.46, 0.22), line_width=1.0)
    c.text(36, 668, "3. Project Documentation & Viewable Artifact Map (docs/)", font="F2", size=9.2, color=(0.45, 0.28, 0.08))
    for di, dline in enumerate([
        "* docs/wof_architecture_roadmap_ui_and_modals.pdf  -->  6-page Master Handbook (7-Phase Roadmap, ER Schema, All UIs, Modals & CLI)",
        "* docs/phase4_design/phase4_architecture_and_ui_preview.pdf / .docx  -->  Focused 4-page Phase 4 Web UI, Modals & Flowchart Spec",
        "* docs/phase4_design/phase4_ui_preview.html  -->  100% offline interactive browser preview (Desktop, Mobile 390px, Modals & Curtain)",
        "* docs/roadmap_and_architecture.md & docs/project_snapshot.md  -->  Markdown 7-phase roadmap & date-separated engineering log",
    ]):
        c.text(36, 684 + di * 15, dline, font="F1", size=7.3, color=(0.20, 0.18, 0.14))
    return c


def _w_p(
    text: str,
    *,
    bold: bool = False,
    size_half_pt: int = 21,
    color_hex: str = "1F2430",
    font: str = "Segoe UI",
    space_before: int = 80,
    space_after: int = 100,
    shading_hex: str | None = None,
    border_left_hex: str | None = None,
    keep_next: bool = False,
) -> str:
    ppr_parts = [f'<w:spacing w:before="{space_before}" w:after="{space_after}"/>']
    if keep_next:
        ppr_parts.append("<w:keepNext/>")
    if shading_hex:
        ppr_parts.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shading_hex}"/>')
    if border_left_hex:
        ppr_parts.append(
            f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="8" w:color="{border_left_hex}"/></w:pBdr>'
        )
        ppr_parts.append('<w:ind w:left="160" w:right="120"/>')
    rpr = (
        f"<w:rPr><w:rFonts w:ascii=\"{font}\" w:hAnsi=\"{font}\"/>"
        f"{'<w:b/>' if bold else ''}<w:color w:val=\"{color_hex}\"/>"
        f"<w:sz w:val=\"{size_half_pt}\"/></w:rPr>"
    )
    return f"<w:p><w:pPr>{''.join(ppr_parts)}</w:pPr><w:r>{rpr}<w:t xml:space=\"preserve\">{xml_escape(text)}</w:t></w:r></w:p>"


def _w_table(headers: list[str], rows: list[list[str]], *, col_widths: list[int]) -> str:
    def cell_xml(paras: list[str], width: int, fill: str = "FFFFFF") -> str:
        return (
            f"<w:tc><w:tcPr><w:tcW w:w=\"{width}\" w:type=\"dxa\"/>"
            f"<w:shd w:val=\"clear\" w:color=\"auto\" w:fill=\"{fill}\"/>"
            f"<w:tcMar><w:top w:w=\"100\" w:type=\"dxa\"/><w:bottom w:w=\"100\" w:type=\"dxa\"/>"
            f"<w:left w:w=\"130\" w:type=\"dxa\"/><w:right w:w=\"130\" w:type=\"dxa\"/></w:tcMar>"
            f"</w:tcPr>{''.join(paras)}</w:tc>"
        )

    header_cells = [
        cell_xml([_w_p(h, bold=True, size_half_pt=19, color_hex="F4B95A", space_before=20, space_after=20)], col_widths[i], fill="1B2130")
        for i, h in enumerate(headers)
    ]
    tr_list = [f"<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>{''.join(header_cells)}</w:tr>"]
    for r_idx, row in enumerate(rows):
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        cells = [
            cell_xml(
                [
                    _w_p(ln, bold=(c_idx == 0 and li == 0), size_half_pt=18, color_hex="1B2130" if li == 0 else "3E485B", space_before=20, space_after=30)
                    for li, ln in enumerate(val.split("\n"))
                ],
                col_widths[c_idx],
                fill=bg,
            )
            for c_idx, val in enumerate(row)
        ]
        tr_list.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(cells)}</w:tr>")
    borders = (
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        "</w:tblBorders>"
    )
    return f"<w:tbl><w:tblPr><w:tblW w:w=\"9360\" w:type=\"dxa\"/>{borders}</w:tblPr>{''.join(tr_list)}</w:tbl>"


def write_phase4_docx(out_path: Path, version: str) -> None:
    body_blocks = [
        _w_p(f"WINGS OF FIRE LORE ASSISTANT (v{version})", bold=True, size_half_pt=32, color_hex="B5651D", space_before=0, space_after=40),
        _w_p("Phase 4 Web Chat UI — Visual Preview, Modals, State Machine & Flowcharts", bold=True, size_half_pt=24, color_hex="1B2130", space_before=0, space_after=140),
        _w_p(
            "Companion design document for Phase 4. Open phase4_ui_preview.html in docs/phase4_design/ to test Dark/Light/Tribe themes, modals, and the Hold-to-Unseal + Re-Blur Spoiler Curtain offline.",
            size_half_pt=19,
            color_hex="2D3748",
            shading_hex="FEF7EC",
            border_left_hex="E09F3E",
            space_before=60,
            space_after=180,
        ),
        _w_table(
            ["Left Sidebar Drawer (Profiles & Private Threads)", "Main Chat Workspace (Topbar, Streaming Messages & Spoiler Curtain)"],
            [
                [
                    "ACTIVE READER PROFILE\n[preset] Book 1 Reader (PRESET | READ-ONLY)\nButtons: [+ New] [Clone Preset]",
                    "TOP STATUS & THEME BAR\n[1 / 34 Books (Effective: 2) | Warn & Confirm]   [Gemini 3.5 Flash-Lite | Hybrid RRF]\nThemes: Dark (Default) | Light | SeaWing | RainWing",
                ],
                [
                    "PRIVATE THREADS (+ New Chat)\n* Tell me about Sunny (Active)\n(Isolated per profile -- 403 cross-profile block)",
                    "COMBINED #2 + #3 FROSTED SPOILER CURTAIN\nToggle Books: [x] Book 5: The Brightest Night  [x] Legends: Darkstalker\nPress & Hold Seal -> One-Time Reveal + 1-Click Re-Blur Curtain",
                ],
            ],
            col_widths=[3100, 6260],
        ),
    ]
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_blocks)}"
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1080" w:right="1440" w:bottom="1080" w:left="1440"/></w:sectPr>'
        "</w:body></w:document>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build visual PDF and DOCX project handbooks.")
    parser.add_argument("--version", default=detect_version(), help="Active SemVer version string")
    parser.add_argument("--tests", type=int, default=80, help="Passing automated test count")
    args = parser.parse_args()

    master_pages = [
        build_page_roadmap_and_architecture(args.version, args.tests, 6),
        build_page_schema_and_spoiler_workflow(6),
        build_page_ui_preview(MASTER_TITLE, 3, 6),
        build_page_modals_and_mobile(MASTER_TITLE, 4, 6),
        build_page_fsm_and_sequence(MASTER_TITLE, 5, 6),
        build_page_cli_and_sync(args.version, args.tests, 6),
    ]
    write_pdf(master_pages, MASTER_PDF_PATH)

    phase4_pages = [
        build_page_ui_preview(PHASE4_TITLE, 1, 4),
        build_page_modals_and_mobile(PHASE4_TITLE, 2, 4),
        build_page_fullstack_flowchart(PHASE4_TITLE, 3, 4),
        build_page_fsm_and_sequence(PHASE4_TITLE, 4, 4),
    ]
    write_pdf(phase4_pages, PHASE4_PDF_PATH)
    write_phase4_docx(PHASE4_DOCX_PATH, args.version)

    print(f"Master Handbook PDF: {MASTER_PDF_PATH} ({MASTER_PDF_PATH.stat().st_size} bytes)")
    print(f"Phase 4 Design PDF:  {PHASE4_PDF_PATH} ({PHASE4_PDF_PATH.stat().st_size} bytes)")
    print(f"Phase 4 Design DOCX: {PHASE4_DOCX_PATH} ({PHASE4_DOCX_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
