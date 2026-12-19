import json
from hashlib import sha256

import pytest

from finintel.experiments.annotations import export_reviewed, inspect_packet
from finintel.qa_evaluation import runtime_fingerprint


def packet():
    return {
        "reserved_runtime_sha256": runtime_fingerprint(),
        "gold_policy": "Reviewed source",
        "reports": {"example": {"sha256": "a" * 64, "page_count": 10, "path": "source.pdf"}},
        "cases": [
            {
                "case_id": "one",
                "report_key": "example",
                "question": "Missing?",
                "category": "missing_evidence",
                "answerable": False,
                "remove_pages": [4],
                "review": {
                    "status": "approved",
                    "annotator": "Person A",
                    "reviewer": "Person B",
                    "reviewed_at": "2026-10-14",
                    "notes": "All alternate evidence checked.",
                },
            }
        ],
    }


@pytest.mark.parametrize(
    "change", ["pending", "same_reviewer", "no_pages", "outside_pages", "no_notes", "future_date"]
)
def test_incomplete_or_invalid_reviews_cannot_export(change):
    value = packet()
    case = value["cases"][0]
    if change == "pending":
        case["review"]["status"] = "pending"
    elif change == "same_reviewer":
        case["review"]["reviewer"] = "Person A"
    elif change == "no_pages":
        case["remove_pages"] = []
    elif change == "outside_pages":
        case["remove_pages"] = [11]
    elif change == "no_notes":
        case["review"]["notes"] = ""
    else:
        case["review"]["reviewed_at"] = "2999-01-01"
    assert not inspect_packet(value)["ready"]


def test_review_export_checks_source_and_preserves_review_hash(tmp_path):
    value = packet()
    source = tmp_path / "source.pdf"
    source.write_bytes(b"test source bytes")
    value["reports"]["example"]["sha256"] = sha256(source.read_bytes()).hexdigest()
    path = tmp_path / "review.json"
    path.write_text(json.dumps(value))
    output = tmp_path / "frozen/cases.json"
    result = export_reviewed(path, output)
    assert result["exported_cases"] == 1
    frozen = json.loads(output.read_text())
    assert frozen["review_packet_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert (output.parent / frozen["reports"]["example"]["path"]).resolve() == source
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Source PDF changed"):
        export_reviewed(path, tmp_path / "another.json")
