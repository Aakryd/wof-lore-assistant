"""Pluggable Embedding and LLM provider interfaces (Gemini, Ollama, and offline test fakes).

By programming against lightweight `Protocol` interfaces instead of hard-coding
a single vendor SDK across the app, we can:
- Use Gemini API right now (`gemini-embedding-001` + `gemini-3.5-flash-lite`)
- Swap in local Ollama models on your PC later with zero changes to RAG logic
- Run fast, deterministic unit tests completely offline with zero API calls
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.error
import urllib.request
from collections.abc import Iterator, Sequence
from typing import Protocol

from wof_assistant.config import LLMProvider, Settings
from wof_assistant.models import ConfigurationError, LLMServiceError

_WORD_RE = re.compile(r"[a-z0-9]+")


class EmbeddingProvider(Protocol):
    """Interface for turning text into dense semantic vectors."""

    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed lore passages for storage in the vector index."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a user's question for retrieval against stored documents."""
        ...


class LLMClient(Protocol):
    """Interface for generating grounded answers from a system + user prompt."""

    @property
    def model_name(self) -> str: ...

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str: ...


class GeminiEmbeddingProvider:
    """Google Gemini embeddings via the official `google-genai` SDK.

    Uses asymmetric task types (`RETRIEVAL_DOCUMENT` vs `RETRIEVAL_QUERY`) and
    Matryoshka `output_dimensionality` for compact, high-precision vectors.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-001",
        dimensions: int = 768,
    ) -> None:
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return f"gemini:{self._model}:{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._embed(list(texts), task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], task_type="RETRIEVAL_QUERY")[0]

    def _embed(self, texts: list[str], *, task_type: str) -> list[list[float]]:
        from google.genai import errors, types

        try:
            response = self._client.models.embed_content(
                model=self._model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=self._dimensions,
                ),
            )
        except errors.APIError as exc:
            code = getattr(exc, "code", None)
            msg = getattr(exc, "message", None) or str(exc)
            raise LLMServiceError(
                f"Gemini embedding service error (HTTP {code}): {msg}",
                status_code=code if isinstance(code, int) else None,
            ) from exc
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(
                f"Gemini embedding network/transport error ({type(exc).__name__}): {exc}",
            ) from exc

        if not response.embeddings:
            raise LLMServiceError("Gemini embed_content returned no embeddings.")
        vectors = [list(emb.values or ()) for emb in response.embeddings]
        if len(vectors) != len(texts):
            raise LLMServiceError(
                f"Gemini embed_content returned {len(vectors)} embeddings for {len(texts)} inputs."
            )
        if any(len(vec) == 0 for vec in vectors):
            raise LLMServiceError("Gemini embed_content returned an empty embedding vector.")
        return vectors


class GeminiLLMClient:
    """Google Gemini text generation via the official `google-genai` SDK."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model

    @property
    def model_name(self) -> str:
        return f"gemini:{self._model}"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        from google.genai import errors, types

        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                ),
            )
        except errors.APIError as exc:
            code = getattr(exc, "code", None)
            msg = getattr(exc, "message", None) or str(exc)
            raise LLMServiceError(
                f"Gemini model temporarily unavailable (HTTP {code}): {msg}",
                status_code=code if isinstance(code, int) else None,
            ) from exc
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(
                f"Gemini network/transport error ({type(exc).__name__}): {exc}",
            ) from exc

        return (response.text or "").strip()

    def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> Iterator[str]:
        from google.genai import errors, types

        try:
            stream = self._client.models.generate_content_stream(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                ),
            )
            for chunk in stream:
                text = chunk.text or ""
                if text:
                    yield text
        except errors.APIError as exc:
            code = getattr(exc, "code", None)
            msg = getattr(exc, "message", None) or str(exc)
            raise LLMServiceError(
                f"Gemini model temporarily unavailable (HTTP {code}): {msg}",
                status_code=code if isinstance(code, int) else None,
            ) from exc
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(
                f"Gemini network/transport error ({type(exc).__name__}): {exc}",
            ) from exc


class OllamaEmbeddingProvider:
    """Local Ollama embedding adapter using standard HTTP (zero extra deps)."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "nomic-embed-text",
        dimensions: int = 768,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return f"ollama:{self._model}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {"model": self._model, "input": list(texts)}
        data = _post_json(f"{self._base_url}/api/embed", payload)
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or not embeddings or not embeddings[0]:
            raise LLMServiceError(
                f"Ollama /api/embed returned no embeddings: {data}"
            )
        if len(embeddings) != len(texts):
            raise LLMServiceError(
                f"Ollama /api/embed returned {len(embeddings)} embeddings for {len(texts)} inputs."
            )
        dim = len(embeddings[0])
        if dim <= 0 or any(not isinstance(vec, list) or len(vec) != dim for vec in embeddings):
            raise LLMServiceError("Ollama /api/embed returned invalid vector dimensions.")
        self._dimensions = dim
        return [[float(x) for x in vec] for vec in embeddings]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class OllamaLLMClient:
    """Local Ollama chat completion adapter using standard HTTP."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model

    @property
    def model_name(self) -> str:
        return f"ollama:{self._model}"

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> str:
        payload = {
            "model": self._model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = _post_json(f"{self._base_url}/api/chat", payload)
        return str(data.get("message", {}).get("content", "")).strip()

    def generate_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.2,
    ) -> Iterator[str]:
        payload = {
            "model": self._model,
            "stream": True,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        url = f"{self._base_url}/api/chat"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60.0) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8").strip()
                    if not line:
                        continue
                    item = json.loads(line)
                    chunk = str(item.get("message", {}).get("content", ""))
                    if chunk:
                        yield chunk
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMServiceError(
                f"Could not reach local Ollama server at {url}. Is Ollama running?"
            ) from exc
        except (json.JSONDecodeError, ValueError) as exc:
            raise LLMServiceError(
                f"Malformed JSON stream from local Ollama server at {url}: {exc}"
            ) from exc


class LocalHashEmbeddingProvider:
    """Deterministic feature-hashing embedder for offline tests & local debugging.

    Maps words and character trigrams into a fixed-length unit vector via SHA-256
    hashing. Unlike neural embeddings, it cannot understand deep synonyms, but it
    is 100% deterministic, fast, and requires zero network calls or API keys.
    """

    def __init__(self, dimensions: int = 128) -> None:
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return f"local-hash:{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _WORD_RE.findall(text.lower())
        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 2.0))
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    features.append((f"g:{tok[i:i + 3]}", 0.5))

        for feat, weight in features:
            digest = hashlib.sha256(feat.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Build the configured EmbeddingProvider from application Settings."""
    if settings.llm_provider is LLMProvider.GEMINI:
        if not settings.has_gemini_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not set. Copy `.env.example` to `.env` and add "
                "your Gemini API key from https://aistudio.google.com/ (or switch "
                "WOF_LLM_PROVIDER=ollama for local models)."
            )
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key or "",
            model=settings.gemini_embedding_model,
            dimensions=settings.embedding_dimensions,
        )

    if settings.llm_provider is LLMProvider.OLLAMA:
        return OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_embedding_model,
            dimensions=settings.embedding_dimensions,
        )

    raise ConfigurationError(f"Unsupported provider: {settings.llm_provider}")


def create_llm_client(settings: Settings) -> LLMClient:
    """Build the configured LLMClient from application Settings."""
    if settings.llm_provider is LLMProvider.GEMINI:
        if not settings.has_gemini_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not set. Copy `.env.example` to `.env` and add "
                "your Gemini API key from https://aistudio.google.com/ (or switch "
                "WOF_LLM_PROVIDER=ollama for local models)."
            )
        return GeminiLLMClient(
            api_key=settings.gemini_api_key or "",
            model=settings.gemini_model,
        )

    if settings.llm_provider is LLMProvider.OLLAMA:
        return OllamaLLMClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
        )

    raise ConfigurationError(f"Unsupported provider: {settings.llm_provider}")


def _post_json(url: str, payload: dict[str, object], timeout: float = 60.0) -> dict[str, object]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMServiceError(
            f"Could not reach local Ollama server at {url}. Is Ollama running?"
        ) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMServiceError(
            f"Malformed JSON response from local Ollama server at {url}: {exc}"
        ) from exc
