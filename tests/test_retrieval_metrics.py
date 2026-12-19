from decimal import Decimal

import numpy as np

from finintel.domain import SearchHit
from finintel.evaluation import abstention_metrics, numerical_equal, ranking_metrics
from finintel.retrieval import BM25, DenseRetriever, reciprocal_rank_fusion


def test_bm25_finds_metric_and_respects_document(corpus):
    search = BM25(corpus.evidence)
    assert search.search("operating income", 1)[0].evidence_id == "operating_income"
    assert search.search("revenue", document_id="other") == []
    assert search.search("unrelatedxyz") == []


def test_rank_fusion_deduplicates_each_list():
    hit = SearchHit(evidence_id="a", score=1, method="test")
    assert reciprocal_rank_fusion([[hit, hit]])[0].score == 1 / 61
    assert reciprocal_rank_fusion([[hit], [hit]])[0].score == 2 / 61


class FixedEncoder:
    identity = "test"

    def encode(self, texts):
        return np.array(
            [[1.0, 0.0] if "operating" in text.lower() else [0.0, 1.0] for text in texts]
        )


def test_dense_uses_cosine_and_cache(corpus, tmp_path):
    dense = DenseRetriever(corpus.evidence, FixedEncoder(), tmp_path)
    assert dense.search("operating income", 1)[0].evidence_id == "operating_income"
    assert dense.search("operating income", document_id="other") == []
    assert len(list(tmp_path.glob("*.npz"))) == 1


def test_metric_denominators_and_multiple_facts():
    result = ranking_metrics(["noise", "b", "b", "a"], {"a", "b", "c"})
    assert result["recall_at_5"] == 2 / 3
    assert result["mrr_at_5"] == 0.5
    assert result["complete_support_at_5"] == 0
    assert ranking_metrics(["a"], set()) is None
    assert ranking_metrics([], {"a"})["ndcg_at_5"] == 0


def test_units_matter_to_accuracy():
    assert not numerical_equal(Decimal(42), Decimal(42), "percent", "percentage_points")
    assert numerical_equal(Decimal("41.77"), Decimal("41.773"), "percent", "percent")


def test_abstention_metrics_cannot_reward_answering_nothing():
    result = abstention_metrics([True, True, False, False], [False, False, False, False])
    assert result["abstention_precision"] == 0.5
    assert result["abstention_recall"] == 1
    assert result["answer_coverage"] == 0
