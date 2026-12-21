# Wings of Fire Lore Assistant: Architecture & Learning Roadmap

> [!NOTE]
> This plan is designed for bridging an **Electrical Engineering** background into **Computer Science & Engineering (CSE)** and **AI Engineering**. Rather than using black-box AI frameworks that hide the mechanics, we build the core pieces transparently so every layer is clear, testable, and ready to scale from a local web app to a mobile app.

---

## 1. Bridging Engineering Intuition to CSE & AI Engineering

| Engineering / Math Intuition | CSE & AI Engineering Equivalent | How It Shows Up in This Project |
| :--- | :--- | :--- |
| Vectors, dot products, inner product spaces | **Embeddings & Cosine Similarity** | Converting lore passages and user questions into high-dimensional vectors to measure semantic similarity |
| Signal-to-Noise Ratio (SNR) & bandpass filtering | **Retrieval Precision/Recall & Metadata Pre-Filtering** | Filtering out post-spoiler books *before* searching so noise (and spoilers) never enter the AI's context |
| Control loops & verification testbenches | **AI Evals (Evaluation Harnesses)** | Automated test suites that probe the assistant with "spoiler trap" questions and measure pass rates |
| State machines & hardware protocols | **REST APIs, Data Schemas & State Management** | Tracking each user's unlocked books, chat sessions, and strict JSON request/response contracts |
| C/C++ memory & deterministic debugging | **Type-Safe Python, Async I/O & Modular Architecture** | Clean separation between data ingestion, retrieval, LLM calls, and UI |

---

## 2. System Architecture (Web First, Mobile Ready)

To make a future mobile app painless, this project follows an **API-First Architecture**. All intelligence, user profiles, and spoiler logic live in a single Python backend. The local web UI (v1) and a future mobile app (v2) are thin clients talking to the same HTTP endpoints.

```mermaid
flowchart LR
    subgraph Clients["Clients (Thin UIs)"]
        Web["Local Web Chat (v1)"]
        Mobile["Future Mobile App (v2)"]
    end

    subgraph Backend["Python Backend (FastAPI)"]
        API["REST + SSE Streaming API"]
        ProfileSvc["User & Spoiler Profile Service"]
        RAG["Spoiler-Safe RAG Orchestrator"]
        Guard["Citation & Spoiler Guardrail"]
    end

    subgraph Storage["Local Storage Layer"]
        RelDB[("SQLite / PostgreSQL (Users, Books, History, FTS5)")]
        VecDB[("Vector Store (Chroma / Qdrant)")]
    end

    subgraph AI["Pluggable AI Layer"]
        Embed["Embedding Model"]
        LLM["LLM Provider (Gemini API or Local Ollama)"]
    end

    Web --> API
    Mobile -.-> API
    API --> ProfileSvc
    API --> RAG
    ProfileSvc <--> RelDB
    RAG --> Embed
    RAG <--> RelDB
    RAG <--> VecDB
    RAG --> LLM
    LLM --> Guard
    Guard --> API
```

---

## 3. The Core Engineering Challenge: Spoiler Prevention

A naive approach—just telling an AI *"Don't spoil past Book 4"*—**fails reliably**. Large Language Models already read summaries and wikis of *Wings of Fire* during pretraining. Without architectural boundaries, a model can accidentally drop a character's future title, secret parentage, tribe reveal, or survival status.

We solve this with **Defense in Depth** across three layers plus a **Two-Phase Opt-In Spoiler Reveal**:

```mermaid
flowchart TD
    Q["User Question + Active Profile"] --> L1
    subgraph L1["Layer 1: Hard Data Boundary (Deterministic)"]
        Resolve["Resolve User's Unlocked Book Set"]
        Filter["Pre-Filter DB: source_book_id IN unlocked_books"]
        Peek["Metadata-Only Peek: Do Locked Books Have Hits?"]
        Hybrid["Hybrid Search on Unlocked Books"]
        Resolve --> Filter --> Hybrid
        Resolve --> Peek
    end

    L1 --> Check{"Safe Lore Found?"}
    Check -- "No" --> Shield["Spoiler Shield Notice (Lists Locked Books Only)"]
    Check -- "Yes" --> L2

    subgraph L2["Layer 2: Grounded Generation"]
        Prompt["Strict Context-Only System Prompt + Book Horizon"]
        Gen["LLM Generates Spoiler-Safe Answer + Citations"]
        Prompt --> Gen
    end

    L2 --> L3

    subgraph L3["Layer 3: Verification & Opt-In Gate"]
        Verify["Post-Check Against Locked Entities/Events"]
        Offer{"Locked Hits Exist & Mode = warn_and_confirm?"}
        SafeOut["Return Verified Safe Answer"]
        ConsentCard["Attach Opt-In Spoiler Reveal Prompt"]
        Verify --> Offer
        Offer -- "No / strict mode" --> SafeOut
        Offer -- "Yes" --> ConsentCard
    end

    Shield --> OptIn{"User Explicitly Requests & Accepts Spoiler?"}
    ConsentCard --> OptIn
    OptIn -- "Yes (One-Time Override)" --> Reveal["Re-run Query With Temporary Override + Spoiler Banner"]
```

### Opt-In Spoiler Reveal (Two-Phase Consent Flow)
1. **Safe Answer + Locked-Book Warning:** Every query first runs strictly against the user's `unlocked_books`. Separately, the database runs a **metadata-only check** to see whether locked books contain relevant hits—*never* sending locked text to the LLM. If locked hits exist (and the user is in `warn_and_confirm` mode), the response lists *which* locked books hold more info.
2. **Explicit Acceptance (One-Time Override):** Only if the user explicitly accepts does the backend re-run that single query with a temporary per-request `override_book_ids` (or `allow_spoilers=true`) flag.
3. **Zero Side Effects:** The revealed answer is clearly flagged as containing spoilers with exact book citations, while the user's saved reading progress stays untouched. Users in `strict` mode never see spoiler offers and cannot trigger overrides.

### Handling *Wings of Fire*'s Non-Linear Reading Order
- **Main Arcs (Books 1–16+):** `arc_1` (Books 1–5), `arc_2` (Books 6–10), `arc_3` (Books 11–15), `arc_4` (Book 16 *The Hybrid Prince* and future releases).
- **Legends (*Darkstalker*, *Dragonslayer*):** Chronologically out-of-order relative to when they should be read to avoid spoilers.
- **Winglets (#1–#5: *Prisoners*, *Assassin*, *Deserter*, *Runaway*, *Hero*) & Companion Books (*A Guide to the Dragon World*):** Side lore tied to specific arcs.
- **Graphic Novels (Main Series & *Legends: Darkstalker*):** Automatically mapped to their prose equivalents via `adapts_book_id`.

---

## 4. Core Data Model

```mermaid
erDiagram
    USER ||--o{ USER_UNLOCKED_BOOK : "has read"
    USER ||--o{ CONVERSATION : "starts"
    BOOK ||--o{ USER_UNLOCKED_BOOK : "unlocked by"
    BOOK ||--o{ LORE_CHUNK : "contains"
    CONVERSATION ||--o{ MESSAGE : "contains"

    USER {
        string id PK
        string display_name
        string spoiler_mode "strict | warn_and_confirm"
        datetime created_at
    }

    BOOK {
        string id PK "e.g. main_01, legends_darkstalker"
        string title
        string series_group "arc_1..arc_4 | legends | winglets | guide | graphic_novel"
        int reading_order
        string adapts_book_id FK
    }

    USER_UNLOCKED_BOOK {
        string user_id FK
        string book_id FK
    }

    LORE_CHUNK {
        string id PK
        string book_id FK
        string chapter
        string entity_tags "JSON list"
        string content
        string embedding_id
    }

    CONVERSATION {
        string id PK
        string user_id FK
        string title
        datetime created_at
    }

    MESSAGE {
        string id PK
        string conversation_id FK
        string role "user | assistant"
        string content
        string citations_json
        datetime created_at
    }
```

---

## 5. Phased Learning & Build Roadmap

- **Phase 0 (Done):** Modern Python environment (`src/` layout, `pyproject.toml`, `.venv`), type-safe config, logging, and `pytest` verification.
- **Phase 1 (Done):** Full canonical *Wings of Fire* catalog (34 books), SQLite + FTS5 database, deterministic Spoiler Shield, metadata-only locked-book warnings, one-time opt-in spoiler reveal, and interactive CLI.
- **Phase 2 (Next):** Embeddings, vector store with metadata pre-filtering, Hybrid Search (BM25 + Cosine Similarity via RRF), and Gemini API RAG with mandatory citations (pluggable for local Ollama).
- **Phase 3:** Mobile-ready FastAPI REST + SSE streaming backend (`/books`, `/users`, `/chat`, `/chat/reveal`, `/conversations`).
- **Phase 4:** Minimal v1 local web chat UI (HTML/CSS/vanilla JS) with interactive Spoiler Shield controls and one-time spoiler reveal confirmation cards.
- **Phase 5:** Automated Evaluation Harness ("Evals") and adversarial spoiler red-teaming targeting 0% spoiler leakage.
- **Phase 6:** Upgrade frontend to **React + TypeScript** and expand to mobile (PWA / React Native).

---

## 6. Locked-In Tech Stack

| Layer | Chosen Stack | Why It Fits |
| :--- | :--- | :--- |
| **Backend Language** | **Python 3.11+** | Industry standard for AI engineering |
| **LLM Provider** | **Gemini API** (pluggable for **Ollama** later) | Fast, capable, free tier to start—swappable for local GPU inference later |
| **API Framework** | **FastAPI** | Clean, type-safe, automatic OpenAPI docs, native async + streaming |
| **Relational + Keyword DB** | **SQLite (with FTS5)** | Zero local setup, real SQL, easy path to PostgreSQL later |
| **Vector Store** | **ChromaDB** (or **Qdrant** local) | Local persistence with strict metadata pre-filtering |
| **Lore Scope** | **Full Catalog (Extensible)** | Books 1–16+ (*The Hybrid Prince*), Graphic Novels, *Legends*, *Winglets* #1–#5, *Guide* |
| **Frontend** | **Minimal HTML/CSS/JS (v1)** → **React + TypeScript (v2)** | Focuses early work on Python/CSE/AI, then bridges smoothly to mobile |
| **Testing & Evals** | **pytest** + custom eval harness | Real CSE testing habits alongside AI evaluation |
