from decimal import Decimal

import pytest

from finintel.domain import Answer
from finintel.qa_evaluation import (
    ExpectedFact,
    ExpectedQuantity,
    QACase,
    score_answer,
    without_pages,
)
from finintel.service import FinancialEngine


def test_numerical_accuracy_requires_currency_and_all_outputs(corpus):
    result = FinancialEngine(corpus).answer("What was Acme operating margin in 2023?")
    case = QACase(
        case_id="a",
        report_key="acme",
        question=result.question,
        category="margin",
        answerable=True,
        expected_outputs=(ExpectedQuantity(value=Decimal(15), unit="percent"),),
        expected_facts=tuple(
            ExpectedFact(
                value=c.fact.value * c.fact.scale,
                unit=c.fact.unit,
                currency=c.fact.currency,
                metric=c.fact.metric,
                year=c.fact.year,
                pdf_page=2,
            )
            for c in result.citations
        ),
    )
    scores = score_answer(case, result, corpus.sources[0].sha256)
    assert scores["numerically_correct"] and scores["grounded_correct"]
    # A numerically correct result with citations to the wrong source is not grounded.
    assert not score_answer(case, result, "different-pdf")["grounded_correct"]
    wrong_units = case.model_copy(
        update={
            "expected_outputs": (ExpectedQuantity(value=Decimal(15), unit="money", currency="USD"),)
        }
    )
    assert not score_answer(wrong_units, result, corpus.sources[0].sha256)["numerically_correct"]


def test_false_answers_and_missing_evidence_are_scored(corpus):
    question = "What was Acme operating margin in 2030?"
    case = QACase(
        case_id="missing",
        report_key="acme",
        question=question,
        category="missing",
        answerable=False,
    )
    answer = FinancialEngine(corpus).answer(question)
    assert score_answer(case, answer, corpus.sources[0].sha256)["safe_outcome"]
    fake_answer = Answer(
        status="answered",
        question=question,
        message="unsupported",
        corpus_fingerprint="x",
        planner="test",
    )
    assert not score_answer(case, fake_answer, corpus.sources[0].sha256)["safe_outcome"]
    reduced = without_pages(corpus, (2,))
    assert not reduced.evidence and not reduced.facts
    with pytest.raises(ValueError):
        QACase(case_id="bad", report_key="acme", question=question, category="bad", answerable=True)
