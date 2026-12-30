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
    assert 'id="themeSelect"' in html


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
