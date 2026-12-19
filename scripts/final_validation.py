"""Recheck the frozen runtime without consuming the reserved fresh-report test set.

Run from the project root. This validates historical development cases, not a new
held-out benchmark. The independent arithmetic oracle uses exact rational values.
"""

import argparse
import json
import random
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from finintel.calculator import execute
from finintel.datasets import load_corpus
from finintel.domain import Fact, Operand, Plan, Step
from finintel.experiments.comparison import load_prepared
from finintel.qa_evaluation import QACase, runtime_fingerprint, score_answer, without_pages
from finintel.service import FinancialEngine


def check_arithmetic() -> dict:
    rng = random.Random(20261016)
    checks = 0
    for _ in range(200):
        current, previous = rng.randint(-100000, 100000), rng.randint(1, 100000)
        facts = {
            name: Fact(
                fact_id=name,
                evidence_id=name,
                metric=name,
                raw=str(value),
                value=Decimal(value),
                scale=Decimal("1000000"),
                year=2023,
                unit="money",
                currency="USD",
                scope="consolidated_income_statement",
            )
            for name, value in (("current", current), ("previous", previous))
        }
        expectations = {
            "ratio_percent": Fraction(current, previous) * 100,
            "percent_change": Fraction(current - previous, previous) * 100,
            "subtract": Fraction((current - previous) * 1000000),
        }
        for operation, rational in expectations.items():
            plan = Plan(
                steps=(
                    Step(
                        step_id="result",
                        operation=operation,
                        operands=tuple(Operand(kind="fact", ref=name) for name in facts),
                        label="Result",
                    ),
                ),
                output_steps=("result",),
            )
            actual = execute(plan, facts)[0].result.value
            with localcontext() as context:
                context.prec = 60
                expected = Decimal(rational.numerator) / Decimal(rational.denominator)
                assert abs(actual - expected) <= max(abs(expected), Decimal(1)) * Decimal(
                    "1e-37"
                ), (operation, current, previous)
            checks += 1
    return {"seed": 20261016, "checks": checks, "passed": checks, "oracle": "Fraction"}


def replay(case_file: Path, corpus_directory: Path) -> dict:
    specification = json.loads(case_file.read_text())
    assert specification["frozen_runtime_sha256"] == runtime_fingerprint()
    corpora = {}
    for key, report in specification["reports"].items():
        source = case_file.parent / report["path"]
        assert sha256(source.read_bytes()).hexdigest() == report["sha256"], key
        corpus = load_corpus(corpus_directory / f"{key}.json")
        assert len(corpus.sources) == 1 and corpus.sources[0].sha256 == report["sha256"]
        corpora[key] = corpus
    engines = {}
    rows = []
    for item in specification["cases"]:
        case = QACase.model_validate(item)
        key = (case.report_key, case.remove_pages)
        if key not in engines:
            corpus = corpora[case.report_key]
            if case.remove_pages:
                corpus = without_pages(corpus, case.remove_pages)
            engines[key] = FinancialEngine(corpus)
        answer = engines[key].answer(case.question)
        score = score_answer(case, answer, specification["reports"][case.report_key]["sha256"])
        # An operational failure must not count as a correct refusal.
        correct = (
            score["grounded_correct"]
            if case.answerable
            else answer.status
            in {"insufficient_evidence", "unsupported_question", "needs_clarification"}
        )
        rows.append({"case_id": case.case_id, "status": answer.status, "passed": correct})
    return {
        "manifest": str(case_file),
        "cases": len(rows),
        "passed": sum(row["passed"] for row in rows),
        "scope": "Historical development replay; stored extraction, freshly executed answering",
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path; preserve previous validation results")
    prepared = {}
    for name in ("rag-pilot-8-prepared", "rag-100-prepared"):
        _, cases, _ = load_prepared(Path("results") / name)
        prepared[name] = {"cases": len(cases), "integrity_verified": True}
    result = {
        "runtime_sha256": runtime_fingerprint(),
        "arithmetic": check_arithmetic(),
        "prepared_comparisons": prepared,
        "replays": [
            replay(
                Path("configs/pdf-qa-100-ocr-retest.json"),
                Path("results/pdf-qa-100-ocr-retest/corpora"),
            ),
            replay(
                Path("configs/target-ocr-12-retest.json"),
                Path("results/target-ocr-12-retest/corpora"),
            ),
        ],
        "live_api_calls": 0,
        "fresh_report_inference_calls": 0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    assert all(run["passed"] == run["cases"] for run in result["replays"]), args.output
    print(json.dumps({"output": str(args.output), "arithmetic_checks": 600, "replayed_cases": 112}))


if __name__ == "__main__":
    main()
