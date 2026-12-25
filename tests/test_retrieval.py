import httpx
import numpy as np
import pytest

from opspilot.config import Settings
from opspilot.rag import retriever as retriever_module
from opspilot.rag.embeddings import LsaEmbedder, Vectors, tokenize
from opspilot.rag.retriever import Bm25, HybridRetriever, build_retriever, load_chunks


def test_runbooks_are_complete() -> None:
    chunks = load_chunks()
    runbooks = {c.citation.split("#")[0] for c in chunks}
    assert len(runbooks) >= 10
    for runbook in runbooks:
        sections = {c.section for c in chunks if c.citation.startswith(f"{runbook}#")}
        assert sections == {"Symptoms", "Diagnosis", "Remediation", "Verification"}


@pytest.mark.parametrize(
    ("query", "runbook"),
    [
        ("QueuePool limit reached", "RB-003"),
        ("workers OOMKilled and memory climbs", "RB-002"),
        ("401 api key expired", "RB-005"),
        ("Seq Scan slow query", "RB-004"),
        ("external provider is slow, cpu low", "RB-006"),
        ("clients receive 429", "RB-009"),
    ],
)
def test_search_finds_the_right_runbook(
    retriever: HybridRetriever, query: str, runbook: str
) -> None:
    assert retriever.search(query)[0].chunk.citation.startswith(runbook)


def test_bm25_prefers_rare_terms() -> None:
    scores = Bm25(["the pool is full", "the server is full", "the server is slow"]).scores("pool")
    assert scores[0] > 0
    assert scores[1:] == [0, 0]


def test_semantic_side_contributes_without_keyword_match() -> None:
    class Fixed:
        name = "fixed"

        def embed_documents(self, texts: list[str]) -> Vectors:
            return np.eye(len(texts))

        def embed_query(self, text: str) -> Vectors:
            vector = np.zeros(len(load_chunks()))
            vector[5] = 1.0
            return vector

    best = HybridRetriever(Fixed()).search("zzz qqq")[0]
    assert best.keyword_rank is None
    assert best.chunk == load_chunks()[5]


def test_lsa_vectors_are_normalised() -> None:
    embedder = LsaEmbedder(dimensions=3)
    vectors = embedder.embed_documents(["database pool", "memory leak", "expired key", "pool size"])
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)
    assert np.allclose(embedder.embed_query("unknown words only"), 0)


def test_tokenizer_strips_suffixes() -> None:
    assert tokenize("The Timeouts, failing!") == ["timeout", "fail"]


def test_auto_mode_falls_back_when_ollama_breaks(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(retriever_module, "ollama_has_model", lambda *_: True)
    monkeypatch.setattr(httpx, "post", broken)
    auto = settings.model_copy(update={"embeddings": "auto"})
    assert build_retriever(auto).backend == "bm25+lsa"
    with pytest.raises(httpx.ConnectError):
        build_retriever(settings.model_copy(update={"embeddings": "ollama"}))
