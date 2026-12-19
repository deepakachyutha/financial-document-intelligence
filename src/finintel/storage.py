"""Transactional immutable corpus snapshots and genuine pgvector cosine search."""

from importlib.resources import files

import numpy as np

from finintel.domain import Corpus, SearchHit
from finintel.retrieval import Encoder, retrieval_text


class PostgresStore:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def initialize(self) -> None:
        import psycopg

        sql = files("finintel").joinpath("sql/001_initial.sql").read_text()
        with psycopg.connect(self.dsn) as connection:
            connection.execute(sql)

    def save(self, corpus: Corpus, encoder: Encoder | None = None) -> str:
        import psycopg
        from pgvector.psycopg import register_vector
        from psycopg.types.json import Jsonb

        fingerprint = corpus.fingerprint
        vectors = encoder.encode([retrieval_text(e) for e in corpus.evidence]) if encoder else None
        if vectors is not None and vectors.shape != (len(corpus.evidence), 384):
            raise ValueError("This schema requires 384-dimensional document embeddings")
        with psycopg.connect(self.dsn) as connection:
            register_vector(connection)
            connection.execute(
                "INSERT INTO finintel_corpora (fingerprint, schema_version, payload) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (fingerprint, corpus.schema_version, Jsonb(corpus.model_dump(mode="json"))),
            )
            with connection.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO finintel_evidence (fingerprint, evidence_id, document_id, text, payload) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    [
                        (
                            fingerprint,
                            e.evidence_id,
                            e.document_id,
                            retrieval_text(e),
                            Jsonb(e.model_dump(mode="json")),
                        )
                        for e in corpus.evidence
                    ],
                )
                if vectors is not None:
                    cursor.executemany(
                        "INSERT INTO finintel_embeddings (fingerprint,evidence_id,model_identity,embedding) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                        [
                            (fingerprint, e.evidence_id, encoder.identity, vector)
                            for e, vector in zip(corpus.evidence, vectors, strict=True)
                        ],
                    )
        return fingerprint

    def load(self, fingerprint: str) -> Corpus:
        import psycopg

        with psycopg.connect(self.dsn) as connection:
            row = connection.execute(
                "SELECT payload FROM finintel_corpora WHERE fingerprint=%s", (fingerprint,)
            ).fetchone()
        if row is None:
            raise KeyError("Unknown corpus snapshot")
        corpus = Corpus.model_validate(row[0])
        if corpus.fingerprint != fingerprint:
            raise ValueError("Stored corpus fingerprint does not match its content")
        return corpus

    def search(
        self,
        fingerprint: str,
        model_identity: str,
        query: np.ndarray,
        k: int = 5,
        document_id: str | None = None,
    ) -> list[SearchHit]:
        import psycopg
        from pgvector.psycopg import register_vector

        if query.shape != (384,) or not np.isfinite(query).all() or np.linalg.norm(query) == 0:
            raise ValueError("Expected a finite nonzero 384-dimensional query")
        if not 1 <= k <= 100:
            raise ValueError("k must be between 1 and 100")
        with psycopg.connect(self.dsn) as connection:
            register_vector(connection)
            rows = connection.execute(
                """
                SELECT v.evidence_id, 1 - (v.embedding <=> %s) AS score
                FROM finintel_embeddings v JOIN finintel_evidence e
                  ON e.fingerprint=v.fingerprint AND e.evidence_id=v.evidence_id
                WHERE v.fingerprint=%s AND v.model_identity=%s
                  AND (%s::text IS NULL OR e.document_id=%s)
                ORDER BY v.embedding <=> %s, v.evidence_id LIMIT %s
                """,
                (query, fingerprint, model_identity, document_id, document_id, query, k),
            ).fetchall()
        return [SearchHit(evidence_id=eid, score=score, method="pgvector") for eid, score in rows]


class PgDenseRetriever:
    def __init__(self, store: PostgresStore, corpus: Corpus, encoder: Encoder):
        self.store, self.encoder = store, encoder
        self.fingerprint = corpus.fingerprint

    def search(self, query: str, k: int = 5, document_id: str | None = None) -> list[SearchHit]:
        return self.store.search(
            self.fingerprint, self.encoder.identity, self.encoder.encode([query])[0], k, document_id
        )
