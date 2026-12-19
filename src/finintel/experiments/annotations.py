"""Validate human-reviewed labels before exporting a frozen evaluation manifest."""

import json
from datetime import date
from pathlib import Path

from finintel.qa_evaluation import QACase, runtime_fingerprint

from .comparison import digest, experiment_fingerprint, write_json


def inspect_packet(packet: dict) -> dict:
    issues = []
    cases = packet.get("cases", [])
    reports = packet.get("reports", {})
    ids = [case.get("case_id") for case in cases]
    if not cases or len(set(ids)) != len(ids):
        issues.append("Case IDs must be nonempty and unique")
    approved = []
    for item in cases:
        case_id = item.get("case_id", "missing-id")
        review = item.get("review", {})
        if review.get("status") != "approved":
            issues.append(f"{case_id}: independent review is pending")
            continue
        names = [str(review.get(key, "")).strip() for key in ("annotator", "reviewer")]
        if not all(names) or names[0].casefold() == names[1].casefold():
            issues.append(f"{case_id}: record distinct annotator and reviewer names")
            continue
        try:
            reviewed_at = date.fromisoformat(review.get("reviewed_at", ""))
            if reviewed_at > date.today():
                raise ValueError("Review date is in the future")
            if not review.get("notes", "").strip():
                raise ValueError("Document the source review and accounting decisions")
            case = QACase.model_validate(
                {key: value for key, value in item.items() if key != "review"}
            )
            report = reports[case.report_key]
            if not report.get("sha256") or len(report["sha256"]) != 64:
                raise ValueError("Missing source checksum")
            pages = [fact.pdf_page for fact in case.expected_facts] + list(case.remove_pages)
            if any(page < 1 or page > report["page_count"] for page in pages):
                raise ValueError("Gold or intervention page exceeds the source document")
            if any(f.pdf_page in case.remove_pages for f in case.expected_facts):
                raise ValueError("Expected evidence was removed by the intervention")
            if case.category == "missing_evidence" and (not case.remove_pages or case.answerable):
                raise ValueError(
                    "Missing-evidence cases need removed pages and an unanswerable label"
                )
            for quantity in (*case.expected_outputs, *case.expected_facts):
                if not quantity.value.is_finite():
                    raise ValueError("Expected values must be finite")
                if quantity.unit == "money" and not quantity.currency:
                    raise ValueError("Money labels require currency")
            approved.append(case.model_dump(mode="json"))
        except (ValueError, KeyError, TypeError) as exc:
            issues.append(f"{case_id}: {exc}")
    return {
        "case_count": len(cases),
        "approved_count": len(approved),
        "ready": not issues,
        "issues": issues,
        "cases": approved,
    }


def export_reviewed(packet_file: Path, output: Path) -> dict:
    packet = json.loads(packet_file.read_text())
    result = inspect_packet(packet)
    if not result["ready"]:
        raise ValueError(
            f"Review incomplete: {len(result['issues'])} issues; run review-check for details"
        )
    expected = packet.get("reserved_runtime_sha256")
    if expected != runtime_fingerprint():
        raise ValueError(
            "Inference runtime changed since reservation; version the evaluation explicitly"
        )
    for key, report in packet["reports"].items():
        path = (packet_file.parent / report["path"]).resolve()
        if digest(path) != report["sha256"]:
            raise ValueError(f"Source PDF changed: {key}")
    # Keep source paths correct when the export is saved in another directory.
    import os

    reports = {
        key: {
            **report,
            "path": os.path.relpath(
                (packet_file.parent / report["path"]).resolve(), output.parent.resolve()
            ),
        }
        for key, report in packet["reports"].items()
    }
    exported = {
        "definition": "Fresh report evaluation after recorded independent annotation review. Reviewer identity is self-reported; this tool validates completeness, not identity or expertise.",
        "frozen_runtime_sha256": expected,
        "experiment_sha256": experiment_fingerprint(),
        "review_packet_sha256": digest(packet_file),
        "ocr": "auto",
        "gold_policy": packet["gold_policy"],
        "reports": reports,
        "cases": result["cases"],
    }
    if output.exists():
        raise ValueError("Do not overwrite an existing evaluation manifest")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, exported)
    return {"exported_cases": len(result["cases"]), "manifest_sha256": digest(output)}
