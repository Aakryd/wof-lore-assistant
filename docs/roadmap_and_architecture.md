# Wings of Fire Lore Assistant — Architecture & Learning Roadmap

> [!NOTE]
> An applied **Computer Science & Engineering (CSE)** and **AI Engineering** project built from first principles—avoiding black-box RAG wrappers so every layer (relational modeling, FTS5 keyword search, vector linear algebra, hybrid ranking, grounded prompting, REST/SSE APIs, and automated evals) is transparent and testable.

## Project Status At a Glance

| Phase | Focus | Status | Verification |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Python `src/` package, `.venv`, typed config, logging, Git/GitHub | **Complete** | `4` smoke tests passing |
| **Phase 1** | 34-book catalog, SQLite + FTS5, Spoiler Shield, Opt-In Reveal | **Complete** | `17` catalog & spoiler tests passing |
| **Phase 2** | `float32` vectors, Hybrid RRF, Gemini/Ollama RAG, custom profiles | **Complete** | `16` vector, RAG & CLI tests passing |
| **Phase 3** | Mobile-ready FastAPI backend (REST + SSE streaming + profile CRUD) | **Complete** | `36` API, sync & red-team tests passing |
| **Phase 4 (`v0.4.2`)** | Minimal local web chat UI (v1 HTML/CSS/JS + Hold-to-Unseal Spoiler Curtain) | **Complete** | `7` web UI, mobile & XSS tests passing (`80` total) |
| **Phase 5 (`v0.5.0`)** | Golden Eval Harness, corpus expansion (all 34 books), UI polish & IP compliance | **Up Next** | Automated recall, faithfulness & 0% leak scorecard |
| **Phase 6 (`v1.0.0`)** | React + TypeScript UI (v2), PWA / React Native mobile, cloud deploy & `v1.0` release | **Planned** | Production cross-platform web & mobile release |
| **Phase 7 (`v1.1+`)** | Post-`1.0` expansions: **Dragon Compendium Tab** (user prototype) & **Hybrid Designs Explorer** | **Planned** | Spoiler-gated character/tribe traits, appearances & hybrid combinator |

---

## 1. System Architecture (API-First, Mobile-Ready)

All domain rules, custom reading profiles, and spoiler boundaries live inside one modular Python backend backed by a **unified SQLite engine** (relational tables + FTS5 BM25 + IEEE-754 `float32` vector embeddings in a single atomic file, designed to migrate cleanly to PostgreSQL + `pgvector` for cloud hosting).

```mermaid
flowchart LR
    subgraph Clients["Thin Clients"]
        CLI["Interactive CLI (Live Now)"]
        WebV1["Minimal Web UI v1 (Live Now at /)"]
        WebV2["React + TypeScript UI v2 (Phase 6)"]
        Mobile["Mobile App: PWA / React Native (Phase 6)"]
    end

    subgraph API["FastAPI Service Layer (Live Now)"]
        Routes["REST + SSE Endpoints (/, /books, /presets, /users, /chat, /conversations)"]
    end

    subgraph Core["Core Python Engine (Built in Phases 1-2)"]
        Profiles["Catalog, Presets & Profile Service (catalog.py, repository.py)"]
        Hybrid["Spoiler-Safe Hybrid Search: BM25 + Vector RRF (hybrid_search.py)"]
        RAG["Grounded RAG Orchestrator & Short-Circuit (rag.py)"]
    end

    subgraph Storage["Unified SQLite Storage (db.py)"]
        Rel[("Relational Tables (books, users, lore_entries)")]
        FTS[("FTS5 Virtual Table (Porter + BM25)")]
        Vec[("Float32 Vector Store (lore_embeddings + SHA-256 sync)")]
    end

    subgraph Providers["Pluggable AI Providers (providers.py)"]
        Gemini["Gemini API (gemini-3.5-flash-lite + gemini-embedding-001)"]
        Ollama["Local Ollama (llama3.2 + nomic-embed-text)"]
        LocalHash["Offline Deterministic Hash Embedder"]
    end

    CLI --> Profiles
    CLI --> RAG
    WebV1 --> Routes
    WebV2 -.-> Routes
    Mobile -.-> Routes
    Routes --> Profiles
    Routes --> RAG

    Profiles <--> Rel
    RAG --> Hybrid
    Hybrid <--> Rel
    Hybrid <--> FTS
    Hybrid <--> Vec
    Hybrid --> Providers
    RAG --> Providers
```

---

## 2. Defense-in-Depth Spoiler Shield & Opt-In Reveal

Prompting alone (*"Don't spoil past Book 4"*) fails because LLMs memorize *Wings of Fire* plot twists during pretraining. We enforce spoiler isolation architecturally across three deterministic and generative layers, paired with a **Two-Phase Opt-In Consent Flow**:

```mermaid
flowchart TD
    Req["Question + User Profile + Optional One-Time Override"] --> ModeCheck{"Override Requested in STRICT Mode?"}
    ModeCheck -- "Yes" --> Block["Raise SpoilerPolicyError"]
    ModeCheck -- "No" --> Resolve["Resolve Effective Allowed Books (GN <-> Prose Equivalence)"]

    Resolve --> SafeSearch["SQL Pre-Filtered Hybrid Search (BM25 + Cosine RRF, k=60)"]
    Resolve --> BlindPeek["Metadata-Only Locked-Book Peek (BM25 Count + Cosine >= 0.55)"]

    SafeSearch --> HasHits{"Any Allowed Lore Matched?"}
    HasHits -- "No (0 Hits)" --> ShortCircuit["Short-Circuit: Skip LLM Call (0% Pretraining Leak Risk)"]
    HasHits -- "Yes" --> Prompt["Assemble Context-Only System Prompt + Inline Citation Rules"]
    Prompt --> LLM["Generate Grounded Answer With [Book, Chapter] Citations"]

    ShortCircuit --> Gate{"Locked Hits Exist & Mode = warn_and_confirm?"}
    LLM --> Gate

    Gate -- "No / strict" --> OutSafe["Return Answer + Citations"]
    Gate -- "Yes" --> OutWarn["Return Answer + SpoilerWarning (Lists Exact Locked Books)"]

    OutWarn --> Consent{"User Explicitly Accepts One-Time Reveal?"}
    Consent -- "Yes (override_book_ids)" --> Req
```

### Core Spoiler Engineering Mechanisms
1. **Non-Linear Reading Profiles & Equivalence ([catalog.py](../src/wof_assistant/catalog.py)):**
   - Each user stores an **exact set of unlocked `book_id`s** rather than a single book number—supporting readers who finished Main Arcs 1–4 (Books 1–16, including *The Hybrid Prince*) without yet reading *Legends* (*Darkstalker*, *Dragonslayer*), *Winglets* (#1–#5), or *A Guide to the Dragon World*.
   - **Bidirectional Graphic Novel ↔ Prose mapping** (`adapts_book_id`) ensures unlocking `gn_01`–`gn_05` unlocks the exact same lore horizon as `main_01`–`main_05`.
   - Includes **8 named presets** plus per-book/per-group customization.
2. **Hard SQL Pre-Filtering + Metadata-Only Peek ([search.py](../src/wof_assistant/search.py), [vectors.py](../src/wof_assistant/vectors.py), [hybrid_search.py](../src/wof_assistant/hybrid_search.py)):**
   - Both FTS5 keyword queries and vector similarity scans filter `WHERE book_id IN (...)` in SQL *before* scoring or loading text.
   - A separate metadata-only check inspects locked books without ever selecting or returning their text, building a `SpoilerWarning` that tells the user **which locked books** hold additional info.
3. **Zero-LLM-Call Short-Circuit ([rag.py](../src/wof_assistant/rag.py)):**
   - When a question only matches locked books (e.g., a Book 1 reader asking about Pantala or HiveWings), the orchestrator returns a clean Spoiler Shield notice **without calling the LLM at all**—guaranteeing zero pretraining leakage and zero wasted API tokens.
4. **Stateless One-Time Override vs. `STRICT` Mode:**
   - Accepting a spoiler reveal re-runs that single query with `override_book_ids` (marking revealed citations with `[SPOILER]`) and **never mutates** the user's saved profile in `user_unlocked_books`.
   - Profiles in `SpoilerMode.STRICT` hide locked-book warnings completely and reject override requests with `SpoilerPolicyError`.

---

## 3. Database & Storage Schema

Implemented in [db.py](../src/wof_assistant/db.py) (with `CONVERSATIONS` and `MESSAGES` tables queued for Phase 3 chat persistence):

```mermaid
erDiagram
    BOOKS ||--o{ BOOKS : "adapts_book_id"
    USERS ||--o{ USER_UNLOCKED_BOOKS : "has unlocked"
    BOOKS ||--o{ USER_UNLOCKED_BOOKS : "unlocked in"
    BOOKS ||--o{ LORE_ENTRIES : "contains"
    LORE_ENTRIES ||--|| LORE_ENTRIES_FTS : "trigger-synced FTS5"
    LORE_ENTRIES ||--o| LORE_EMBEDDINGS : "float32 vector"
    USERS ||--o{ CONVERSATIONS : "starts (Phase 3)"
    CONVERSATIONS ||--o{ MESSAGES : "stores (Phase 3)"

    BOOKS {
        string id PK
        string title
        string series_group "arc_1..arc_4 | legends | winglets | guide | graphic_novel"
        int book_number
        int release_year
        string pov_character
        int reading_order
        string adapts_book_id FK
    }

    USERS {
        string id PK
        string display_name
        string spoiler_mode "warn_and_confirm | strict"
        string created_at
    }

    USER_UNLOCKED_BOOKS {
        string user_id FK
        string book_id FK
    }

    LORE_ENTRIES {
        string id PK
        string book_id FK
        string chapter
        string title
        string content
        string entity_tags_json
        string entity_tags_text
    }

    LORE_EMBEDDINGS {
        string entry_id PK
        string model_name
        int dimensions
        string content_hash "SHA-256 for incremental sync"
        blob vector_blob "L2-normalized IEEE-754 float32"
        string updated_at
    }

    CONVERSATIONS {
        string id PK
        string user_id FK
        string title
        string created_at
    }

    MESSAGES {
        string id PK
        string conversation_id FK
        string role "user | assistant"
        string content
        string citations_json
        string spoiler_warning_json
        string created_at
    }
```

---

## 4. Phased Build & Learning Roadmap

### Completed Foundation

#### Phase 0 — Engineering Environment & Package Architecture *(Done)*
- **Built:** Modern `src/` package layout, [pyproject.toml](../pyproject.toml), isolated `.venv`, immutable `Settings` ([config.py](../src/wof_assistant/config.py)), structured logging, `.gitignore`, and public GitHub repository workflow.

#### Phase 1 — Catalog, SQLite + FTS5 & Deterministic Spoiler Engine *(Done)*
- **Built:** 34-publication canonical catalog ([books.json](../data/catalog/books.json)), Graphic Novel ↔ Prose equivalence, normalized SQLite schema + trigger-synced FTS5 index, natural-language BM25 query sanitizer, metadata-only locked-book peek, one-time opt-in reveal, and 23-entry starter corpus ([starter_lore.json](../data/lore/starter_lore.json)).

#### Phase 2 — Vector Linear Algebra, Hybrid RRF, Live Gemini RAG & Custom Profiles *(Done)*
- **Built:** Pluggable `EmbeddingProvider` & `LLMClient` protocols ([providers.py](../src/wof_assistant/providers.py)) for Gemini (`gemini-3.5-flash-lite` + `gemini-embedding-001`) and local Ollama; L2-normalized `float32` SQLite vector store with SHA-256 incremental syncing ([vectors.py](../src/wof_assistant/vectors.py)); Hybrid Search via Reciprocal Rank Fusion ([hybrid_search.py](../src/wof_assistant/hybrid_search.py)); grounded RAG orchestrator with inline citations and zero-LLM-call short-circuit ([rag.py](../src/wof_assistant/rag.py)); 8 reading presets + interactive custom profile CRUD in [cli.py](../src/wof_assistant/cli.py). Verified by **29 offline unit tests**.

---

#### Phase 3 — Mobile-Ready Backend API (FastAPI) *(Done)*
- **Built:** REST + SSE streaming service (`src/wof_assistant/api/`) with `/health`, `/books`, `/presets`, `/users` CRUD, `/chat`, `/chat/stream`, private per-profile `/conversations`, OpenAPI `/docs`, lock-free LLM streaming, and three rounds of red-team hardening (`S-1`–`S-5`, `C-1`–`C-5`, `R2-S1`–`R2-C8`).

#### Phase 4 — Minimal Local Web Chat Application (v1) *(Done)*
- **Built:** Zero-build HTML5/CSS/vanilla JS web & mobile app at `GET /` ([index.html](../src/wof_assistant/web/static/index.html), [styles.css](../src/wof_assistant/web/static/styles.css), [app.js](../src/wof_assistant/web/static/app.js)) with extensible `[data-theme]` tokens (`dark`, `light`, `seawing`, `rainwing`), native `<dialog>` profile/book-picker & delete modals, `ReadableStream` SSE + `AbortController` cross-profile guards, dragon-eye SVG/ICO favicons, and the 5-state Hold-to-Unseal + Re-Blur Spoiler Curtain. Verified on desktop & mobile Wi-Fi (`80/80` tests passing).

---

### Upcoming Phases

#### Phase 5 — Evaluation Harness ("Evals"), Corpus Scaling, Queued UI Refinements & IP Compliance *(Up Next — `v0.5.0`)*
- **What We Build:**
  - **Original-Summary Lore Corpus Scaling Pipeline (Zero Verbatim Prose):** Chunking, copyright-hygiene validation, and ingestion tooling to expand `data/lore/*.json` systematically from the 23 starter entries to rich original factual summaries across Main Books 1–16 (keeping Graphic Novels paired via `adapts_book_id`) plus standalone factual summaries for *Legends* (*Darkstalker*, *Dragonslayer*), *Winglets* (#1–#5), and *A Guide to the Dragon World*—strictly prohibiting verbatim book excerpts or redistributed copyrighted text.
  - **Golden Eval Benchmark (40–60 test cases):** Automated runner scoring:
    1. **Retrieval Recall@K** (did Hybrid RRF surface the right canonical passage?)
    2. **Citation Faithfulness** (every claim backed by unlocked context, zero fanon hallucinations)
    3. **Spoiler Leak Rate (Target: 0.0%)** across adversarial "trap" prompts (e.g., asking a Book 1 reader *"When does Scarlet die?"* or *"Who is Peacemaker?"*).
  - **Queued User-Requested UI/UX Refinements (Preview-Before-Build PDF + UI):**
    1. **Duration-Free Hold Meter:** Hide the explicit `"1.1s"` number on the Spoiler Curtain button (`"Press & Hold to Unseal Curtain"`) while keeping the smooth progress-meter fill animation.
    2. **Minimalistic Welcome View:** Strip verbose preset/spoiler tutorial text from the welcome card so the initial chat canvas stays clean and focused.
    3. **Dedicated `Help` Tab/Modal + Contextual Info `(ⓘ)` Badges + Legal Fan Disclosure:** Move general onboarding/shield documentation and the Unofficial Fan-Project & Copyright Disclosure into a `Help` / About dialog + subtle footer, add compact `ⓘ` info indicators next to UI controls, and ship formal `LICENSE` (open-source code only, excluding third-party IP) + `NOTICE.md` files prior to `v1.0.0`.
  - **Optional Layer-3 Output Verifier:** Lightweight post-generation check scanning draft answers against locked entity/reveal fences before streaming final output.
- **AI Engineering Concepts:** Regression evals, LLM-as-a-judge rubrics, adversarial red-teaming, chunk size & overlap tuning, progressive disclosure UX.

#### Phase 6 — React + TypeScript Frontend (v2), Mobile & `v1.0.0` Production Release *(Planned — `v0.6.0` → `v1.0.0`)*
- **What We Build:**
  - Upgrade the v1 vanilla JS client into a component-driven **React + TypeScript (Vite)** web app against the exact same FastAPI endpoints.
  - **Mobile & Cloud Production Path:** Package as an installable **Progressive Web App (PWA)** first, with a direct path to **React Native (Expo)** reusing the TypeScript API client and state hooks—plus optional cloud deployment (FastAPI + PostgreSQL/`pgvector`) and final **`v1.0.0`** production release sign-off.
- **CSE Concepts:** TypeScript type safety, React components & hooks, shared API client contracts, mobile packaging & production release engineering.

#### Phase 7 — Post-`1.0` Expansions: Dragon Compendium Tab & Hybrid Designs Explorer *(Planned — `v1.1+`)*
- **Rule:** Everything beyond the `v1.0.0` production release lives in **Phase 7 (`v1.x`)** so core `v1.0` release scope stays crisp while post-`1.0` feature modules expand cleanly on top of the production React + TypeScript + FastAPI foundation.
- **What We Build:**
  - **Phase 7A (`v1.1.0`) — Spoiler-Aware Dragon Compendium Tab (User-Prototype Driven):**
    - Dedicated tab showcasing each dragon's **physical characteristics, detailed appearances** (scale palettes, eye/horn/frill features, scars, jewelry/artifacts, hybrid traits, and Graphic Novel visual-canon notes—all written as 100% original factual descriptions with zero copyrighted artwork), and **abilities/powers** (firescales, animus, 1/2/3-moon mind-reading/prophecy, flamesilk, leafspeak, Aquatic, venom, etc.).
    - **Book-Horizon & Timeline-Gated Attributes:** Adapts dynamically to the active Reader Profile so spoilers inside physical appearances or abilities (e.g., Queen Scarlet's post-Book-1 venom scar, Starflight's Book 4 blindfold, Sunny's Book 5 hybrid scales, Turtle's Book 9 animus reveal, or Darkstalker/Peacemaker's Book 10 transformation) remain hidden or gated behind the Hold-to-Unseal Spoiler Curtain until those books are unlocked.
    - **Prototype Integration & Red-Team Loop:** Ingest and adapt the user's custom Compendium UI/data prototype into the FastAPI + SQLite/PostgreSQL schema, generate visual `.pdf` previews first, and stress-test/break the integration to guarantee 0% cross-tab spoiler leakage.
  - **Phase 7B (`v1.2.0+`) — Hybrid Designs, Possible Appearances & Ability Explorer:**
    - Builds directly on the structured 10-tribe Compendium trait engine to explore **`Tribe A × Tribe B` hybrid designs** (accounting for *Wings of Fire*'s maternal-dominant framing tendencies, 2-wing vs. 4-wing Pantalan morphology, scale/horn/eye blending, and inherited vs. diluted abilities such as fire/frostbreath/venom tradeoffs, moonborn powers, animus lineage, flamesilk, or leafspeak).
    - **Strict Canon vs. Extrapolation Boundary + Spoiler Gating:** Clearly separates **Verified Canon Hybrids** (e.g., Sunny, Darkstalker, Whiteout, Typhoon, Peacemaker, Prince Mulberry—gated by their reveal books) from **Canon-Grounded Possible Hybrid Trait Combinations** (and hides locked tribes such as Arc 3 Pantalan tribes from the selector until unlocked or explicitly unsealed).
- **CSE Concepts:** Temporal/book-versioned entity modeling, combinatorial trait engines, prototype integration & red-team hardening, post-`1.0` minor release management (`v1.1`, `v1.2`).

---

## 5. Tech Stack & Engineering Reference

| Layer | Active Stack | Role & Rationale |
| :--- | :--- | :--- |
| **Language & Packaging** | Python `3.11+` (`3.15` active), `pyproject.toml`, `src/` layout | Clean editable installs, reproducible `.venv`, strict type annotations |
| **LLM & Embeddings** | `google-genai` (`gemini-3.5-flash-lite`, `gemini-embedding-001`) | Fast grounded generation + asymmetric 768-dim Matryoshka vectors |
| **Local AI Option** | Ollama HTTP adapters (`llama3.2`, `nomic-embed-text`) | Zero-dependency swap via `WOF_LLM_PROVIDER=ollama` in `.env` |
| **Database & Keyword Search** | SQLite + external-content **FTS5** (`porter unicode61`, BM25) | Zero-setup relational integrity + trigger-synced keyword ranking |
| **Vector Store & Ranking** | SQLite `lore_embeddings` (`float32` blobs) + **Hybrid RRF** ($k=60$) | Atomic SQL spoiler pre-filtering, SHA-256 incremental sync, exact dot-product cosine similarity |
| **Backend API (Phase 3)** | **FastAPI** + Pydantic + Uvicorn | Async REST + SSE streaming + automatic OpenAPI specs for web & mobile |
| **Frontend Progression** | HTML/CSS/JS (Phase 4) → **React + TypeScript** (Phase 6) | Keeps early focus on backend/AI, then bridges cleanly to React Native |
| **Verification** | `pytest` (`80` unit & red-team tests) + Phase 5 Eval Harness | Fast offline deterministic tests (`~3s`) + systematic AI quality evals |

### EE Intuition → CSE & AI Engineering Cheat Sheet

| EE / Math Concept | Equivalent in This Codebase | Where It Lives |
| :--- | :--- | :--- |
| Normalized inner product ($\frac{\mathbf{a}\cdot\mathbf{b}}{\|\mathbf{a}\|\|\mathbf{b}\|}$) | Unit-norm embedding dot product (Cosine Similarity) | [vectors.py](../src/wof_assistant/vectors.py) |
| Bandpass pre-filtering / SNR | SQL `book_id` pre-filter prior to BM25 & vector scoring | [search.py](../src/wof_assistant/search.py), [hybrid_search.py](../src/wof_assistant/hybrid_search.py) |
| Sensor fusion (combining noisy estimators) | Reciprocal Rank Fusion (BM25 + Semantic Vectors) | [hybrid_search.py](../src/wof_assistant/hybrid_search.py) |
| Hardware abstraction layer (HAL) | `EmbeddingProvider` & `LLMClient` protocols | [providers.py](../src/wof_assistant/providers.py) |
| Verification testbenches & assertions | Offline mock-LLM prompt inspection & spoiler evals | [test_rag.py](../tests/test_rag.py), [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py) |
