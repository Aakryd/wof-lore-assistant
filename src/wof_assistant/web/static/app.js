/**
 * Wings of Fire Lore Assistant — Phase 4 Vanilla JS Client
 *
 * Features:
 * - Zero external JS dependencies (clean bridge before Phase 6 React + TypeScript)
 * - Extensible theme switcher persisted in localStorage ('dark' default)
 * - Full reader profile CRUD (read-only [preset] cloning + [custom] book picker)
 * - Per-profile isolated private threads with dynamic downgrade redaction support
 * - Live SSE token streaming via fetch() + ReadableStream
 * - Combined #2 + #3 Spoiler Shield UX: Frosted Curtain + Per-Book Pills +
 *   1.1s Press-and-Hold Seal + 1-Click Re-Blur Toggle
 */

const HOLD_DURATION_MS = 1100;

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
  "Does Queen Scarlet survive past Book 1?",
  "What caused Turtle to have a fight with his sister?",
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
  healthDot: document.getElementById("healthDot"),
  healthText: document.getElementById("healthText"),
  themeSelect: document.getElementById("themeSelect"),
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
 */
async function streamChatTurn(payload, { onDelta, onComplete }) {
  const resp = await fetch("/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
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

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventType = "message";
      const dataLines = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const parsed = JSON.parse(dataLines.join("\n"));
      if (eventType === "delta" && onDelta) {
        onDelta(parsed.text || "");
      } else if (eventType === "complete" && onComplete) {
        onComplete(parsed);
      }
    }
  }
}

/* ============================================================================
   Theme & Mobile Sidebar Drawer
   ============================================================================ */

function initTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "dark";
  if ([...els.themeSelect.options].some((o) => o.value === current)) {
    els.themeSelect.value = current;
  } else {
    els.themeSelect.value = "dark";
  }

  els.themeSelect.addEventListener("change", () => {
    const next = els.themeSelect.value;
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
  els.horizonBadge.textContent =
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
          await apiJson(
            `/conversations/${encodeURIComponent(conv.id)}?user_id=${encodeURIComponent(state.activeUserId)}`,
            { method: "DELETE" }
          );
          if (state.activeConversationId === conv.id) {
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
  desc.textContent = active
    ? `Spoiler Shield active (${active.description}). Answers use only your unlocked books—if locked books hold extra lore, a frosted Spoiler Curtain lets you select books and press-and-hold 1.1s for a one-time reveal.`
    : "Select a reader profile and ask any Wings of Fire lore question.";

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
    teaser.textContent =
      `Shielded canon passages (${warning.locked_hit_count} matching entry/entries) ` +
      `exist in ${titles}. Hold the seal below to unlock for this question only.`;

    const controls = document.createElement("div");
    controls.className = "curtain-controls";

    const headerRow = document.createElement("div");
    headerRow.className = "curtain-header-row";

    const title = document.createElement("span");
    title.className = "curtain-title";
    title.textContent =
      `Spoiler Shield Curtain (${warning.locked_hit_count} locked match` +
      `${warning.locked_hit_count === 1 ? "" : "es"}) — toggle books to reveal once:`;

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
      holdBtn.disabled = count === 0 || state.isStreaming;
      holdLabel.textContent =
        count === 0
          ? "Select at least 1 locked book above"
          : `Press & Hold 1.1s to Unseal Curtain (${count} book${count === 1 ? "" : "s"} · This Question Only)`;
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
      if (holdBtn.disabled || state.isStreaming || selectedIds.size === 0) return;
      if (e.type === "pointerdown" && e.button !== 0) return;
      e.preventDefault();
      cancelHold();
      holdStart = performance.now();
      rafId = requestAnimationFrame(stepHold);
    }

    holdBtn.addEventListener("pointerdown", startHold);
    holdBtn.addEventListener("pointerup", cancelHold);
    holdBtn.addEventListener("pointerleave", cancelHold);
    holdBtn.addEventListener("pointercancel", cancelHold);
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

    headerRow.appendChild(title);
    controls.append(headerRow, pillsWrap, holdBtn);
    curtain.append(teaser, controls);
  }

  async function triggerOneTimeReveal(overrideBookIds) {
    if (!questionText || state.isStreaming) return;
    state.isStreaming = true;
    els.sendBtn.disabled = true;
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

    let isBlurred = false;
    function syncBlur() {
      body.classList.toggle("is-blurred", isBlurred);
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
          user_id: state.activeUserId,
          conversation_id: state.activeConversationId,
          question: questionText,
          override_book_ids: overrideBookIds,
        },
        {
          onDelta(chunk) {
            body.textContent += chunk;
            scrollChatToBottom();
          },
          onComplete(finalResp) {
            state.activeConversationId = finalResp.conversation_id;
            if (!body.textContent) {
              body.textContent = finalResp.answer;
            }
            const count = (finalResp.overridden_book_ids || overrideBookIds).length;
            title.textContent =
              `One-Time Spoiler Reveal (${count} locked book${count === 1 ? "" : "s"} ` +
              `· Saved Profile Unchanged)`;
            reblurBtn.hidden = false;
            citesSlot.replaceWith(buildCitationsRow(finalResp.citations));
          },
        }
      );
      await refreshConversations();
    } catch (err) {
      showError(err.message || String(err));
      renderLockedState();
    } finally {
      state.isStreaming = false;
      els.sendBtn.disabled = false;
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

function renderPersistedMessage(msg, prevUserQuestion, conversationId) {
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

    const sync = () => {
      shell.body.classList.toggle("is-blurred", blurred);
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
    if (msg.citations && msg.citations.length) {
      shell.card.appendChild(buildCitationsRow(msg.citations));
    }
    return;
  }

  const shell = createAssistantBubbleShell({
    authorLabel: "Lore Scholar",
    modeTag: msg.is_redacted ? "shielded after profile change" : "",
  });
  shell.body.textContent = msg.content;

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
  state.isStreaming = true;
  els.sendBtn.disabled = true;
  els.sendBtn.textContent = "Streaming...";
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
        user_id: state.activeUserId,
        conversation_id: state.activeConversationId,
        question,
      },
      {
        onDelta(chunk) {
          shell.body.textContent += chunk;
          scrollChatToBottom();
        },
        onComplete(finalResp) {
          state.activeConversationId = finalResp.conversation_id;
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
    await refreshConversations();
  } catch (err) {
    shell.tag.textContent = "error";
    shell.body.textContent = "Unable to complete request.";
    showError(err.message || String(err));
  } finally {
    state.isStreaming = false;
    els.sendBtn.disabled = false;
    els.sendBtn.textContent = "Ask Lore";
  }
}

async function refreshConversations() {
  if (!state.activeUserId) return;
  state.conversations = await apiJson(
    `/conversations?user_id=${encodeURIComponent(state.activeUserId)}`
  );
  renderConversationList();
}

async function loadConversation(conversationId, { includeSpoilers = false } = {}) {
  if (!state.activeUserId) return;
  showError("");
  try {
    const qs = new URLSearchParams({ user_id: state.activeUserId });
    if (includeSpoilers) qs.set("include_spoilers", "true");
    const detail = await apiJson(
      `/conversations/${encodeURIComponent(conversationId)}?${qs.toString()}`
    );
    state.activeConversationId = detail.id;
    renderConversationList();

    els.chatStream.replaceChildren();
    let lastUserQ = "";
    for (let i = 0; i < detail.messages.length; i += 1) {
      const m = detail.messages[i];
      if (m.role === "user") {
        // Hide duplicate user bubble generated by an inline one-time spoiler unseal turn
        const nextMsg = detail.messages[i + 1];
        if (nextMsg && nextMsg.used_spoiler_override && m.content === lastUserQ) {
          continue;
        }
        lastUserQ = m.content;
      }
      renderPersistedMessage(m, lastUserQ, detail.id);
    }
    scrollChatToBottom();
  } catch (err) {
    showError(err.message || String(err));
  }
}

async function switchProfile(newUserId) {
  state.activeUserId = newUserId;
  state.activeConversationId = null;
  try {
    localStorage.setItem("wof_active_user_id", newUserId);
  } catch (_) {}
  renderProfileControls();
  renderWelcomeState();
  await refreshConversations();
}

/* ============================================================================
   Custom Profile Create / Edit / Clone & Delete Modals (<dialog>)
   ============================================================================ */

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
  els.selectedBooksCounter.textContent = `${state.dialogSelectedBooks.size} / ${total} selected`;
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
    els.profileDescInput.value = sourceProfile.description || "";
    state.dialogSelectedBooks = new Set(sourceProfile.unlocked_book_ids);
  } else {
    state.editingUserId = null;
    els.profileNameInput.disabled = false;
    if (sourceProfile) {
      els.profileDialogTitle.textContent = `Clone Preset as Custom Profile`;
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
  dialogEl.addEventListener("click", (e) => {
    if (e.target === dialogEl) {
      dialogEl.close();
    }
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
    state.activeConversationId = null;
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

  els.cancelConfirmBtn.addEventListener("click", () => {
    state.pendingConfirmAction = null;
    els.confirmDialog.close();
  });
  els.acceptConfirmBtn.addEventListener("click", async () => {
    const fn = state.pendingConfirmAction;
    state.pendingConfirmAction = null;
    els.confirmDialog.close();
    if (fn) {
      try {
        await fn();
      } catch (err) {
        showError(err.message || String(err));
      }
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
