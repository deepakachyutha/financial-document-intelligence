"""Exercise the running local API; this is a development smoke check, not a benchmark."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import httpx
import numpy as np


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("results/verification/api-smoke.json"))
    args = parser.parse_args()
    question = "What was Microsoft's operating margin in 2023, how did it change from 2022, and what financial statement figures support that calculation?"
    with httpx.Client(base_url=args.url, timeout=60) as client:
        health = client.get("/health").raise_for_status().json()
        library = client.get("/documents").raise_for_status().json()
        document_id = next(
            d["document_id"] for d in library["documents"] if d["company"] == "Microsoft"
        )
        response = (
            client.post("/ask", json={"question": question, "document_id": document_id})
            .raise_for_status()
            .json()
        )
        assert response["status"] == "answered", response["message"]
        assert [c["display_value"] for c in response["calculations"]] == ["41.77", "42.06", "-0.28"]
        assert len(response["citations"]) == 4
        assert {c["evidence"]["location"]["pdf_page"] for c in response["citations"]} == {44}
        source = response["citations"][0]["source"]
        pdf = client.get(f"/documents/{source['document_id']}/pdf").raise_for_status()
        assert pdf.content.startswith(b"%PDF")
        assert sha256(pdf.content).hexdigest() == source["sha256"]
        for citation in response["citations"]:
            evidence_id = citation["evidence"]["evidence_id"]
            evidence = client.get(f"/evidence/{evidence_id}").raise_for_status().json()
            assert citation["fact"] in evidence["facts"]
        cases = {
            "missing_year": "What was Microsoft operating margin in 2030?",
            "wrong_company": "What was Apple's operating margin in 2023?",
            "unsupported_segment": "What was Microsoft Azure operating margin in 2023?",
            "missing_period": "What was Microsoft operating margin?",
        }
        abstentions = {}
        for name, text in cases.items():
            result = (
                client.post("/ask", json={"question": text, "document_id": document_id})
                .raise_for_status()
                .json()
            )
            assert result["status"] != "answered"
            assert not result["calculations"] and not result["citations"]
            abstentions[name] = {
                "question": text,
                "status": result["status"],
                "message": result["message"],
            }
        latencies = []
        for _ in range(50):
            start = perf_counter()
            result = (
                client.post("/ask", json={"question": question, "document_id": document_id})
                .raise_for_status()
                .json()
            )
            assert result["status"] == "answered"
            latencies.append((perf_counter() - start) * 1000)
        summary = {
            "health": health,
            "corpus_fingerprint": library["corpus_fingerprint"],
            "question": question,
            "negative_development_cases": abstentions,
            "pdf_hash_verified": source["sha256"],
            "p50_ms": float(np.percentile(latencies, 50)),
            "p95_ms": float(np.percentile(latencies, 95)),
            "latencies_ms": latencies,
            "latency_scope": "50 sequential localhost HTTP requests, same development question, warm BM25 + deterministic planner; excludes startup, ingestion and model/API calls",
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2))
        (args.output.parent.parent / "demo/microsoft-margin.json").write_text(
            json.dumps(response, indent=2)
        )
        print(
            json.dumps(
                {key: value for key, value in summary.items() if key != "latencies_ms"}, indent=2
            )
        )


if __name__ == "__main__":
    main()
