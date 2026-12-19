"""Compute paired report-bootstrap differences from already saved predictions."""

import argparse
import json
from pathlib import Path

import numpy as np

from finintel.evaluation import group_bootstrap


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    rows = [
        json.loads(line) for line in (args.results / "predictions.jsonl").read_text().splitlines()
    ]
    by_method = {}
    for row in rows:
        by_method.setdefault(row["method"], {})[row["question_id"]] = row
    comparisons = {}
    for improved, baseline in [
        ("hybrid", "dense"),
        ("hybrid_rerank", "hybrid"),
        ("hybrid_rerank", "bm25"),
    ]:
        if improved not in by_method or baseline not in by_method:
            continue
        scores = {}
        for key in ("recall_at_5", "complete_support_at_5", "mrr_at_5", "ndcg_at_5"):
            deltas = [
                {"report_group": row["report_group"], key: row[key] - by_method[baseline][qid][key]}
                for qid, row in by_method[improved].items()
            ]
            scores[key] = {
                "mean_delta": float(np.mean([row[key] for row in deltas])),
                "paired_ci95_by_report": group_bootstrap(deltas, key),
            }
        comparisons[f"{improved}_minus_{baseline}"] = scores
    (args.results / "paired-comparisons.json").write_text(json.dumps(comparisons, indent=2))
    print(json.dumps(comparisons, indent=2))


if __name__ == "__main__":
    main()
