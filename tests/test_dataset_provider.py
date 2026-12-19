import json

import httpx
import pytest

from finintel.datasets import finqa_evidence
from finintel.planning import PlanningFailure, deterministic_plan
from finintel.provider import OpenAIPlanner
from finintel.service import FinancialEngine


def test_dataset_adapter_excludes_gold_and_model_inputs():
    example = {
        "id": "TEST/2020/page_1.pdf-0",
        "pre_text": ["Revenue was reported."],
        "post_text": ["Source text."],
        "table": [["Metric", "2020"], ["Revenue", "100"]],
        "qa": {
            "answer": "SECRET_GOLD",
            "program": "SECRET_PROGRAM",
            "gold_inds": {"table_1": "LEAK"},
        },
        "table_retrieved": "SECRET_RETRIEVAL",
    }
    corpus = finqa_evidence(example)
    serialized = corpus.model_dump_json()
    assert "SECRET" not in serialized and "LEAK" not in serialized
    assert all(e.location.pdf_page is None for e in corpus.evidence)
    assert any(e.evidence_id.endswith("text_1") for e in corpus.evidence)


def test_schema_and_api_key_do_not_leak_in_failures(corpus):
    def handler(request):
        assert request.headers["authorization"] == "Bearer test-secret"
        payload = json.loads(request.content)
        assert payload["store"] is False
        assert payload["text"]["format"]["strict"] is True
        return httpx.Response(429, json={"error": "private raw body"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    planner = OpenAIPlanner("test-secret", "test-model", client=client)
    result = FinancialEngine(corpus, planner=planner).answer(
        "What was Acme operating margin in 2023?"
    )
    assert result.status == "provider_unavailable"
    assert "test-secret" not in result.model_dump_json()
    assert "private raw body" not in result.model_dump_json()


def test_provider_plan_executes_with_mocked_response(corpus):
    plan = deterministic_plan("What was Acme operating margin in 2023?", list(corpus.facts), "Acme")

    def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "status": "plan",
                                        "reason": "Supported",
                                        "plan": plan.model_dump(mode="json"),
                                    }
                                ),
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 123, "output_tokens": 45, "total_tokens": 168},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = FinancialEngine(
            corpus, planner=OpenAIPlanner("test", "test", client=client)
        ).answer("What was Acme operating margin in 2023?")
    assert result.status == "answered"
    assert result.usage["total_tokens"] == 168


def test_provider_refusal_is_explicit(corpus):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "No"}]}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        planner = OpenAIPlanner("test", "test", client=client)
        with pytest.raises(PlanningFailure):
            planner.plan("question", list(corpus.facts), list(corpus.evidence), "Acme")
