"""Local text embeddings. No text leaves this machine.

Two backends:
* `OllamaEmbedder` - a neural embedding model served by a local Ollama.
* `LsaEmbedder` - latent semantic analysis fitted on the runbooks with numpy. It needs no
  download, so retrieval also works offline and in CI.
"""

import math
import re
from collections import Counter
from typing import Protocol

import httpx
import numpy as np
from numpy.typing import NDArray

Vectors = NDArray[np.float64]

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "not",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "then",
        "there",
        "this",
        "to",
        "was",
        "when",
        "which",
        "while",
        "with",
    ]
)


def tokenize(text: str) -> list[str]:
    """Lowercase tokens with light suffix stripping (`timeouts` and `timeout` match)."""
    tokens = []
    for raw in _TOKEN.findall(text.lower()):
        if raw in _STOPWORDS:
            continue
        token = raw
        for suffix in ("ing", "ed", "es", "s"):
            if token.endswith(suffix) and len(token) - len(suffix) >= 4:
                token = token[: -len(suffix)]
                break
        tokens.append(token)
    return tokens


def _normalise(matrix: Vectors) -> Vectors:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> Vectors: ...

    def embed_query(self, text: str) -> Vectors: ...


class LsaEmbedder:
    """TF-IDF followed by a truncated SVD, fitted on the documents it embeds."""

    def __init__(self, dimensions: int = 24) -> None:
        self.name = "lsa"
        self._dimensions = dimensions
        self._vocabulary: dict[str, int] = {}
        self._idf: Vectors = np.zeros(0)
        self._projection: Vectors = np.zeros((0, 0))

    def _tfidf(self, texts: list[str]) -> Vectors:
        matrix = np.zeros((len(texts), len(self._vocabulary)))
        for row, text in enumerate(texts):
            for token, count in Counter(tokenize(text)).items():
                column = self._vocabulary.get(token)
                if column is not None:
                    matrix[row, column] = (1 + math.log(count)) * self._idf[column]
        return _normalise(matrix)

    def embed_documents(self, texts: list[str]) -> Vectors:
        document_frequency = Counter(token for text in texts for token in set(tokenize(text)))
        self._vocabulary = {token: i for i, token in enumerate(sorted(document_frequency))}
        self._idf = np.array(
            [math.log((1 + len(texts)) / (1 + document_frequency[t])) + 1 for t in self._vocabulary]
        )
        tfidf = self._tfidf(texts)
        _, _, components = np.linalg.svd(tfidf, full_matrices=False)
        self._projection = components[: self._dimensions].T
        return _normalise(tfidf @ self._projection)

    def embed_query(self, text: str) -> Vectors:
        vector: Vectors = _normalise(self._tfidf([text]) @ self._projection)[0]
        return vector


class OllamaEmbedder:
    """Embeddings from Ollama's /api/embed, kept on the CPU so the chat model keeps the GPU."""

    def __init__(self, url: str, model: str, timeout_s: float = 60.0) -> None:
        self.name = f"ollama:{model}"
        self._url = url.rstrip("/")
        self._model = model
        self._timeout_s = timeout_s

    def _embed(self, texts: list[str]) -> Vectors:
        response = httpx.post(
            f"{self._url}/api/embed",
            json={"model": self._model, "input": texts, "options": {"num_gpu": 0}},
            timeout=self._timeout_s,
        )
        response.raise_for_status()
        return _normalise(np.array(response.json()["embeddings"], dtype=np.float64))

    def _prefixed(self, kind: str, texts: list[str]) -> list[str]:
        # nomic-embed-text is trained with task prefixes.
        return [f"{kind}: {t}" for t in texts] if "nomic" in self._model else texts

    def embed_documents(self, texts: list[str]) -> Vectors:
        return self._embed(self._prefixed("search_document", texts))

    def embed_query(self, text: str) -> Vectors:
        vector: Vectors = self._embed(self._prefixed("search_query", [text]))[0]
        return vector


def ollama_has_model(url: str, model: str) -> bool:
    try:
        response = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=2.0)
        response.raise_for_status()
        names = {m["name"] for m in response.json().get("models", [])}
    except (httpx.HTTPError, KeyError, ValueError):
        return False
    return model in names or f"{model}:latest" in names
