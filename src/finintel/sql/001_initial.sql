CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS finintel_corpora (
    fingerprint text PRIMARY KEY,
    schema_version text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS finintel_evidence (
    fingerprint text NOT NULL REFERENCES finintel_corpora(fingerprint) ON DELETE CASCADE,
    evidence_id text NOT NULL,
    document_id text NOT NULL,
    text text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (fingerprint, evidence_id)
);
CREATE INDEX IF NOT EXISTS finintel_evidence_document
    ON finintel_evidence (fingerprint, document_id);

CREATE TABLE IF NOT EXISTS finintel_embeddings (
    fingerprint text NOT NULL,
    evidence_id text NOT NULL,
    model_identity text NOT NULL,
    embedding vector(384) NOT NULL,
    PRIMARY KEY (fingerprint, evidence_id, model_identity),
    FOREIGN KEY (fingerprint, evidence_id)
        REFERENCES finintel_evidence (fingerprint, evidence_id) ON DELETE CASCADE
);
-- Exact search is intentional for this corpus. Add approximate indexes only after measurement.
