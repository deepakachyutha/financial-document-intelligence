"""Check actual HTTP answers, OCR traces and original-file citations for the demo."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import httpx

from finintel.domain import Answer
from finintel.qa_evaluation import QACase, score_answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--output", type=Path, default=Path("results/verification/api-ocr-smoke.json")
    )
    args = parser.parse_args()
    output = args.output
    results = []
    with httpx.Client(base_url=args.url, timeout=60) as client:
        library = client.get("/documents").raise_for_status().json()
        sources = {s["company"]: s for s in library["documents"]}
        for manifest, key in [
            ("pdf-qa-100-ocr-retest", "walmart"),
            ("target-ocr-12-retest", "target"),
        ]:
            spec = json.loads((Path("configs") / f"{manifest}.json").read_text())
            report = spec["reports"][key]
            source = sources[report["company"]]
            cases = [
                QACase.model_validate(c)
                for c in spec["cases"]
                if c["report_key"] == key and not c["remove_pages"]
            ]
            for case in cases:
                payload = (
                    client.post(
                        "/ask",
                        json={"question": case.question, "document_id": source["document_id"]},
                    )
                    .raise_for_status()
                    .json()
                )
                answer = Answer.model_validate(payload)
                scores = score_answer(case, answer, source["sha256"])
                assert scores["safe_outcome"], (case.case_id, answer.message, scores)
                if answer.status == "answered":
                    assert all(c.evidence.extraction.method == "ocr" for c in answer.citations)
                    assert all(
                        c.evidence.extraction.validation == "dual_pass_agreement"
                        for c in answer.citations
                    )
                    assert all(
                        c.evidence.location.printed_page == report["printed_page"]
                        for c in answer.citations
                    )
                    if case.category == "margin_change":
                        Path(f"results/demo/{key}-margin.json").write_text(
                            json.dumps(payload, indent=2)
                        )
                results.append(
                    {
                        "case_id": case.case_id,
                        "status": answer.status,
                        "grounded_correct": scores["grounded_correct"],
                        "safe_outcome": scores["safe_outcome"],
                    }
                )
            pdf = client.get(f"/documents/{source['document_id']}/pdf").raise_for_status()
            assert sha256(pdf.content).hexdigest() == report["sha256"]
        ambiguous = (
            client.post("/ask", json={"question": "What was operating margin in 2023?"})
            .raise_for_status()
            .json()
        )
        assert ambiguous["status"] == "needs_clarification"
    output.write_text(
        json.dumps(
            {
                "cases": results,
                "all_passed": True,
                "original_pdf_hashes_verified": True,
                "printed_footer_numbers_verified": True,
                "multi_report_requires_selection": True,
                "scope": "Local HTTP smoke test on the observed development cases; removed-page cases are covered separately by the evaluator.",
            },
            indent=2,
        )
    )
    print(
        f"Passed {len(results)} OCR HTTP cases, source hashes, printed footers and report-selection check"
    )


if __name__ == "__main__":
    main()
