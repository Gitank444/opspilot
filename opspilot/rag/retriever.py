"""Hybrid runbook search: BM25 and embeddings merged with reciprocal rank fusion."""

import logging
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import httpx
import numpy as np

from opspilot.config import Settings, get_settings
from opspilot.rag.embeddings import (
    Embedder,
    LsaEmbedder,
    OllamaEmbedder,
    ollama_has_model,
    tokenize,
)

logger = logging.getLogger(__name__)
RUNBOOK_DIR = Path(__file__).parent / "runbooks"
_RRF_K = 60


class Chunk(NamedTuple):
    citation: str  # for example "RB-003#diagnosis"
    title: str
    section: str
    text: str
    source: str

    @property
    def searchable(self) -> str:
        return f"{self.title}. {self.section}. {self.text}"


class SearchHit(NamedTuple):
    chunk: Chunk
    score: float
    keyword_rank: int | None
    semantic_rank: int


def load_chunks(directory: Path = RUNBOOK_DIR) -> list[Chunk]:
    chunks = []
    for path in sorted(directory.glob("*.md")):
        head, *sections = re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
        title = head.strip().removeprefix("# ")
        runbook_id = "-".join(path.stem.split("-")[:2])
        for section in sections:
            name, _, body = section.partition("\n")
            chunks.append(
                Chunk(
                    f"{runbook_id}#{name.strip().lower()}",
                    title,
                    name.strip(),
                    body.strip(),
                    path.name,
                )
            )
    return chunks


class Bm25:
    """Okapi BM25 over tokenised documents."""

    def __init__(self, documents: list[str], k1: float = 1.5, b: float = 0.75) -> None:
        self._k1, self._b = k1, b
        self._counts = [Counter(tokenize(d)) for d in documents]
        self._lengths = [sum(c.values()) for c in self._counts]
        self._average = sum(self._lengths) / max(len(documents), 1)
        self._df = Counter(token for counts in self._counts for token in counts)

    def scores(self, query: str) -> list[float]:
        total = len(self._counts)
        result = []
        for counts, length in zip(self._counts, self._lengths, strict=True):
            score = 0.0
            for token in tokenize(query):
                tf = counts.get(token, 0)
                if tf:
                    df = self._df[token]
                    idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
                    norm = self._k1 * (1 - self._b + self._b * length / self._average)
                    score += idf * tf * (self._k1 + 1) / (tf + norm)
            result.append(score)
        return result


class HybridRetriever:
    def __init__(self, embedder: Embedder, chunks: list[Chunk] | None = None) -> None:
        self.chunks = chunks if chunks is not None else load_chunks()
        texts = [c.searchable for c in self.chunks]
        self._bm25 = Bm25(texts)
        self._embedder = embedder
        self._vectors = embedder.embed_documents(texts)

    @property
    def backend(self) -> str:
        return f"bm25+{self._embedder.name}"

    def search(self, query: str, limit: int = 3) -> list[SearchHit]:
        keyword = self._bm25.scores(query)
        # Chunks without any keyword match get no keyword rank instead of an arbitrary one.
        keyword_order = sorted(
            (i for i, s in enumerate(keyword) if s > 0), key=lambda i: -keyword[i]
        )
        similarity = self._vectors @ self._embedder.embed_query(query)
        semantic_order = [int(i) for i in np.argsort(-similarity, kind="stable")]
        keyword_rank = {index: rank for rank, index in enumerate(keyword_order, 1)}
        hits = []
        for semantic_rank, index in enumerate(semantic_order, 1):
            rank = keyword_rank.get(index)
            score = 1 / (_RRF_K + semantic_rank) + (1 / (_RRF_K + rank) if rank else 0.0)
            hits.append(SearchHit(self.chunks[index], score, rank, semantic_rank))
        return sorted(hits, key=lambda h: -h.score)[:limit]


def build_retriever(settings: Settings) -> HybridRetriever:
    if settings.embeddings == "ollama" or (
        settings.embeddings == "auto"
        and ollama_has_model(settings.ollama_url, settings.embed_model)
    ):
        try:
            return HybridRetriever(OllamaEmbedder(settings.ollama_url, settings.embed_model))
        except httpx.HTTPError as exc:
            if settings.embeddings == "ollama":
                raise
            logger.warning("Ollama embeddings unavailable (%s), using LSA", exc)
    return HybridRetriever(LsaEmbedder())


@lru_cache(maxsize=1)
def get_retriever() -> HybridRetriever:
    return build_retriever(get_settings())
