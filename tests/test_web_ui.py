"""Phase 4 tests: Local Web Chat UI static asset serving, theme tokens, and XSS safety."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from wof_assistant.api.app import create_app
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.providers import LocalHashEmbeddingProvider


class _StubLLM:
    @property
    def model_name(self) -> str:
        return "mock:web-ui"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        return "Stub answer [The Dragonet Prophecy, Ch. 1-5]."


@pytest.fixture()
def web_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)
    conn = get_connection(":memory:", check_same_thread=False)
    app = create_app(
        settings,
        conn=conn,
        llm_client=_StubLLM(),
        embedder=LocalHashEmbeddingProvider(dimensions=64),
    )
    with TestClient(app) as client:
        yield client
    conn.close()


def test_root_serves_phase4_html_shell_with_dark_default_and_dialogs(
    web_client: TestClient,
) -> None:
    resp = web_client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert resp.headers.get("cache-control") == "no-cache"

    html = resp.text
    assert 'data-theme="dark"' in html
    assert 'href="/static/styles.css"' in html
    assert 'src="/static/app.js"' in html
    assert 'id="profileDialog"' in html
    assert 'id="confirmDialog"' in html
    assert 'id="helpDialog"' in html
    assert 'id="themeSelect"' in html
    assert 'popover="auto"' in html
    assert 'data-info-popover="infoPopProfile"' in html
    assert "Tui T. Sutherland" in html
    assert "Scholastic Inc." in html


def test_static_css_exposes_extensible_theme_tokens_and_curtain_styles(
    web_client: TestClient,
) -> None:
    resp = web_client.get("/static/styles.css")
    assert resp.status_code == 200
    assert "text/css" in resp.headers["content-type"]

    css = resp.text
    for theme in ("dark", "light", "seawing", "rainwing"):
        assert f'html[data-theme="{theme}"]' in css
    assert ".spoiler-curtain" in css
    assert ".hold-seal-btn" in css
    assert ".is-blurred" in css


def test_static_js_enforces_xss_safe_dom_apis_and_hold_to_unseal_curtain(
    web_client: TestClient,
) -> None:
    resp = web_client.get("/static/app.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]

    js = resp.text
    assert "HOLD_DURATION_MS = 1100" in js
    assert "Press & Hold to Unseal Curtain" in js
    assert "Press & Hold 1.1s" not in js
    assert "toggleInfoPopover" in js
    assert "streamChatTurn" in js
    assert "buildLockedSpoilerCurtain" in js
    assert "Re-Blur Curtain" in js
    # Security invariant: untrusted strings must never be injected via innerHTML!
    assert "innerHTML" not in js


def test_web_root_stays_excluded_from_openapi_while_docs_remain_active(
    web_client: TestClient,
) -> None:
    openapi = web_client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/" not in openapi.json()["paths"]
    assert web_client.get("/docs").status_code == 200


def test_head_root_returns_200_ok(web_client: TestClient) -> None:
    resp = web_client.head("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]

    fav_ico = web_client.get("/favicon.ico")
    assert fav_ico.status_code == 200
    assert web_client.head("/favicon.ico").status_code == 200
    assert "/favicon.ico" not in web_client.get("/openapi.json").json()["paths"]

    fav_svg = web_client.get("/static/favicon.svg")
    assert fav_svg.status_code == 200
    assert "svg" in fav_svg.headers["content-type"]


def test_static_css_prevents_mobile_modal_overflow_ios_zoom_and_touch_callout(
    web_client: TestClient,
) -> None:
    css = web_client.get("/static/styles.css").text
    assert "#presetQuickSelect" in css
    assert "max-width: 100%;" in css
    assert "min-width: 0;" in css
    assert "-webkit-touch-callout: none;" in css
    assert "font-size: 16px;" in css


def test_static_js_enforces_hold_button_reenable_abort_guards_and_curtain_dedup(
    web_client: TestClient,
) -> None:
    js = web_client.get("/static/app.js").text

    # P4-B1: setStreamingState(false) must run BEFORE buildLockedSpoilerCurtain inside submitQuestion
    submit_idx = js.index("async function submitQuestion")
    submit_slice = js[submit_idx:]
    clear_idx = submit_slice.index("setStreamingState(false);")
    curtain_idx = submit_slice.index("buildLockedSpoilerCurtain({")
    assert clear_idx < curtain_idx

    # P4-S1, P4-U1, P4-U2, P4-U4, P4-C1, R5-U2 guards
    assert "AbortController" in js
    assert "bumpViewEpoch" in js
    assert 'addEventListener("contextmenu"' in js
    assert "sawComplete" in js
    assert "computeEffectiveBookCount" in js
    assert "expandEquivalentBookIds" in js
    assert "backdropPointerDown" in js
    assert "Offline Local Fallback" in js
    assert "is_auto_description" in js
    assert "innerHTML" not in js

    # R5-U2: handleSaveProfile must call bumpViewEpoch() when editing an active profile
    save_idx = js.index("async function handleSaveProfile")
    save_slice = js[save_idx:]
    assert "bumpViewEpoch();" in save_slice

    css = web_client.get("/static/styles.css").text
    assert ".citations-row.is-blurred" in css
    assert ".info-badge" in css
    assert ".info-popover" in css
    assert ".help-cards-grid" in css
