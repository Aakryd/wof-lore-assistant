/**
 * Wings of Fire Lore Assistant — Phase 4 Vanilla JS Client
 *
 * Features:
 * - Zero external JS dependencies (clean bridge before Phase 6 React + TypeScript)
 * - Extensible theme switcher persisted in localStorage ('dark' default)
 * - Full reader profile CRUD (read-only [preset] cloning + [custom] book picker)
 * - Per-profile isolated private threads with dynamic downgrade redaction support
 * - Live SSE token streaming via fetch() + ReadableStream + AbortController guards
 * - Combined #2 + #3 Spoiler Shield UX: Frosted Curtain + Per-Book Pills +
 *   1.1s Press-and-Hold Seal + 1-Click Re-Blur Toggle
 */

const HOLD_DURATION_MS = 1100;
const DEFAULT_DESC_PLACEHOLDER = "Auto-generated from your selected books when blank";

const SERIES_GROUP_LABELS = {
  arc_1: "Arc 1 — The Dragonet Prophecy (Books 1–5)",
  arc_2: "Arc 2 — The Jade Mountain Prophecy (Books 6–10)",
  arc_3: "Arc 3 — The Lost Continent Prophecy (Books 11–15)",
  arc_4: "Arc 4 — Book 16+",
  legends: "Legends",
  winglets: "Winglets",
  guide: "Official Companion Guide",
  graphic_novel: "Graphic Novel Adaptations",
};

const STARTER_PROMPTS = [
  "Tell me about Sunny",
  "Why is Clay fireproof?",
  "Who is Fatespeaker?",
  "Does Queen Scarlet survive past Book 1?",
];

const state = {
  health: null,
  books: [],
  presets: [],
  users: [],
  activeUserId: null,
  conversations: [],
  activeConversationId: null,
  isStreaming: false,
  viewEpoch: 0,
  streamAbortController: null,
  dialogMode: "create", // 'create' | 'edit'
  editingUserId: null,
  dialogSelectedBooks: new Set(),
  pendingConfirmAction: null,
};

// DOM Elements
const els = {
  sidebar: document.getElementById("sidebar"),
  sidebarBackdrop: document.getElementById("sidebarBackdrop"),
  mobileMenuBtn: document.getElementById("mobileMenuBtn"),
  closeSidebarBtn: document.getElementById("closeSidebarBtn"),
  profileSelect: document.getElementById("profileSelect"),
  profileKindBadge: document.getElementById("profileKindBadge"),
  profileDescription: document.getElementById("profileDescription"),
  newProfileBtn: document.getElementById("newProfileBtn"),
  editProfileBtn: document.getElementById("editProfileBtn"),
  deleteProfileBtn: document.getElementById("deleteProfileBtn"),
  newChatBtn: document.getElementById("newChatBtn"),
  conversationList: document.getElementById("conversationList"),
  horizonBadge: document.getElementById("horizonBadge"),
  horizonText: document.getElementById("horizonText"),
  healthDot: document.getElementById("healthDot"),
  healthText: document.getElementById("healthText"),
  themeSelect: document.getElementById("themeSelect"),
  helpBtn: document.getElementById("helpBtn"),
  footerHelpBtn: document.getElementById("footerHelpBtn"),
  errorBanner: document.getElementById("errorBanner"),
  chatStream: document.getElementById("chatStream"),
  chatForm: document.getElementById("chatForm"),
  questionInput: document.getElementById("questionInput"),
  sendBtn: document.getElementById("sendBtn"),
  // Profile <dialog>
  profileDialog: document.getElementById("profileDialog"),
  profileDialogForm: document.getElementById("profileDialogForm"),
  profileDialogTitle: document.getElementById("profileDialogTitle"),
  closeProfileDialogBtn: document.getElementById("closeProfileDialogBtn"),
  cancelProfileDialogBtn: document.getElementById("cancelProfileDialogBtn"),
  profileDialogError: document.getElementById("profileDialogError"),
  profileNameInput: document.getElementById("profileNameInput"),
  profileModeSelect: document.getElementById("profileModeSelect"),
  profileDescInput: document.getElementById("profileDescInput"),
  presetQuickSelect: document.getElementById("presetQuickSelect"),
  applyPresetBtn: document.getElementById("applyPresetBtn"),
  clearBooksBtn: document.getElementById("clearBooksBtn"),
  selectedBooksCounter: document.getElementById("selectedBooksCounter"),
  bookGroupsContainer: document.getElementById("bookGroupsContainer"),
  saveProfileBtn: document.getElementById("saveProfileBtn"),
  // Confirm <dialog>
  confirmDialog: document.getElementById("confirmDialog"),
  confirmDialogTitle: document.getElementById("confirmDialogTitle"),
  confirmDialogMessage: document.getElementById("confirmDialogMessage"),
  cancelConfirmBtn: document.getElementById("cancelConfirmBtn"),
  acceptConfirmBtn: document.getElementById("acceptConfirmBtn"),
  // Help & Legal <dialog>
  helpDialog: document.getElementById("helpDialog"),
  closeHelpDialogBtn: document.getElementById("closeHelpDialogBtn"),
  doneHelpDialogBtn: document.getElementById("doneHelpDialogBtn"),
};

function getActiveUser() {
  return state.users.find((u) => u.id === state.activeUserId) || null;
}

function showError(message) {
  if (!message) {
    els.errorBanner.hidden = true;
    els.errorBanner.textContent = "";
    return;
  }
  els.errorBanner.textContent = message;
  els.errorBanner.hidden = false;
}

/**
 * Keep `state.isStreaming`, the Ask Lore button, and every rendered
 * `.hold-seal-btn` in the chat DOM strictly synchronized so curtains built
 * inside SSE `onComplete()` never remain stuck disabled (`P4-B1`).
 */
function setStreamingState(active) {
  state.isStreaming = active;
  els.sendBtn.disabled = active;
  els.sendBtn.textContent = active ? "Streaming..." : "Ask Lore";
  for (const btn of document.querySelectorAll(".hold-seal-btn")) {
    const count = Number(btn.dataset.selectedCount || "0");
    btn.disabled = active || count === 0;
  }
}

/**
 * Increment the active view generation and abort any in-flight SSE stream
 * whenever switching profiles, switching threads, or starting a new chat so an
 * older profile's stream can never leak into a newly selected profile (`P4-S1`).
 */
function bumpViewEpoch() {
  state.viewEpoch += 1;
  if (state.streamAbortController) {
    state.streamAbortController.abort();
    state.streamAbortController = null;
  }
  setStreamingState(false);
  return state.viewEpoch;
}

async function apiJson(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(path, { ...options, headers });
  if (resp.status === 204) {
    return null;
  }
  let data = null;
  try {
    data = await resp.json();
  } catch (_) {
    data = null;
  }
  if (!resp.ok) {
    const detail =
      (data && (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))) ||
      `Request failed (HTTP ${resp.status})`;
    throw new Error(detail);
  }
  return data;
}

/**
 * Stream Server-Sent Events from POST /chat/stream via fetch + ReadableStream.
 * Flushes trailing UTF-8 bytes on EOF and fails cleanly if the stream terminates
 * before receiving an `event: complete` payload (`P4-C1`).
 */
async function streamChatTurn(payload, { signal, onDelta, onComplete }) {
  const resp = await fetch("/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });

  if (!resp.ok) {
    let detail = `Chat request failed (HTTP ${resp.status})`;
    try {
      const errJson = await resp.json();
      if (errJson && errJson.detail) {
        detail = typeof errJson.detail === "string" ? errJson.detail : JSON.stringify(errJson.detail);
      }
    } catch (_) {}
    throw new Error(detail);
  }

  if (!resp.body) {
    throw new Error("Streaming response body unavailable in this browser.");
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let sawComplete = false;

  function processEventBlock(block) {
    if (!block || !block.trim()) return;
    let eventType = "message";
    const dataLines = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    const parsed = JSON.parse(dataLines.join("\n"));
    if (eventType === "delta" && onDelta) {
      onDelta(parsed.text || "");
    } else if (eventType === "complete") {
      sawComplete = true;
      if (onComplete) onComplete(parsed);
    }
  }

  while (true) {
    const { value, done } = await reader.read();
    if (done) {
      buffer += decoder.decode();
      break;
    }
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";
    for (const block of blocks) {
      processEventBlock(block);
    }
  }

  if (buffer.trim()) {
    for (const block of buffer.split(/\r?\n\r?\n/)) {
      processEventBlock(block);
    }
  }

  if (!sawComplete) {
    throw new Error("Connection closed before the response finished streaming. Please try again.");
  }
}

/* ============================================================================
   Theme & Mobile Sidebar Drawer
   ============================================================================ */

function initTheme() {
  const validThemes = new Set([...els.themeSelect.options].map((o) => o.value));
  const raw = document.documentElement.getAttribute("data-theme") || "dark";
  const current = validThemes.has(raw) ? raw : "dark";
  document.documentElement.setAttribute("data-theme", current);
  els.themeSelect.value = current;

  els.themeSelect.addEventListener("change", () => {
    const next = validThemes.has(els.themeSelect.value) ? els.themeSelect.value : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("wof_theme", next);
    } catch (_) {}
  });
}

function setMobileSidebarOpen(open) {
  els.sidebar.classList.toggle("is-open", open);
  els.sidebarBackdrop.hidden = !open;
}

/* ============================================================================
   Rendering: Health, Profile Header, Thread List & Welcome View
   ============================================================================ */

function renderHealth() {
  if (!state.health) return;
  const ready = Boolean(state.health.ai_ready);
  els.healthDot.classList.toggle("is-degraded", !ready);
  els.healthText.textContent = ready
    ? `${state.health.llm_model} · Hybrid RRF`
    : "Local Retrieval Fallback Mode";
  if (state.health.provider_warning) {
    els.healthText.title = state.health.provider_warning;
  }
}

function renderProfileControls() {
  els.profileSelect.replaceChildren();
  for (const user of state.users) {
    const opt = document.createElement("option");
    opt.value = user.id;
    const tag = user.is_preset ? "[preset]" : "[custom]";
    const noun = user.unlocked_count === 1 ? "book" : "books";
    opt.textContent = `${tag} ${user.display_name} (${user.unlocked_count} ${noun})`;
    if (user.id === state.activeUserId) opt.selected = true;
    els.profileSelect.appendChild(opt);
  }

  const active = getActiveUser();
  if (!active) return;

  els.profileKindBadge.textContent = active.is_preset ? "PRESET · READ-ONLY" : "CUSTOM · EDITABLE";
  els.profileKindBadge.classList.toggle("badge-custom", !active.is_preset);
  els.profileDescription.textContent = active.description;

  els.editProfileBtn.textContent = active.is_preset ? "Clone Preset" : "Edit Books";
  els.deleteProfileBtn.hidden = active.is_preset;

  const totalBooks = state.books.length || 34;
  const modeLabel = active.spoiler_mode === "strict" ? "Strict Shield" : "Warn & Confirm";
  const targetHorizonEl = els.horizonText || els.horizonBadge;
  targetHorizonEl.textContent =
    `${active.unlocked_count} / ${totalBooks} Books ` +
    `(Effective: ${active.effective_unlocked_count}) · ${modeLabel}`;
}

function renderConversationList() {
  els.conversationList.replaceChildren();
  if (!state.conversations.length) {
    const empty = document.createElement("div");
    empty.className = "empty-threads";
    empty.textContent = "No saved threads for this profile yet.";
    els.conversationList.appendChild(empty);
    return;
  }

  for (const conv of state.conversations) {
    const item = document.createElement("div");
    item.className = "thread-item" + (conv.id === state.activeConversationId ? " is-active" : "");
    item.setAttribute("role", "listitem");

    const titleBtn = document.createElement("button");
    titleBtn.type = "button";
    titleBtn.className = "thread-title-btn";
    titleBtn.textContent = conv.title;
    titleBtn.title = conv.title;
    titleBtn.addEventListener("click", () => {
      loadConversation(conv.id);
      setMobileSidebarOpen(false);
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "thread-delete-btn";
    delBtn.textContent = "✕";
    delBtn.title = "Delete conversation";
    delBtn.setAttribute("aria-label", `Delete conversation ${conv.title}`);
    delBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      openConfirmDialog(
        "Delete Conversation",
        `Permanently delete '${conv.title}' for this profile?`,
        async () => {
          const ownerId = state.activeUserId;
          if (state.activeConversationId === conv.id) {
            bumpViewEpoch();
          }
          await apiJson(
            `/conversations/${encodeURIComponent(conv.id)}?user_id=${encodeURIComponent(ownerId)}`,
            { method: "DELETE" }
          );
          if (state.activeUserId === ownerId && state.activeConversationId === conv.id) {
            state.activeConversationId = null;
            renderWelcomeState();
          }
          await refreshConversations();
        }
      );
    });

    item.append(titleBtn, delBtn);
    els.conversationList.appendChild(item);
  }
}

function renderWelcomeState() {
  els.chatStream.replaceChildren();
  const active = getActiveUser();

  const card = document.createElement("div");
  card.className = "welcome-card";

  const title = document.createElement("h1");
  title.className = "welcome-title";
  title.textContent = active
    ? `Welcome, ${active.display_name}`
    : "Wings of Fire Lore Assistant";

  const desc = document.createElement("p");
  desc.className = "welcome-text";
  desc.textContent = "Ask any Wings of Fire lore question within your reading horizon.";

  const chipsWrap = document.createElement("div");
  chipsWrap.className = "starter-chips";
  for (const sample of STARTER_PROMPTS) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "starter-chip";
    chip.textContent = sample;
    chip.addEventListener("click", () => {
      els.questionInput.value = sample;
      submitQuestion(sample);
    });
    chipsWrap.appendChild(chip);
  }

  card.append(title, desc, chipsWrap);
  els.chatStream.appendChild(card);
}

function toggleInfoPopover(badgeEl, popoverId) {
  const pop = document.getElementById(popoverId);
  if (!pop || !badgeEl) return;

  if (typeof pop.showPopover === "function") {
    const isOpen = pop.matches(":popover-open");
    if (isOpen) {
      pop.hidePopover();
      return;
    }
    pop.showPopover();
  } else {
    pop.hidden = !pop.hidden;
    if (pop.hidden) return;
  }

  const rect = badgeEl.getBoundingClientRect();
  const popW = pop.offsetWidth || 270;
  const popH = pop.offsetHeight || 110;
  const left = Math.max(10, Math.min(rect.left - 6, window.innerWidth - popW - 10));
  const top = Math.max(10, Math.min(rect.bottom + 7, window.innerHeight - popH - 10));
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

/* ============================================================================
   Chat Message DOM Builders & Combined #2 + #3 Frosted Spoiler Curtain
   ============================================================================ */

function scrollChatToBottom() {
  els.chatStream.scrollTop = els.chatStream.scrollHeight;
}

function appendUserBubble(questionText) {
  const welcome = els.chatStream.querySelector(".welcome-card");
  if (welcome) welcome.remove();

  const row = document.createElement("div");
  row.className = "msg-row msg-row-user";

  const bubble = document.createElement("div");
  bubble.className = "msg-user";
  bubble.textContent = questionText;

  row.appendChild(bubble);
  els.chatStream.appendChild(row);
  scrollChatToBottom();
}

function buildCitationsRow(citations) {
  const wrap = document.createElement("div");
  wrap.className = "citations-row";
  if (!citations || !citations.length) return wrap;

  for (const cite of citations) {
    const chip = document.createElement("span");
    chip.className = "citation-chip" + (cite.is_spoiler ? " is-spoiler" : "");
    const suffix = cite.is_spoiler ? " [SPOILER]" : "";
    chip.textContent = `[${cite.book_title}, ${cite.chapter}]${suffix}`;
    chip.title = cite.title || "";
    wrap.appendChild(chip);
  }
  return wrap;
}

/**
 * Combined #2 + #3 Frosted Spoiler Curtain:
 * - State 1: FrostedLocked (blurred teaser + toggleable book chips + 1.1s press-and-hold seal)
 * - State 2: HoldingSeal (0..1100ms progress bar; releasing early cancels cleanly)
 * - State 3: StreamingReveal (streams one-time override directly inside the curtain)
 * - States 4/5: UnblurredSpoiler <-> ReBlurredCurtain (1-click local CSS blur toggle)
 */
function buildLockedSpoilerCurtain({ warning, questionText }) {
  const active = getActiveUser();
  if (!warning || !warning.locked_books || !warning.locked_books.length) return null;
  if (active && active.spoiler_mode === "strict") return null;

  const selectedIds = new Set(warning.locked_books.map((b) => b.id));
  const curtain = document.createElement("div");
  curtain.className = "spoiler-curtain";

  function renderLockedState() {
    curtain.replaceChildren();

    const teaser = document.createElement("div");
    teaser.className = "curtain-teaser";
    const titles = warning.locked_books.map((b) => b.title).join(", ");
    const hitCount = Math.max(warning.locked_hit_count || 0, warning.locked_books.length);
    teaser.textContent =
      `Shielded canon passages (${hitCount} matching entry/entries) ` +
      `exist in ${titles}. Hold the seal below to unlock for this question only.`;

    const controls = document.createElement("div");
    controls.className = "curtain-controls";

    const headerRow = document.createElement("div");
    headerRow.className = "curtain-header-row";

    const titleWrap = document.createElement("span");
    titleWrap.className = "label-with-info";

    const title = document.createElement("span");
    title.className = "curtain-title";
    title.textContent =
      `Spoiler Shield Curtain (${hitCount} locked match` +
      `${hitCount === 1 ? "" : "es"}) — toggle books to reveal once`;

    const infoBtn = document.createElement("button");
    infoBtn.type = "button";
    infoBtn.className = "info-badge";
    infoBtn.textContent = "i";
    infoBtn.setAttribute("aria-label", "About One-Time Spoiler Curtain");
    infoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleInfoPopover(infoBtn, "infoPopCurtain");
    });

    titleWrap.append(title, infoBtn);

    const pillsWrap = document.createElement("div");
    pillsWrap.className = "book-pills";

    const holdBtn = document.createElement("button");
    holdBtn.type = "button";
    holdBtn.className = "hold-seal-btn";

    const holdFill = document.createElement("div");
    holdFill.className = "hold-fill";

    const holdLabel = document.createElement("span");
    holdLabel.className = "hold-label";
    holdBtn.append(holdFill, holdLabel);

    function syncHoldButtonLabel() {
      const count = selectedIds.size;
      holdBtn.dataset.selectedCount = String(count);
      holdBtn.disabled = count === 0 || state.isStreaming;
      holdLabel.textContent =
        count === 0
          ? "Select at least 1 locked book above"
          : `Press & Hold to Unseal Curtain (${count} book${count === 1 ? "" : "s"} · This Question Only)`;
    }

    for (const book of warning.locked_books) {
      const pill = document.createElement("button");
      pill.type = "button";
      const updatePill = () => {
        const on = selectedIds.has(book.id);
        pill.className = "book-pill" + (on ? " is-selected" : "");
        pill.textContent = `${on ? "✓ " : "+ "}${book.title}`;
        pill.setAttribute("aria-pressed", String(on));
      };
      updatePill();
      pill.addEventListener("click", () => {
        if (selectedIds.has(book.id)) selectedIds.delete(book.id);
        else selectedIds.add(book.id);
        updatePill();
        syncHoldButtonLabel();
      });
      pillsWrap.appendChild(pill);
    }

    syncHoldButtonLabel();

    let rafId = null;
    let holdStart = 0;

    function cancelHold() {
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      holdFill.style.width = "0%";
    }

    function stepHold(now) {
      if (!curtain.isConnected || state.isStreaming) {
        cancelHold();
        return;
      }
      const elapsed = now - holdStart;
      const pct = Math.min(100, (elapsed / HOLD_DURATION_MS) * 100);
      holdFill.style.width = `${pct}%`;
      if (pct >= 100) {
        cancelHold();
        triggerOneTimeReveal([...selectedIds]);
        return;
      }
      rafId = requestAnimationFrame(stepHold);
    }

    function startHold(e) {
      if (!curtain.isConnected || holdBtn.disabled || state.isStreaming || selectedIds.size === 0) {
        return;
      }
      if (e.type === "pointerdown" && e.button !== 0) return;
      e.preventDefault();
      cancelHold();
      holdStart = performance.now();
      rafId = requestAnimationFrame(stepHold);
    }

    holdBtn.addEventListener("contextmenu", (e) => e.preventDefault());
    holdBtn.addEventListener("pointerdown", startHold);
    holdBtn.addEventListener("pointerup", cancelHold);
    holdBtn.addEventListener("pointerleave", cancelHold);
    holdBtn.addEventListener("pointercancel", cancelHold);
    holdBtn.addEventListener("blur", cancelHold);
    holdBtn.addEventListener("keydown", (e) => {
      if ((e.key === " " || e.key === "Enter") && !e.repeat) {
        startHold(e);
      }
    });
    holdBtn.addEventListener("keyup", (e) => {
      if (e.key === " " || e.key === "Enter") {
        cancelHold();
      }
    });

    headerRow.appendChild(titleWrap);
    controls.append(headerRow, pillsWrap, holdBtn);
    curtain.append(teaser, controls);
  }

  async function triggerOneTimeReveal(overrideBookIds) {
    if (!questionText || state.isStreaming || !curtain.isConnected) return;

    const myEpoch = state.viewEpoch;
    const myUserId = state.activeUserId;
    const abortCtrl = new AbortController();
    state.streamAbortController = abortCtrl;

    setStreamingState(true);
    showError("");

    curtain.replaceChildren();
    const headerRow = document.createElement("div");
    headerRow.className = "curtain-header-row";

    const title = document.createElement("span");
    title.className = "curtain-title";
    title.textContent = "Unsealing One-Time Spoiler Curtain...";

    const reblurBtn = document.createElement("button");
    reblurBtn.type = "button";
    reblurBtn.className = "btn btn-secondary btn-sm";
    reblurBtn.textContent = "Re-Blur Curtain";
    reblurBtn.hidden = true;

    headerRow.append(title, reblurBtn);

    const body = document.createElement("div");
    body.className = "curtain-reveal-body";
    body.textContent = "";

    const citesSlot = document.createElement("div");
    curtain.append(headerRow, body, citesSlot);

    let citesEl = null;
    let isBlurred = false;
    function syncBlur() {
      body.classList.toggle("is-blurred", isBlurred);
      if (citesEl) citesEl.classList.toggle("is-blurred", isBlurred);
      reblurBtn.textContent = isBlurred ? "Unblur Curtain" : "Re-Blur Curtain";
    }
    reblurBtn.addEventListener("click", () => {
      isBlurred = !isBlurred;
      syncBlur();
    });
    body.addEventListener("click", () => {
      if (isBlurred) {
        isBlurred = false;
        syncBlur();
      }
    });

    try {
      await streamChatTurn(
        {
          user_id: myUserId,
          conversation_id: state.activeConversationId,
          question: questionText,
          override_book_ids: overrideBookIds,
        },
        {
          signal: abortCtrl.signal,
          onDelta(chunk) {
            if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
            body.textContent += chunk;
            scrollChatToBottom();
          },
          onComplete(finalResp) {
            if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
            state.activeConversationId = finalResp.conversation_id;
            setStreamingState(false);

            if (!body.textContent) {
              body.textContent = finalResp.answer;
            }
            const revealedSet = expandEquivalentBookIds([
              ...overrideBookIds,
              ...(finalResp.overridden_book_ids || []),
            ]);
            const count = overrideBookIds.length;
            const fallbackSuffix = finalResp.degraded_error ? " · Offline Local Fallback" : "";
            title.textContent =
              `One-Time Spoiler Reveal (${count} locked book${count === 1 ? "" : "s"} ` +
              `· Saved Profile Unchanged${fallbackSuffix})`;
            reblurBtn.hidden = false;
            if (finalResp.citations && finalResp.citations.length) {
              citesEl = buildCitationsRow(finalResp.citations);
              citesEl.classList.toggle("is-blurred", isBlurred);
              citesSlot.replaceWith(citesEl);
            } else {
              citesSlot.remove();
            }

            // If the reader deliberately unchecked some books, keep a fresh
            // curtain below for the remaining unrevealed book(s).
            const remainingBooks = warning.locked_books.filter((b) => !revealedSet.has(b.id));
            if (remainingBooks.length && curtain.parentElement) {
              const nextCurtain = buildLockedSpoilerCurtain({
                warning: {
                  locked_books: remainingBooks,
                  locked_hit_count: remainingBooks.length,
                },
                questionText,
              });
              if (nextCurtain) {
                curtain.insertAdjacentElement("afterend", nextCurtain);
              }
            }
          },
        }
      );
      if (myEpoch === state.viewEpoch && myUserId === state.activeUserId) {
        await refreshConversations();
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
      showError(err.message || String(err));
      renderLockedState();
    } finally {
      if (state.streamAbortController === abortCtrl) {
        state.streamAbortController = null;
      }
      if (myEpoch === state.viewEpoch) {
        setStreamingState(false);
      }
    }
  }

  renderLockedState();
  return curtain;
}

function createAssistantBubbleShell({ authorLabel = "Lore Scholar", modeTag = "" } = {}) {
  const row = document.createElement("div");
  row.className = "msg-row msg-row-assistant";

  const card = document.createElement("div");
  card.className = "msg-assistant";

  const header = document.createElement("div");
  header.className = "msg-header";

  const author = document.createElement("span");
  author.className = "msg-author";
  author.textContent = authorLabel;

  const tag = document.createElement("span");
  tag.className = "msg-mode-tag";
  tag.textContent = modeTag;

  header.append(author, tag);

  const body = document.createElement("p");
  body.className = "msg-body";

  card.append(header, body);
  row.appendChild(card);
  els.chatStream.appendChild(row);
  scrollChatToBottom();

  return { row, card, author, tag, body };
}

function renderPersistedMessage(msg, prevUserQuestion, conversationId, { includeSpoilers = false } = {}) {
  if (msg.role === "user") {
    appendUserBubble(msg.content);
    return;
  }

  // Persisted one-time spoiler override message -> render inside a Re-Blurrable Curtain
  // (starts blurred on reload for shoulder-surfing safety!)
  if (msg.used_spoiler_override && !msg.is_redacted) {
    const shell = createAssistantBubbleShell({
      authorLabel: "Lore Scholar · One-Time Spoiler Reveal",
      modeTag: "saved profile unchanged",
    });
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "btn btn-secondary btn-sm";
    let blurred = true;
    shell.body.textContent = msg.content;
    shell.body.classList.add("is-blurred");
    toggleBtn.textContent = "Unblur Curtain";

    let persistedCites = null;
    if (msg.citations && msg.citations.length) {
      persistedCites = buildCitationsRow(msg.citations);
      persistedCites.classList.add("is-blurred");
    }

    const sync = () => {
      shell.body.classList.toggle("is-blurred", blurred);
      if (persistedCites) persistedCites.classList.toggle("is-blurred", blurred);
      toggleBtn.textContent = blurred ? "Unblur Curtain" : "Re-Blur Curtain";
    };
    toggleBtn.addEventListener("click", () => {
      blurred = !blurred;
      sync();
    });
    shell.body.addEventListener("click", () => {
      if (blurred) {
        blurred = false;
        sync();
      }
    });

    shell.card.querySelector(".msg-header").appendChild(toggleBtn);
    if (persistedCites) {
      shell.card.appendChild(persistedCites);
    }
    return;
  }

  const isRevealedDowngrade =
    includeSpoilers && msg.contains_locked_spoilers && !msg.is_redacted;

  const shell = createAssistantBubbleShell({
    authorLabel: "Lore Scholar",
    modeTag: msg.is_redacted
      ? "shielded after profile change"
      : isRevealedDowngrade
        ? "viewing now-locked reply"
        : "",
  });
  shell.body.textContent = msg.content;

  // Allow 1-click re-shielding after opting into viewing a downgraded thread!
  if (isRevealedDowngrade) {
    const reshieldBtn = document.createElement("button");
    reshieldBtn.type = "button";
    reshieldBtn.className = "btn btn-secondary btn-sm";
    reshieldBtn.textContent = "Re-Shield Now-Locked Replies";
    reshieldBtn.addEventListener("click", () => {
      loadConversation(conversationId, { includeSpoilers: false });
    });
    shell.card.querySelector(".msg-header").appendChild(reshieldBtn);
  }

  // If message was redacted due to a profile downgrade in warn_and_confirm mode,
  // allow a deliberate opt-in reload with include_spoilers=true.
  const active = getActiveUser();
  if (msg.is_redacted && active && active.spoiler_mode !== "strict") {
    const revealDowngradedBtn = document.createElement("button");
    revealDowngradedBtn.type = "button";
    revealDowngradedBtn.className = "btn btn-secondary btn-sm";
    revealDowngradedBtn.textContent = "View Earlier Now-Locked Reply";
    revealDowngradedBtn.addEventListener("click", () => {
      loadConversation(conversationId, { includeSpoilers: true });
    });
    shell.card.appendChild(revealDowngradedBtn);
  }

  if (msg.citations && msg.citations.length) {
    shell.card.appendChild(buildCitationsRow(msg.citations));
  }

  if (msg.spoiler_warning && prevUserQuestion) {
    const curtain = buildLockedSpoilerCurtain({
      warning: msg.spoiler_warning,
      questionText: prevUserQuestion,
    });
    if (curtain) shell.card.appendChild(curtain);
  }
}

/* ============================================================================
   Chat Submission & Conversation Loading
   ============================================================================ */

async function submitQuestion(rawText) {
  const question = (rawText || "").trim();
  if (!question || state.isStreaming || !state.activeUserId) return;

  showError("");
  const myEpoch = state.viewEpoch;
  const myUserId = state.activeUserId;
  const abortCtrl = new AbortController();
  state.streamAbortController = abortCtrl;

  setStreamingState(true);
  els.questionInput.value = "";
  autoResizeTextarea();

  appendUserBubble(question);
  const shell = createAssistantBubbleShell({
    authorLabel: "Lore Scholar",
    modeTag: "streaming...",
  });

  try {
    await streamChatTurn(
      {
        user_id: myUserId,
        conversation_id: state.activeConversationId,
        question,
      },
      {
        signal: abortCtrl.signal,
        onDelta(chunk) {
          if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
          shell.body.textContent += chunk;
          scrollChatToBottom();
        },
        onComplete(finalResp) {
          if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
          state.activeConversationId = finalResp.conversation_id;
          // Clear streaming state BEFORE building the Spoiler Curtain so its
          // 1.1s Press & Hold button renders enabled immediately (`P4-B1`).
          setStreamingState(false);

          if (!shell.body.textContent) {
            shell.body.textContent = finalResp.answer;
          }

          if (finalResp.retrieval_mode === "clarification_needed") {
            shell.card.classList.add("is-clarification");
            shell.author.textContent = "Lore Scholar · Clarification Needed";
            shell.tag.textContent = "";
          } else if (finalResp.degraded_error) {
            shell.tag.textContent = "offline local fallback";
          } else {
            shell.tag.textContent = finalResp.retrieval_mode || "";
          }

          if (finalResp.citations && finalResp.citations.length) {
            shell.card.appendChild(buildCitationsRow(finalResp.citations));
          }

          if (finalResp.spoiler_warning) {
            const curtain = buildLockedSpoilerCurtain({
              warning: finalResp.spoiler_warning,
              questionText: question,
            });
            if (curtain) shell.card.appendChild(curtain);
          }
          scrollChatToBottom();
        },
      }
    );
    if (myEpoch === state.viewEpoch && myUserId === state.activeUserId) {
      await refreshConversations();
    }
  } catch (err) {
    if (err && err.name === "AbortError") return;
    if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
    shell.tag.textContent = "error";
    if (!shell.body.textContent) {
      shell.body.textContent = "Unable to complete request.";
    }
    showError(err.message || String(err));
  } finally {
    if (state.streamAbortController === abortCtrl) {
      state.streamAbortController = null;
    }
    if (myEpoch === state.viewEpoch) {
      setStreamingState(false);
    }
  }
}

async function refreshConversations() {
  const targetUserId = state.activeUserId;
  if (!targetUserId) return;
  const list = await apiJson(
    `/conversations?user_id=${encodeURIComponent(targetUserId)}`
  );
  if (state.activeUserId !== targetUserId) return;
  state.conversations = list;
  renderConversationList();
}

async function loadConversation(conversationId, { includeSpoilers = false } = {}) {
  if (!state.activeUserId) return;
  const myEpoch = bumpViewEpoch();
  const myUserId = state.activeUserId;
  showError("");

  try {
    const qs = new URLSearchParams({ user_id: myUserId });
    if (includeSpoilers) qs.set("include_spoilers", "true");
    const detail = await apiJson(
      `/conversations/${encodeURIComponent(conversationId)}?${qs.toString()}`
    );
    if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;

    state.activeConversationId = detail.id;
    renderConversationList();

    els.chatStream.replaceChildren();
    let lastUserQ = "";
    const msgs = detail.messages || [];

    for (let i = 0; i < msgs.length; i += 1) {
      const m = msgs[i];
      if (m.role === "user") {
        // Hide duplicate user bubble generated by an inline one-time spoiler unseal turn
        // (including when subsequently redacted after switching to Strict Shield!).
        const nextMsg = msgs[i + 1];
        if (
          nextMsg &&
          (nextMsg.used_spoiler_override || nextMsg.is_redacted) &&
          m.content === lastUserQ
        ) {
          continue;
        }
        lastUserQ = m.content;
        renderPersistedMessage(m, lastUserQ, detail.id, { includeSpoilers });
        continue;
      }

      // Subtract any locked books already unsealed in immediately following
      // inline override turns for the same question (`P4-U1`).
      let msgToRender = m;
      if (m.spoiler_warning && m.spoiler_warning.locked_books) {
        const revealedIds = new Set();
        let j = i + 1;
        while (j + 1 < msgs.length) {
          const nextU = msgs[j];
          const nextA = msgs[j + 1];
          if (
            nextU.role === "user" &&
            nextU.content === lastUserQ &&
            nextA.role === "assistant" &&
            nextA.used_spoiler_override
          ) {
            for (const bid of nextA.overridden_book_ids || []) {
              revealedIds.add(bid);
            }
            for (const c of nextA.citations || []) {
              if (c.is_spoiler && c.book_id) revealedIds.add(c.book_id);
            }
            j += 2;
          } else {
            break;
          }
        }
        if (revealedIds.size > 0) {
          const expandedRevealed = expandEquivalentBookIds(revealedIds);
          const remaining = m.spoiler_warning.locked_books.filter(
            (b) => !expandedRevealed.has(b.id)
          );
          msgToRender = {
            ...m,
            spoiler_warning: remaining.length
              ? {
                  locked_books: remaining,
                  locked_hit_count: remaining.length,
                }
              : null,
          };
        }
      }

      renderPersistedMessage(msgToRender, lastUserQ, detail.id, { includeSpoilers });
    }
    scrollChatToBottom();
  } catch (err) {
    if (myEpoch !== state.viewEpoch || myUserId !== state.activeUserId) return;
    showError(err.message || String(err));
  }
}

async function switchProfile(newUserId) {
  const myEpoch = bumpViewEpoch();
  state.activeUserId = newUserId;
  state.activeConversationId = null;
  state.conversations = [];
  showError("");
  try {
    localStorage.setItem("wof_active_user_id", newUserId);
  } catch (_) {}
  renderProfileControls();
  renderConversationList();
  renderWelcomeState();
  try {
    await refreshConversations();
  } catch (err) {
    if (myEpoch === state.viewEpoch && state.activeUserId === newUserId) {
      showError(err.message || String(err));
    }
  }
}

/* ============================================================================
   Custom Profile Create / Edit / Clone & Delete Modals (<dialog>)
   ============================================================================ */

function expandEquivalentBookIds(rawIds) {
  const expanded = new Set(rawIds);
  for (const b of state.books) {
    if (!b.adapts_book_id) continue;
    if (expanded.has(b.id)) expanded.add(b.adapts_book_id);
    if (expanded.has(b.adapts_book_id)) expanded.add(b.id);
  }
  return expanded;
}

function computeEffectiveBookCount(selectedSet) {
  return expandEquivalentBookIds(selectedSet).size;
}

function renderDialogBookGroups() {
  els.bookGroupsContainer.replaceChildren();
  const byGroup = new Map();
  for (const book of state.books) {
    if (!byGroup.has(book.series_group)) byGroup.set(book.series_group, []);
    byGroup.get(book.series_group).push(book);
  }

  for (const [groupKey, label] of Object.entries(SERIES_GROUP_LABELS)) {
    const books = byGroup.get(groupKey);
    if (!books || !books.length) continue;

    const card = document.createElement("div");
    card.className = "book-group-card";

    const header = document.createElement("div");
    header.className = "book-group-header";

    const title = document.createElement("span");
    title.className = "book-group-title";
    title.textContent = label;

    const groupToggleBtn = document.createElement("button");
    groupToggleBtn.type = "button";
    groupToggleBtn.className = "btn btn-secondary btn-sm";
    const allChecked = books.every((b) => state.dialogSelectedBooks.has(b.id));
    groupToggleBtn.textContent = allChecked ? "Uncheck Group" : "Select Group";
    groupToggleBtn.addEventListener("click", () => {
      const currentlyAll = books.every((b) => state.dialogSelectedBooks.has(b.id));
      for (const b of books) {
        if (currentlyAll) state.dialogSelectedBooks.delete(b.id);
        else state.dialogSelectedBooks.add(b.id);
      }
      renderDialogBookGroups();
      updateSelectedBooksCounter();
    });

    header.append(title, groupToggleBtn);

    const grid = document.createElement("div");
    grid.className = "book-group-grid";

    for (const book of books) {
      const lbl = document.createElement("label");
      lbl.className = "book-checkbox-label";

      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state.dialogSelectedBooks.has(book.id);
      cb.addEventListener("change", () => {
        if (cb.checked) state.dialogSelectedBooks.add(book.id);
        else state.dialogSelectedBooks.delete(book.id);
        renderDialogBookGroups();
        updateSelectedBooksCounter();
      });

      const span = document.createElement("span");
      span.textContent = book.title;

      lbl.append(cb, span);
      grid.appendChild(lbl);
    }

    card.append(header, grid);
    els.bookGroupsContainer.appendChild(card);
  }
}

function updateSelectedBooksCounter() {
  const total = state.books.length || 34;
  const selected = state.dialogSelectedBooks.size;
  const effective = computeEffectiveBookCount(state.dialogSelectedBooks);
  els.selectedBooksCounter.textContent =
    effective !== selected
      ? `${selected} / ${total} selected (${effective} effective)`
      : `${selected} / ${total} selected`;
}

function openProfileDialog(mode, sourceProfile = null) {
  state.dialogMode = mode; // 'create' | 'edit'
  els.profileDialogError.hidden = true;
  els.profileDialogError.textContent = "";

  els.presetQuickSelect.replaceChildren();
  for (const p of state.presets) {
    const opt = document.createElement("option");
    opt.value = p.key;
    opt.textContent = `${p.label} (${p.book_count})`;
    if (p.key === "main_arcs_all") opt.selected = true;
    els.presetQuickSelect.appendChild(opt);
  }

  if (mode === "edit" && sourceProfile && !sourceProfile.is_preset) {
    state.editingUserId = sourceProfile.id;
    els.profileDialogTitle.textContent = `Edit Profile: ${sourceProfile.display_name}`;
    els.profileNameInput.value = sourceProfile.display_name;
    els.profileNameInput.disabled = true;
    els.profileModeSelect.value = sourceProfile.spoiler_mode;
    if (sourceProfile.is_auto_description) {
      els.profileDescInput.value = "";
      els.profileDescInput.placeholder = `Auto: ${sourceProfile.description} (leave blank to auto-update)`;
    } else {
      els.profileDescInput.value = sourceProfile.description || "";
      els.profileDescInput.placeholder = DEFAULT_DESC_PLACEHOLDER;
    }
    state.dialogSelectedBooks = new Set(sourceProfile.unlocked_book_ids);
  } else {
    state.editingUserId = null;
    els.profileNameInput.disabled = false;
    els.profileDescInput.placeholder = DEFAULT_DESC_PLACEHOLDER;
    if (sourceProfile) {
      els.profileDialogTitle.textContent = "Clone Preset as Custom Profile";
      els.profileNameInput.value = `${sourceProfile.display_name} (Custom)`;
      els.profileModeSelect.value = sourceProfile.spoiler_mode;
      els.profileDescInput.value = "";
      state.dialogSelectedBooks = new Set(sourceProfile.unlocked_book_ids);
    } else {
      els.profileDialogTitle.textContent = "Create Custom Reader Profile";
      els.profileNameInput.value = "";
      els.profileModeSelect.value = "warn_and_confirm";
      els.profileDescInput.value = "";
      const defaultPreset = state.presets.find((p) => p.key === "main_arcs_all");
      state.dialogSelectedBooks = new Set(defaultPreset ? defaultPreset.book_ids : []);
    }
  }

  renderDialogBookGroups();
  updateSelectedBooksCounter();
  els.profileDialog.showModal();
}

async function handleSaveProfile(e) {
  e.preventDefault();
  els.profileDialogError.hidden = true;
  els.saveProfileBtn.disabled = true;

  const bookIds = [...state.dialogSelectedBooks];
  const spoilerMode = els.profileModeSelect.value;
  const rawDesc = els.profileDescInput.value.trim();

  try {
    if (state.dialogMode === "edit" && state.editingUserId) {
      const updated = await apiJson(`/users/${encodeURIComponent(state.editingUserId)}`, {
        method: "PUT",
        body: JSON.stringify({
          unlocked_book_ids: bookIds,
          spoiler_mode: spoilerMode,
          description: rawDesc || "auto",
        }),
      });
      state.users = await apiJson("/users");
      // Abort any pre-edit in-flight stream so pre-downgrade spoilers can never
      // finish streaming into a newly downgraded or STRICT-mode profile.
      bumpViewEpoch();
      state.activeUserId = updated.id;
      renderProfileControls();
      els.profileDialog.close();
      // Re-apply dynamic self-shielding if viewing an active thread after a downgrade/mode change!
      if (state.activeConversationId) {
        await loadConversation(state.activeConversationId);
      } else {
        renderWelcomeState();
      }
    } else {
      const name = els.profileNameInput.value.trim();
      if (!name) {
        throw new Error("Please enter a profile display name.");
      }
      const created = await apiJson("/users", {
        method: "POST",
        body: JSON.stringify({
          display_name: name,
          unlocked_book_ids: bookIds,
          spoiler_mode: spoilerMode,
          description: rawDesc || null,
        }),
      });
      state.users = await apiJson("/users");
      els.profileDialog.close();
      await switchProfile(created.id);
    }
  } catch (err) {
    els.profileDialogError.textContent = err.message || String(err);
    els.profileDialogError.hidden = false;
  } finally {
    els.saveProfileBtn.disabled = false;
  }
}

function openConfirmDialog(title, message, onAccept) {
  els.confirmDialogTitle.textContent = title;
  els.confirmDialogMessage.textContent = message;
  state.pendingConfirmAction = onAccept;
  els.confirmDialog.showModal();
}

function enableDialogBackdropDismiss(dialogEl) {
  let backdropPointerDown = false;
  dialogEl.addEventListener("pointerdown", (e) => {
    backdropPointerDown = e.target === dialogEl;
  });
  dialogEl.addEventListener("click", (e) => {
    if (backdropPointerDown && e.target === dialogEl) {
      dialogEl.close();
    }
    backdropPointerDown = false;
  });
}

function autoResizeTextarea() {
  const el = els.questionInput;
  el.style.height = "auto";
  el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
}

/* ============================================================================
   Event Wiring & Startup Initialization
   ============================================================================ */

function bindEvents() {
  initTheme();

  els.mobileMenuBtn.addEventListener("click", () => setMobileSidebarOpen(true));
  els.closeSidebarBtn.addEventListener("click", () => setMobileSidebarOpen(false));
  els.sidebarBackdrop.addEventListener("click", () => setMobileSidebarOpen(false));

  els.profileSelect.addEventListener("change", () => {
    switchProfile(els.profileSelect.value);
  });

  els.newChatBtn.addEventListener("click", () => {
    bumpViewEpoch();
    state.activeConversationId = null;
    showError("");
    renderConversationList();
    renderWelcomeState();
    setMobileSidebarOpen(false);
    els.questionInput.focus();
  });

  els.newProfileBtn.addEventListener("click", () => openProfileDialog("create", null));
  els.editProfileBtn.addEventListener("click", () => {
    const active = getActiveUser();
    if (!active) return;
    if (active.is_preset) {
      openProfileDialog("create", active);
    } else {
      openProfileDialog("edit", active);
    }
  });

  els.deleteProfileBtn.addEventListener("click", () => {
    const active = getActiveUser();
    if (!active || active.is_preset) return;
    openConfirmDialog(
      "Delete Custom Profile",
      `Permanently delete custom profile '${active.display_name}' and its private chat threads?`,
      async () => {
        bumpViewEpoch();
        await apiJson(`/users/${encodeURIComponent(active.id)}`, { method: "DELETE" });
        state.users = await apiJson("/users");
        const fallback = state.users[0] ? state.users[0].id : null;
        if (fallback) await switchProfile(fallback);
      }
    );
  });

  els.applyPresetBtn.addEventListener("click", () => {
    const preset = state.presets.find((p) => p.key === els.presetQuickSelect.value);
    if (!preset) return;
    state.dialogSelectedBooks = new Set(preset.book_ids);
    renderDialogBookGroups();
    updateSelectedBooksCounter();
  });

  els.clearBooksBtn.addEventListener("click", () => {
    state.dialogSelectedBooks.clear();
    renderDialogBookGroups();
    updateSelectedBooksCounter();
  });

  els.profileDialogForm.addEventListener("submit", handleSaveProfile);
  els.closeProfileDialogBtn.addEventListener("click", () => els.profileDialog.close());
  els.cancelProfileDialogBtn.addEventListener("click", () => els.profileDialog.close());
  enableDialogBackdropDismiss(els.profileDialog);

  if (els.helpDialog) {
    const openHelp = () => els.helpDialog.showModal();
    if (els.helpBtn) els.helpBtn.addEventListener("click", openHelp);
    if (els.footerHelpBtn) els.footerHelpBtn.addEventListener("click", openHelp);
    if (els.closeHelpDialogBtn) {
      els.closeHelpDialogBtn.addEventListener("click", () => els.helpDialog.close());
    }
    if (els.doneHelpDialogBtn) {
      els.doneHelpDialogBtn.addEventListener("click", () => els.helpDialog.close());
    }
    enableDialogBackdropDismiss(els.helpDialog);
  }

  for (const badge of document.querySelectorAll("[data-info-popover]")) {
    badge.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleInfoPopover(badge, badge.dataset.infoPopover);
    });
  }

  els.confirmDialog.addEventListener("close", () => {
    state.pendingConfirmAction = null;
  });
  els.cancelConfirmBtn.addEventListener("click", () => {
    state.pendingConfirmAction = null;
    els.confirmDialog.close();
  });
  els.acceptConfirmBtn.addEventListener("click", async () => {
    const fn = state.pendingConfirmAction;
    state.pendingConfirmAction = null;
    els.acceptConfirmBtn.disabled = true;
    els.confirmDialog.close();
    try {
      if (fn) {
        await fn();
      }
    } catch (err) {
      showError(err.message || String(err));
    } finally {
      els.acceptConfirmBtn.disabled = false;
    }
  });
  enableDialogBackdropDismiss(els.confirmDialog);

  els.questionInput.addEventListener("input", autoResizeTextarea);
  els.questionInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion(els.questionInput.value);
    }
  });

  els.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    submitQuestion(els.questionInput.value);
  });
}

async function initApp() {
  bindEvents();
  try {
    const [health, books, presets, users] = await Promise.all([
      apiJson("/health"),
      apiJson("/books"),
      apiJson("/presets"),
      apiJson("/users"),
    ]);
    state.health = health;
    state.books = books;
    state.presets = presets;
    state.users = users;

    renderHealth();

    let savedUid = null;
    try {
      savedUid = localStorage.getItem("wof_active_user_id");
    } catch (_) {}

    const initialUser =
      users.find((u) => u.id === savedUid) ||
      users.find((u) => u.id === "reader_book1") ||
      users[0];

    if (initialUser) {
      await switchProfile(initialUser.id);
    }
  } catch (err) {
    showError(`Failed to connect to Wings of Fire API: ${err.message || err}`);
  }
}

initApp();
