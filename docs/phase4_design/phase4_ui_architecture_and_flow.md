# Phase 4 Web Chat UI — Architecture & End-to-End Flowcharts

> [!NOTE]
> Companion design blueprint for the Phase 4 Local Web Chat Application (`/`). Open [phase4_ui_preview.html](phase4_ui_preview.html) directly in any browser to test the interactive mockup offline, or view the `.pdf` / `.docx` editions in this same folder.

---

## 1. End-to-End Full-Stack Flowchart (Browser → FastAPI → Spoiler Shield → Gemini/SQLite)

This diagram traces **everything that happens** from opening `http://127.0.0.1:8000` (or `http://<PC-LAN-IP>:8000` on a phone over Wi-Fi) through streaming an answer and interacting with the **Combined #2 + #3 Frosted Spoiler Curtain**:

```mermaid
flowchart TD
    subgraph Browser["Browser Client (HTML + CSS Theme Tokens + Vanilla JS)"]
        Boot["Page Load: Restore data-theme (dark/light) & active user_id from localStorage"]
        Hydrate["Fetch /health, /books, /presets, /users, and /conversations?user_id=..."]
        Ask["User Submits Question (POST /chat/stream via fetch + ReadableStream)"]
        StreamDOM["Render Live SSE 'event: delta' Tokens Into Assistant Bubble"]
        CompleteDOM["Receive 'event: complete' JSON (Citations + SpoilerWarning)"]
        CheckWarn{"spoiler_warning Present & Mode != strict?"}
        SafeOnly["Render Safe Answer + Citation Chips Only"]
        Curtain["Render Frosted Spoiler Curtain + Locked-Book Toggle Pills + 1.1s Hold Button"]
        HoldGate{"User Holds Button >= 1.1s?"}
        CancelHold["Release Early: Reset Progress Bar to 0% (Zero API Calls)"]
        RevealReq["Send One-Time POST /chat/stream With Selected override_book_ids"]
        Unblurred["Render Unblurred One-Time Spoiler Card + 'Re-Blur Curtain' Toggle"]
        LocalBlur["1-Click Local CSS Blur / Unblur Toggle (No Extra API Call)"]
    end

    subgraph FastAPI["FastAPI Layer (api/app.py & schemas.py)"]
        Validate["Validate user_id, Question, Thread Ownership (403 on Cross-Profile) & STRICT Policy"]
        SafeHist["filter_safe_conversation_history: Drop Prior Overrides & Re-Locked Downgrade Turns"]
    end

    subgraph Engine["RAG & Hybrid Spoiler Engine (rag.py, hybrid_search.py, search.py)"]
        Pronoun{"Dangling Pronoun Follow-Up ('her', 'him')?"}
        CheckAnt{"Preceding Safe Turn Entity Count?"}
        Clarify["Short-Circuit: Ask Reader to Clarify Which Dragon/Tribe (0 LLM Calls)"]
        Carry["Carry Obvious Single Entity Into Retrieval Query"]
        PreFilter["SQL Pre-Filter: WHERE book_id IN (Effective Unlocked + GN<->Prose Map)"]
        HybridRRF["Hybrid Search: FTS5 BM25 + float32 Vector Cosine Fused via RRF (k=60)"]
        BlindPeek["Metadata-Only Locked-Book Peek (Phrase-Exact Anchors / Boolean-AND)"]
        NetCheck{"Wi-Fi / Gemini Available?"}
        OfflineFTS["Graceful Offline Fallback: Local SQLite FTS5 Passages + Citations"]
        ZeroHits{"0 Allowed Passages Matched?"}
        ZeroShort["Short-Circuit: Skip LLM Call (0% Pretraining Spoiler Risk)"]
        GeminiStream["Stream Grounded Answer (<lore_context> Only + Inline Citations)"]
    end

    subgraph DB["SQLite WAL Storage (data/wof_lore.db)"]
        Persist["Create Conversation (If New) & Persist User + Assistant Messages Atomically"]
    end

    Boot --> Hydrate --> Ask --> Validate --> SafeHist --> Pronoun
    Pronoun -- "No (Explicit Entity / Concept)" --> PreFilter
    Pronoun -- "Yes" --> CheckAnt
    CheckAnt -- "0 or 2+ Entities (Ambiguous)" --> Clarify --> Persist
    CheckAnt -- "1 Entity (Obvious)" --> Carry --> PreFilter

    PreFilter --> HybridRRF
    PreFilter --> BlindPeek
    HybridRRF --> NetCheck
    NetCheck -- "ConnectError / 503" --> OfflineFTS --> Persist
    NetCheck -- "Online" --> ZeroHits
    ZeroHits -- "Yes (Locked Topic)" --> ZeroShort --> Persist
    ZeroHits -- "No (Hits Found)" --> GeminiStream --> StreamDOM
    GeminiStream --> Persist
    Persist --> CompleteDOM --> CheckWarn

    CheckWarn -- "No" --> SafeOnly
    CheckWarn -- "Yes" --> Curtain --> HoldGate
    HoldGate -- "Released < 1.1s" --> CancelHold --> Curtain
    HoldGate -- "Held 1.1s" --> RevealReq --> Validate
    RevealReq -. "Streams Into Curtain" .-> Unblurred
    Unblurred <--> LocalBlur
```

---

## 2. Finite State Machine (FSM): Combined #2 + #3 Spoiler Curtain

From an Electrical Engineering perspective, the **Combined #2 + #3 Spoiler Curtain** is a 5-state deterministic UI state machine attached to any message carrying a `spoiler_warning`:

```mermaid
stateDiagram-v2
    [*] --> FrostedLocked: spoiler_warning returned (warn_and_confirm)

    state "1. FrostedLocked (Default Safe)" as FrostedLocked
    state "2. HoldingSeal (0ms -> 1100ms Fill)" as HoldingSeal
    state "3. StreamingReveal (One-Time SSE)" as StreamingReveal
    state "4. UnblurredSpoiler (Readable)" as UnblurredSpoiler
    state "5. ReBlurredCurtain (Frosted Locally)" as ReBlurredCurtain

    FrostedLocked --> FrostedLocked: Toggle Locked-Book Chips (1..N selected)
    FrostedLocked --> HoldingSeal: pointerdown (if >= 1 book selected)
    HoldingSeal --> FrostedLocked: pointerup / pointerleave before 1.1s (Reset to 0%)
    HoldingSeal --> StreamingReveal: Hold reaches 1.1s (POST /chat/stream with override_book_ids)
    StreamingReveal --> UnblurredSpoiler: event complete (Saved UserProfile untouched!)
    UnblurredSpoiler --> ReBlurredCurtain: Click "Re-Blur Curtain" (Instant CSS blur)
    ReBlurredCurtain --> UnblurredSpoiler: Click "Unblur Curtain" (Instant CSS unblur)
```

### Design Rationale for Combining #2 and #3
1. **Zero Accidental Mobile Triggers (#2 Hold-to-Unseal):** Tapping or scrolling past a chat bubble on a phone touchscreen cannot trigger a continuous `1.1s` `pointerdown` hold—releasing early resets the gold progress bar to `0%` with zero network calls.
2. **Selective Per-Book Control:** Before holding the seal, you can uncheck specific later books (e.g., unseal *Legends: Darkstalker* while keeping *Book 10: Darkness of Dragons* or *Book 16: The Hybrid Prince* locked).
3. **Shoulder-Surfing & Reload Privacy (#3 Re-Blur Curtain):** Clicking **`Re-Blur Curtain`** restores the frosted glass locally in CSS without re-querying the backend—and future turns in the same thread still automatically exclude that one-time override via `filter_safe_conversation_history()`.

---

## 3. Wire-Level Sequence Diagram (SSE Streaming & Theme/Profile Lifecycle)

```mermaid
sequenceDiagram
    actor Reader as Reader (Desktop or Phone)
    participant UI as Browser Web UI (/)
    participant API as FastAPI (wof-api)
    participant DB as SQLite (WAL)
    participant LLM as Gemini 3.5 Flash-Lite

    Reader->>UI: Open http://127.0.0.1:8000
    UI->>UI: Apply saved theme (data-theme="dark" default)
    UI->>API: GET /health, /books, /presets, /users
    API->>DB: Read catalog & profiles
    API-->>UI: 34 books, 8 presets, [preset] + [custom] profiles
    UI->>API: GET /conversations?user_id=reader_book1
    API-->>UI: Only reader_book1's private threads

    Reader->>UI: Ask "Tell me about Sunny"
    UI->>API: POST /chat/stream {user_id, question}
    API->>DB: Pre-filtered FTS5 + Vector RRF (main_01/gn_01 only) + Locked Peek
    API->>LLM: Stream grounded prompt (<lore_context> = Book 1 only)
    loop Token Chunks
        LLM-->>API: Token delta
        API-->>UI: SSE event: delta {"text": "..."}
        UI->>UI: Append text live to chat bubble
    end
    API->>DB: Persist conversation & 2 messages
    API-->>UI: SSE event: complete {citations, spoiler_warning: [main_05]}
    UI->>UI: Render Frosted Curtain + [Book 5] pill + 1.1s Hold Seal

    Reader->>UI: Hold "Break Spoiler Seal" for 1.1s
    UI->>API: POST /chat/stream {user_id, conversation_id, question, override_book_ids: ["main_05"]}
    API->>LLM: Stream one-time override (<lore_context> = Book 1 + Book 5 [SPOILER])
    API-->>UI: SSE deltas + complete (used_spoiler_override: true)
    UI->>UI: Unblur Curtain + Show "Re-Blur Curtain" button (Profile remains Book 1!)
```

---

## 4. Phase 4 Frontend Module Layout

- `src/wof_assistant/web/static/index.html` — Semantic HTML5 app shell (`<aside>` profile/thread drawer, `<main>` streaming chat, native `<dialog>` custom profile book-picker).
- `src/wof_assistant/web/static/styles.css` — Extensible CSS Custom Property theme engine (`[data-theme="dark"]` default, `[data-theme="light"]`, `[data-theme="seawing"]`, `[data-theme="rainwing"]`) + responsive desktop/mobile layout + frosted-glass blur transitions.
- `src/wof_assistant/web/static/app.js` — Dependency-free ES module handling `fetch` + `ReadableStream` SSE parsing, `pointerdown` `1.1s` hold-to-unseal state machine, re-blur toggling, and XSS-safe DOM updates (`textContent`).
- `src/wof_assistant/api/app.py` — Mounts `GET /` and `/static/*` alongside `/docs`.
