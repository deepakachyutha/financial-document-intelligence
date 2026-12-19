import os

import numpy as np
import pytest

from finintel.storage import PostgresStore

pytestmark = pytest.mark.integration


class DatabaseTestEncoder:
    identity = "integration-test-384-v1"

    def encode(self, texts):
        vectors = np.zeros((len(texts), 384), dtype=np.float32)
        for i, text in enumerate(texts):
            vectors[i, 0 if "Operating" in text else 1] = 1
        return vectors


@pytest.fixture
def store():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database with pgvector")
    value = PostgresStore(dsn)
    value.initialize()
    return value


def test_pgvector_roundtrip_and_real_cosine_query(store, corpus):
    fingerprint = store.save(corpus, DatabaseTestEncoder())
    assert store.load(fingerprint) == corpus
    query = DatabaseTestEncoder().encode(["Operating"])[0]
    result = store.search(fingerprint, DatabaseTestEncoder.identity, query, 2, "acme")
    assert result[0].evidence_id == "operating_income"
    assert result[0].score == pytest.approx(1)
    assert store.search(fingerprint, DatabaseTestEncoder.identity, query, 2, "wrong") == []


def test_snapshot_and_model_identity_isolation(store, corpus):
    fingerprint = store.save(corpus, DatabaseTestEncoder())
    query = DatabaseTestEncoder().encode(["Operating"])[0]
    assert store.search(fingerprint, "other-model", query) == []
    assert store.search("unknown-snapshot", DatabaseTestEncoder.identity, query) == []
    assert store.save(corpus, DatabaseTestEncoder()) == fingerprint
    with pytest.raises(ValueError):
        store.search(fingerprint, DatabaseTestEncoder.identity, np.zeros(3))
