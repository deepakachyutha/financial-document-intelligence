import json
from decimal import Decimal

import httpx
import pytest

from finintel.datasets import save_corpus
from finintel.experiments.comparison import prepare, run, score_call, summarize
from finintel.experiments.requests import ResponsesClient, request_body, retrieve_context
from finintel.planning import deterministic_plan
from finintel.qa_evaluation import ExpectedFact, ExpectedQuantity, QACase, runtime_fingerprint
from finintel.retrieval import RetrievalEngine


def make_case(corpus, negative=False):
    return QACase(
        case_id="negative" if negative else "margin",
        report_key="acme",
        question=f"What was Acme operating margin in {2030 if negative else 2023}?",
        category="SECRET_GOLD_CATEGORY",
        answerable=not negative,
        expected_outputs=() if negative else (ExpectedQuantity(value=Decimal(15), unit="percent"),),
        expected_facts=()
        if negative
        else tuple(
            ExpectedFact(
                value=f.value * f.scale,
                unit=f.unit,
                currency=f.currency,
                metric=f.metric,
                year=f.year,
                pdf_page=2,
            )
            for f in corpus.facts
            if f.year == 2023 and f.metric in {"Operating income", "Total revenue"}
        ),
    )


def setup_prepared(tmp_path, corpus):
    cases = [make_case(corpus), make_case(corpus, True)]
    spec = {
        "frozen_runtime_sha256": runtime_fingerprint(),
        "definition": "Synthetic contract tests only",
        "reports": {"acme": {"sha256": corpus.sources[0].sha256, "company": "Acme"}},
        "cases": [c.model_dump(mode="json") for c in cases],
    }
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(spec))
    save_corpus(corpus, tmp_path / "corpora/acme.json")
    target = tmp_path / "prepared"
    prepare(path, tmp_path / "corpora", target)
    return target


def completed(parsed):
    return {
        "status": "completed",
        "usage": {"total_tokens": 10},
        "parsed": parsed,
        "latency_ms": 1,
        "http_status": 200,
        "error": None,
    }


def mock_provider(request):
    body = json.loads(request.content)
    data = json.loads(body["input"])
    assert "SECRET_GOLD" not in request.content.decode()
    assert "expected_" not in request.content.decode()
    assert body["store"] is False
    assert "tools" not in body
    arm = body["text"]["format"]["name"]
    if "2030" in data["question"]:
        parsed = {"status": "insufficient_evidence", "reason": "Missing year"}
        parsed.update({"outputs": [], "fact_ids": []} if arm == "direct_rag" else {"plan": None})
    elif arm == "direct_rag":
        parsed = {
            "status": "answered",
            "reason": "Supported",
            "outputs": [
                {"label": "Operating margin", "value": "15", "unit": "percent", "currency": None}
            ],
            "fact_ids": ["operating_income_2023", "total_revenue_2023"],
        }
    else:
        from finintel.domain import Fact

        plan = deterministic_plan(
            data["question"], [Fact.model_validate(f) for f in data["facts"]], "Acme"
        )
        parsed = {"status": "plan", "reason": "Supported", "plan": plan.model_dump(mode="json")}
    return httpx.Response(
        200,
        json={
            "status": "completed",
            "model": "test-snapshot",
            "id": "response-test",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(parsed)}],
                }
            ],
            "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
        },
    )


def test_paired_context_is_identical_and_never_contains_gold(tmp_path, corpus):
    prepared = setup_prepared(tmp_path, corpus)
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return mock_provider(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = run(prepared, tmp_path / "run", "test-secret", "test", "xhigh", 4, client=client)
        assert result["complete"]
        for arm in ("direct_rag", "program"):
            assert result["metrics"][arm]["grounded_accuracy_answerable"] == 1
            assert result["metrics"][arm]["abstention_recall"] == 1
            assert result["metrics"][arm]["reported_tokens"]["total_tokens"] == 300
        assert calls[0]["input"] == calls[1]["input"]
        assert calls[2]["input"] == calls[3]["input"]
        assert [c["text"]["format"]["name"] for c in calls] == [
            "direct_rag",
            "program",
            "program",
            "direct_rag",
        ]
        # Completed checkpoints are not charged a second time.
        run(
            prepared,
            tmp_path / "run",
            "test-secret",
            "test",
            "xhigh",
            4,
            resume=True,
            client=client,
        )
        assert len(calls) == 4


def test_budget_and_tamper_checks_precede_any_request(tmp_path, corpus):
    prepared = setup_prepared(tmp_path, corpus)
    with pytest.raises(ValueError, match="needs 4 requests"):
        run(prepared, tmp_path / "run", "key", "model", "xhigh", 3)
    assert not (tmp_path / "run").exists()
    with (prepared / "contexts.jsonl").open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="Frozen file changed"):
        run(prepared, tmp_path / "run", "key", "model", "xhigh", 4)


def test_wrong_arithmetic_and_unknown_citations_remain_failures(corpus):
    case = make_case(corpus)
    context = retrieve_context(corpus, case.question, RetrievalEngine(corpus), "bm25")
    parsed = {
        "status": "answered",
        "reason": "Supported",
        "outputs": [{"label": "margin", "value": "99", "unit": "percent", "currency": None}],
        "fact_ids": ["operating_income_2023", "total_revenue_2023"],
    }
    scores = score_call(case, context, "direct_rag", completed(parsed))
    assert not scores["numerically_correct"] and scores["citation_precision"] == 1
    parsed["outputs"][0]["value"] = "15"
    parsed["fact_ids"].append("invented")
    scores = score_call(case, context, "direct_rag", completed(parsed))
    assert scores["numerically_correct"] and not scores["grounded_correct"]
    assert scores["citation_precision"] == pytest.approx(2 / 3)


def test_api_errors_are_not_successful_abstentions_and_stop_on_rate_limit(tmp_path, corpus):
    prepared = setup_prepared(tmp_path, corpus)
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(429, json={"error": "PRIVATE"}))
    ) as client:
        result = run(prepared, tmp_path / "run", "SECRET", "model", "xhigh", 4, client=client)
    assert not result["complete"] and result["stopped_after_provider_errors"]
    saved = (tmp_path / "run/predictions.jsonl").read_text()
    assert "SECRET" not in saved and "PRIVATE" not in saved
    negative = make_case(corpus, True)
    context = retrieve_context(corpus, negative.question, RetrievalEngine(corpus), "bm25")
    call = {
        "status": "provider_error",
        "usage": None,
        "error": "http_or_transport_error",
        "latency_ms": 2,
    }
    scores = score_call(negative, context, "program", call)
    assert not scores["safe_outcome"] and not scores["explicit_refusal"]
    summary = summarize(
        [{**scores, "case_id": "negative", "arm": "program", "call": call, "report_group": "acme"}],
        1,
    )
    assert summary["metrics"]["program"]["abstention_recall"] == 0
    assert summary["metrics"]["program"]["usage_missing_requests"] == 1


@pytest.mark.parametrize(
    "status,content,expected",
    [
        ("incomplete", [], "provider_error"),
        ("completed", [{"type": "output_text", "text": "not JSON"}], "invalid_response"),
        ("completed", [{"type": "refusal", "refusal": "No"}], "provider_refusal"),
    ],
)
def test_usage_retained_even_when_response_unusable(corpus, status, content, expected):
    context = retrieve_context(
        corpus, "What was Acme operating margin in 2023?", RetrievalEngine(corpus), "bm25"
    )
    body = request_body(context, "direct_rag", "test", "xhigh", 5000)
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "status": status,
                    "output": [{"type": "message", "content": content}],
                    "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
                },
            )
        )
    ) as client:
        result = ResponsesClient("test", client).call(body)
    assert result["status"] == expected
    assert result["usage"]["total_tokens"] == 150


def test_program_cannot_invent_operands(corpus):
    case = make_case(corpus)
    context = retrieve_context(corpus, case.question, RetrievalEngine(corpus), "bm25")
    plan = {
        "steps": [
            {
                "step_id": "answer",
                "label": "margin",
                "operation": "identity",
                "operands": [{"kind": "fact", "ref": "invented"}],
            }
        ],
        "output_steps": ["answer"],
        "explanation": "",
    }
    scores = score_call(
        case, context, "program", completed({"status": "plan", "reason": "", "plan": plan})
    )
    assert scores["answer"]["status"] == "invalid_calculation"
    assert not scores["safe_outcome"]


def test_foreign_checkpoint_cannot_reduce_budget_or_trigger_calls(tmp_path, corpus):
    prepared = setup_prepared(tmp_path, corpus)
    output = tmp_path / "run"
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run(prepared, output, "key", "model", "xhigh", 4, client=client)
        path = output / "predictions.jsonl"
        record = json.loads(path.read_text())
        record["case_id"] = "another-experiment"
        path.write_text(json.dumps(record) + "\n")
        with pytest.raises(ValueError, match="outside this prepared comparison"):
            run(prepared, output, "key", "model", "xhigh", 3, resume=True, client=client)
    assert len(calls) == 1
