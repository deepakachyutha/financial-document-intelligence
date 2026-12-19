"""BM25, dense retrieval, rank fusion and bounded cross-encoder reranking."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Protocol

import numpy as np

from finintel.domain import Corpus, Evidence, SearchHit, stable_id

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"


def tokenize(text: str) -> list[str]:
    """Keep years, negatives and numeric tokens; normalize grouped digits consistently."""
    return re.findall(r"[a-z]+|[-+]?\d+(?:\.\d+)?%?", re.sub(r"(?<=\d),(?=\d)", "", text.lower()))


def retrieval_text(item: Evidence) -> str:
    return " ".join(part for part in (item.heading, item.text) if part)


class BM25:
    def __init__(self, evidence: tuple[Evidence, ...], k1: float = 1.5, b: float = 0.75):
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("Invalid BM25 parameters")
        self.evidence = evidence
        self.k1, self.b = k1, b
        self.counts = [Counter(tokenize(retrieval_text(e))) for e in evidence]
        self.lengths = [sum(counts.values()) for counts in self.counts]
        self.average_length = sum(self.lengths) / max(len(self.lengths), 1) or 1
        document_frequency: Counter[str] = Counter()
        for counts in self.counts:
            document_frequency.update(counts.keys())
        size = len(evidence)
        self.idf = {
            term: math.log(1 + (size - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def search(self, query: str, k: int = 5, document_id: str | None = None) -> list[SearchHit]:
        if k <= 0:
            return []
        terms = set(tokenize(query))
        hits = []
        for item, counts, length in zip(self.evidence, self.counts, self.lengths, strict=True):
            if document_id and item.document_id != document_id:
                continue
            score = 0.0
            for term in terms:
                frequency = counts.get(term, 0)
                if frequency:
                    norm = frequency + self.k1 * (
                        1 - self.b + self.b * length / self.average_length
                    )
                    score += self.idf[term] * frequency * (self.k1 + 1) / norm
            if score > 0:
                hits.append(SearchHit(evidence_id=item.evidence_id, score=score, method="bm25"))
        return sorted(hits, key=lambda h: (-h.score, h.evidence_id))[:k]


class Encoder(Protocol):
    identity: str

    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceEncoder:
    def __init__(self, model: str = EMBEDDING_MODEL, revision: str | None = None):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(
            model, revision=revision, device="cpu", trust_remote_code=False
        )
        self.identity = f"{model}@{revision or 'unfixed'}"

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.model.get_sentence_embedding_dimension()), dtype=np.float32)
        return np.asarray(
            self.model.encode(
                texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False
            ),
            dtype=np.float32,
        )


class DenseRetriever:
    def __init__(
        self, evidence: tuple[Evidence, ...], encoder: Encoder, cache_dir: Path | None = None
    ):
        self.evidence, self.encoder = evidence, encoder
        texts = [retrieval_text(e) for e in evidence]
        cache_key = stable_id(encoder.identity, *texts)
        path = cache_dir / f"embeddings-{cache_key}.npz" if cache_dir else None
        if path and path.exists():
            with np.load(path, allow_pickle=False) as data:
                self.vectors = data["vectors"]
        else:
            self.vectors = encoder.encode(texts)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(path, vectors=self.vectors)
        if len(self.vectors) != len(evidence):
            raise ValueError("Embedding count does not match corpus")

    def search(self, query: str, k: int = 5, document_id: str | None = None) -> list[SearchHit]:
        if not self.evidence or k <= 0:
            return []
        query_vector = self.encoder.encode([query])[0]
        norm = np.linalg.norm(self.vectors, axis=1) * np.linalg.norm(query_vector)
        scores = np.divide(
            self.vectors @ query_vector, norm, out=np.zeros(len(norm)), where=norm != 0
        )
        hits = [
            SearchHit(evidence_id=e.evidence_id, score=float(score), method="dense")
            for e, score in zip(self.evidence, scores, strict=True)
            if document_id is None or e.document_id == document_id
        ]
        return sorted(hits, key=lambda h: (-h.score, h.evidence_id))[:k]


def reciprocal_rank_fusion(
    rankings: list[list[SearchHit]], k: int = 30, constant: int = 60
) -> list[SearchHit]:
    if constant < 1:
        raise ValueError("Fusion constant must be positive")
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen = set()
        for rank, hit in enumerate(ranking, 1):
            if hit.evidence_id in seen:
                continue
            seen.add(hit.evidence_id)
            scores[hit.evidence_id] = scores.get(hit.evidence_id, 0) + 1 / (constant + rank)
    return [
        SearchHit(evidence_id=eid, score=score, method="hybrid")
        for eid, score in sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))[:k]
    ]


class CrossEncoderReranker:
    def __init__(self, model: str = RERANKER_MODEL, revision: str | None = None):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model, revision=revision, device="cpu", trust_remote_code=False)
        self.identity = f"{model}@{revision or 'unfixed'}"

    def rerank(
        self, query: str, hits: list[SearchHit], evidence: dict[str, Evidence], k: int = 5
    ) -> list[SearchHit]:
        unique = list({hit.evidence_id: hit for hit in hits}.values())[:30]
        if not unique:
            return []
        scores = self.model.predict(
            [(query, retrieval_text(evidence[h.evidence_id])) for h in unique],
            show_progress_bar=False,
            batch_size=16,
        )
        result = [
            SearchHit(evidence_id=h.evidence_id, score=float(s), method="hybrid_rerank")
            for h, s in zip(unique, scores, strict=True)
        ]
        return sorted(result, key=lambda h: (-h.score, h.evidence_id))[:k]


class RetrievalEngine:
    def __init__(
        self,
        corpus: Corpus,
        encoder: Encoder | None = None,
        reranker: CrossEncoderReranker | None = None,
        cache_dir: Path | None = None,
    ):
        self.bm25 = BM25(corpus.evidence)
        self.dense = DenseRetriever(corpus.evidence, encoder, cache_dir) if encoder else None
        self.reranker = reranker
        self.evidence = {e.evidence_id: e for e in corpus.evidence}

    def search(
        self, query: str, method: str = "bm25", k: int = 5, document_id: str | None = None
    ) -> list[SearchHit]:
        if method == "bm25":
            return self.bm25.search(query, k, document_id)
        if method not in {"dense", "hybrid", "hybrid_rerank"}:
            raise ValueError(f"Unknown retrieval method: {method}")
        if self.dense is None:
            raise ValueError("Dense retrieval requires the ML extra and configured embeddings")
        if method == "dense":
            return self.dense.search(query, k, document_id)
        hits = reciprocal_rank_fusion(
            [
                self.bm25.search(query, 30, document_id),
                self.dense.search(query, 30, document_id),
            ],
            k=30,
        )
        if method == "hybrid_rerank":
            if self.reranker is None:
                raise ValueError("Reranking requires a configured cross-encoder")
            return self.reranker.rerank(query, hits, self.evidence, k)
        return hits[:k]
