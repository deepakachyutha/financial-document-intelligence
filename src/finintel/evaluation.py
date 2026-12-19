"""Reproducible retrieval evaluation and explicit answer-quality metrics."""

from __future__ import annotations

import json
import math
import platform
import random
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np

from finintel.datasets import EvaluationQuestion, load_finqa
from finintel.retrieval import CrossEncoderReranker, RetrievalEngine, SentenceEncoder


def ranking_metrics(
    ranked_ids: list[str], relevant: set[str] | frozenset[str], k: int = 5
) -> dict[str, float] | None:
    if not relevant:
        return None
    ranked = list(dict.fromkeys(ranked_ids))[:k]
    matches = [eid in relevant for eid in ranked]
    found = len(set(ranked) & relevant)
    dcg = sum(
        1 / math.log2(rank + 1) for rank, relevant_hit in enumerate(matches, 1) if relevant_hit
    )
    idcg = sum(1 / math.log2(rank + 1) for rank in range(1, min(k, len(relevant)) + 1))
    return {
        "recall_at_5": found / len(relevant),
        "complete_support_at_5": float(found == len(relevant)),
        "mrr_at_5": next((1 / rank for rank, hit in enumerate(matches, 1) if hit), 0),
        "ndcg_at_5": dcg / idcg,
    }


def numerical_equal(
    actual: Decimal,
    expected: Decimal,
    actual_unit: str,
    expected_unit: str,
    absolute_tolerance: Decimal = Decimal("0.005"),
    relative_tolerance: Decimal = Decimal("0.0001"),
) -> bool:
    if actual_unit != expected_unit or not actual.is_finite() or not expected.is_finite():
        return False
    tolerance = max(absolute_tolerance, abs(expected) * relative_tolerance)
    return abs(actual - expected) <= tolerance


def abstention_metrics(answerable: list[bool], answered: list[bool]) -> dict:
    if len(answerable) != len(answered):
        raise ValueError("Labels and predictions must have equal lengths")
    true_abstain = sum(not a and not p for a, p in zip(answerable, answered, strict=True))
    abstained = sum(not p for p in answered)
    unanswerable = sum(not a for a in answerable)
    return {
        "abstention_precision": true_abstain / abstained if abstained else None,
        "abstention_recall": true_abstain / unanswerable if unanswerable else None,
        "false_answer_rate": sum(not a and p for a, p in zip(answerable, answered, strict=True))
        / unanswerable
        if unanswerable
        else None,
        "answer_coverage": sum(answered) / len(answered) if answered else None,
        "n": len(answered),
    }


def group_bootstrap(
    rows: list[dict], key: str, seed: int = 1729, repetitions: int = 1000
) -> list[float]:
    groups = defaultdict(list)
    for row in rows:
        groups[row["report_group"]].append(row[key])
    if not groups:
        return [0.0, 0.0]
    names = sorted(groups)
    rng = random.Random(seed)
    samples = []
    for _ in range(repetitions):
        sampled = [value for name in rng.choices(names, k=len(names)) for value in groups[name]]
        samples.append(float(np.mean(sampled)))
    return [float(x) for x in np.percentile(samples, [2.5, 97.5])]


def fixed_sample(
    questions: list[EvaluationQuestion], count: int, seed: int
) -> list[EvaluationQuestion]:
    if not 1 <= count <= len(questions):
        raise ValueError("Requested sample size exceeds the dataset or is nonpositive")
    # Sampling uses IDs and a seed only; no gold correctness filtering.
    return sorted(
        random.Random(seed).sample(sorted(questions, key=lambda q: q.question_id), count),
        key=lambda q: q.question_id,
    )


def run_retrieval_evaluation(
    dataset: Path,
    output_dir: Path,
    count: int = 100,
    seed: int = 1729,
    ml: bool = False,
    model_revisions: dict | None = None,
    cache_dir: Path | None = None,
) -> dict:
    questions = fixed_sample(load_finqa(dataset), count, seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    revisions = model_revisions or {}
    encoder = SentenceEncoder(revision=revisions.get("embedding")) if ml else None
    reranker = CrossEncoderReranker(revision=revisions.get("reranker")) if ml else None
    methods = ["bm25", "dense", "hybrid", "hybrid_rerank"] if ml else ["bm25"]
    manifest = {
        "dataset_sha256": sha256(dataset.read_bytes()).hexdigest(),
        "sample_count": count,
        "seed": seed,
        "question_ids": [q.question_id for q in questions],
        "track": "FinQA within-excerpt retrieval; not full-report PDF retrieval",
        "model_revisions": revisions,
        "k": 5,
        "candidate_pool": 30,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "selection": "Uniform random sample, no tuning on sampled test questions",
        "answer_generation": "not run; this experiment measures retrieval only",
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    by_method: dict[str, list[dict]] = {method: [] for method in methods}
    rows = []
    for question in questions:
        engine = RetrievalEngine(question.corpus, encoder, reranker, cache_dir)
        for method in methods:
            start = perf_counter()
            hits = engine.search(question.question, method, 5)
            elapsed = (perf_counter() - start) * 1000
            metrics = ranking_metrics([h.evidence_id for h in hits], question.gold_evidence_ids)
            if metrics is None:
                continue
            row = {
                "question_id": question.question_id,
                "report_group": question.report_group,
                "question": question.question,
                "method": method,
                "latency_ms": elapsed,
                "gold_evidence_ids": sorted(question.gold_evidence_ids),
                "hits": [h.model_dump() for h in hits],
                **metrics,
            }
            rows.append(row)
            by_method[method].append(row)
    (output_dir / "predictions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    summary = {"manifest": manifest, "metrics": {}}
    for method, values in by_method.items():
        metric_summary = {
            key: {
                "mean": float(np.mean([r[key] for r in values])),
                "ci95_by_report": group_bootstrap(values, key),
            }
            for key in ("recall_at_5", "complete_support_at_5", "mrr_at_5", "ndcg_at_5")
        }
        metric_summary.update(
            {
                "n": len(values),
                "report_groups": len({r["report_group"] for r in values}),
                "p95_retrieval_ms": float(np.percentile([r["latency_ms"] for r in values], 95)),
                "latency_scope": "warm model; per-question evidence indexing excluded; serial CPU",
            }
        )
        summary["metrics"][method] = metric_summary
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
