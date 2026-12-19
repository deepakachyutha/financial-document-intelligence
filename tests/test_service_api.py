from decimal import Decimal

from fastapi.testclient import TestClient

from finintel.api import create_app
from finintel.service import FinancialEngine


def test_answer_has_traceable_figures(corpus):
    result = FinancialEngine(corpus).answer(
        "What was Acme operating margin in 2023 compared with 2022?"
    )
    assert result.status == "answered"
    assert len(result.citations) == 4
    assert result.calculations[-1].result.value == -5
    assert all(c.evidence.location.pdf_page == 2 for c in result.citations)


def test_missing_fact_does_not_fall_back_to_model_memory(corpus):
    reduced = corpus.model_copy(
        update={"facts": tuple(f for f in corpus.facts if f.fact_id != "operating_income_2023")}
    )
    result = FinancialEngine(reduced).answer("What was Acme operating margin in 2023?")
    assert result.status == "insufficient_evidence"
    assert not result.calculations


def test_wrong_company_and_unsupported_scope(corpus):
    engine = FinancialEngine(corpus)
    assert (
        engine.answer("What was Apple's operating margin in 2023?").status == "needs_clarification"
    )
    assert (
        engine.answer("What was Apple operating margin in 2023?").status == "unsupported_question"
    )
    assert (
        engine.answer("What was Acme segment operating margin in 2023?").status
        == "unsupported_question"
    )


def test_wrong_year_and_ambiguous_year(corpus):
    engine = FinancialEngine(corpus)
    assert (
        engine.answer("What was Acme operating margin in 2030?").status == "insufficient_evidence"
    )
    assert engine.answer("What was Acme operating margin?").status == "needs_clarification"


def test_conflicting_figures_fail_closed(corpus):
    original = next(f for f in corpus.facts if f.fact_id == "operating_income_2023")
    conflict = original.model_copy(update={"fact_id": "conflict", "value": Decimal(999)})
    modified = corpus.model_copy(update={"facts": (*corpus.facts, conflict)})
    assert (
        FinancialEngine(modified).answer("What was Acme operating margin in 2023?").status
        == "needs_clarification"
    )


def test_api_validation_and_supported_answer(corpus):
    with TestClient(create_app(FinancialEngine(corpus))) as client:
        assert client.get("/health").json()["status"] == "ready"
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        result = client.post("/ask", json={"question": "What was Acme operating margin in 2023?"})
        assert result.status_code == 200
        assert result.json()["status"] == "answered"
        assert isinstance(result.json()["calculations"][0]["result"]["value"], str)
        assert client.post("/ask", json={"question": "x"}).status_code == 422
        assert (
            client.post(
                "/ask", json={"question": "Some question", "retrieval": "invented"}
            ).status_code
            == 422
        )
        assert client.get("/evidence/unknown").status_code == 404
        assert client.get("/documents/acme/pdf").status_code == 404


def test_pdf_hash_must_match(corpus, tmp_path):
    pdf = tmp_path / "changed.pdf"
    pdf.write_bytes(b"different content")
    with TestClient(create_app(FinancialEngine(corpus), {"acme": pdf})) as client:
        assert client.get("/documents/acme/pdf").status_code == 409


def test_disabled_dense_is_explicit(corpus):
    with TestClient(create_app(FinancialEngine(corpus))) as client:
        response = client.post(
            "/ask", json={"question": "What was Acme revenue in 2023?", "retrieval": "dense"}
        )
        assert response.status_code == 422


def test_relative_margin_change_is_distinct_from_percentage_points(corpus):
    result = FinancialEngine(corpus).answer(
        "What was the percentage change in Acme operating margin from 2022 to 2023?"
    )
    assert result.status == "answered"
    assert result.calculations[-1].result.unit == "percent"
    assert result.calculations[-1].result.value == -25
    assert all(hit.method == "bm25:query_fusion" for hit in result.retrieved)


def test_ambiguous_and_multiple_metrics_do_not_default_to_revenue(corpus):
    engine = FinancialEngine(corpus)
    assert engine.answer("What was Acme income in 2023?").status == "needs_clarification"
    assert (
        engine.answer("What was Acme operating and net margin in 2023?").status
        == "unsupported_question"
    )
    assert (
        engine.answer("What was Acme operating income and revenue in 2023?").status
        == "unsupported_question"
    )
    net_revenue = engine.answer("What was Acme net revenue in 2023?")
    assert net_revenue.status == "answered"
    assert net_revenue.calculations[0].result.value == Decimal("200000000")
