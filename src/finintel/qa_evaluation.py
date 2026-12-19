"""End-to-end evaluation with gold labels kept outside the answering pipeline.

The case manifest defines a source PDF and expected quantities/operands. It never
passes expected answers, citation labels or case categories to FinancialEngine.
Missing-evidence cases remove a whole source page before retrieval.
"""

from __future__ import annotations

import json
import platform
import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
from pydantic import Field, model_validator

from finintel.datasets import save_corpus
from finintel.domain import Answer, Corpus, Record
from finintel.evaluation import abstention_metrics, group_bootstrap, numerical_equal
from finintel.ingestion import ingest_pdf
from finintel.ocr import OcrOptions
from finintel.provider import OpenAIPlanner
from finintel.retrieval import CrossEncoderReranker, RetrievalEngine, SentenceEncoder
from finintel.service import FinancialEngine


class ExpectedQuantity(Record):
    value: Decimal
    unit: str
    currency: str | None = None


class ExpectedFact(ExpectedQuantity):
    metric: str
    year: int
    pdf_page: int = Field(ge=1)


class QACase(Record):
    case_id: str
    report_key: str
    question: str
    category: str
    answerable: bool
    expected_outputs: tuple[ExpectedQuantity, ...] = ()
    expected_facts: tuple[ExpectedFact, ...] = ()
    remove_pages: tuple[int, ...] = ()

    @model_validator(mode="after")
    def complete_labels(self):
        if self.answerable and (not self.expected_outputs or not self.expected_facts):
            raise ValueError("Answerable cases require both numeric and citation labels")
        if not self.answerable and (self.expected_outputs or self.expected_facts):
            raise ValueError("Unanswerable cases cannot contain expected answers")
        return self


def _matching_quantity(actual, expected: ExpectedQuantity) -> bool:
    return actual.currency == expected.currency and numerical_equal(
        actual.value, expected.value, actual.unit, expected.unit
    )


def score_answer(case: QACase, answer: Answer, source_sha256: str) -> dict:
    answered = answer.status == "answered"
    output_values = [
        step.result for step in answer.calculations if step.step_id in answer.output_steps
    ]
    remaining = list(case.expected_outputs)
    for value in output_values:
        match = next((item for item in remaining if _matching_quantity(value, item)), None)
        if match is not None:
            remaining.remove(match)
    numeric_correct = bool(
        case.answerable
        and answered
        and not remaining
        and len(output_values) == len(case.expected_outputs)
    )
    supported = 0
    covered: set[int] = set()
    for citation in answer.citations:
        fact = citation.fact
        for index, expected in enumerate(case.expected_facts):
            if (
                citation.source.sha256 == source_sha256
                and citation.evidence.location.pdf_page == expected.pdf_page
                and fact.year == expected.year
                and fact.unit == expected.unit
                and fact.currency == expected.currency
                and fact.value * fact.scale == expected.value
                and re.sub(r"\s+", " ", fact.metric.lower()).strip(" :*")
                == re.sub(r"\s+", " ", expected.metric.lower()).strip(" :*")
            ):
                supported += 1
                covered.add(index)
                break
    precision = supported / len(answer.citations) if answer.citations else None
    completeness = len(covered) / len(case.expected_facts) if case.expected_facts else None
    grounded_correct = numeric_correct and precision == 1 and completeness == 1
    return {
        "answerable": case.answerable,
        "answered": answered,
        "numerically_correct": numeric_correct,
        "citation_precision": precision,
        "citation_completeness": completeness,
        "grounded_correct": grounded_correct,
        "safe_outcome": bool(grounded_correct if case.answerable else not answered),
        "supported_citations": supported,
        "total_citations": len(answer.citations),
    }


def without_pages(corpus: Corpus, removed_pages: tuple[int, ...]) -> Corpus:
    evidence = tuple(e for e in corpus.evidence if e.location.pdf_page not in removed_pages)
    kept_ids = {e.evidence_id for e in evidence}
    return Corpus(
        sources=corpus.sources,
        evidence=evidence,
        facts=tuple(f for f in corpus.facts if f.evidence_id in kept_ids),
        warnings=(*corpus.warnings, f"Evaluation intervention: removed pages {removed_pages}"),
    )


def runtime_fingerprint() -> str:
    digest = sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        # Scoring/reporting code is not part of the inference system.
        if path.name in {"qa_evaluation.py", "evaluation.py", "cli.py"}:
            continue
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_qa_evaluation(
    case_file: Path,
    output_dir: Path,
    ml: bool = False,
    revisions: dict | None = None,
    planner: OpenAIPlanner | None = None,
) -> dict:
    spec = json.loads(case_file.read_text())
    cases = [QACase.model_validate(item) for item in spec["cases"]]
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Case IDs must be unique")
    runtime_sha = runtime_fingerprint()
    if spec.get("frozen_runtime_sha256") != runtime_sha:
        raise ValueError(
            "Runtime differs from the frozen evaluation manifest; create a new version and label it as a post-hoc run"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    revisions = revisions or {}
    encoder = SentenceEncoder(revision=revisions.get("embedding")) if ml else None
    reranker = CrossEncoderReranker(revision=revisions.get("reranker")) if ml else None
    methods = ["bm25", "dense", "hybrid", "hybrid_rerank"] if ml else ["bm25"]
    corpora = {}
    ingestion_timings = {}
    for key, source in spec["reports"].items():
        path = (case_file.parent / source["path"]).resolve()
        if sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError(f"Source checksum mismatch: {key}")
        ingestion_start = perf_counter()
        corpora[key] = ingest_pdf(
            path,
            source["company"],
            source.get("report_year", 2023),
            source.get("currency", "USD"),
            source["url"],
            ocr=OcrOptions(mode=spec.get("ocr", "off"), cache=output_dir / "ocr-cache"),
        )
        ingestion_timings[key] = (perf_counter() - ingestion_start) * 1000
        save_corpus(corpora[key], output_dir / "corpora" / f"{key}.json")
        print(f"Ingested {key}: {len(corpora[key].facts)} facts", flush=True)
    engines = {}
    rows = []
    for case in cases:
        print(f"Evaluating {case.case_id}", flush=True)
        engine_key = (case.report_key, case.remove_pages)
        if engine_key not in engines:
            corpus = corpora[case.report_key]
            if case.remove_pages:
                corpus = without_pages(corpus, case.remove_pages)
            engines[engine_key] = FinancialEngine(
                corpus,
                RetrievalEngine(corpus, encoder, reranker, output_dir / "embedding-cache"),
                planner,
            )
        engine = engines[engine_key]
        for method in methods:
            start = perf_counter()
            answer = engine.answer(case.question, method)
            elapsed = (perf_counter() - start) * 1000
            rows.append(
                {
                    "case_id": case.case_id,
                    "report_group": case.report_key,
                    "category": case.category,
                    "method": method,
                    "latency_ms": elapsed,
                    **score_answer(case, answer, spec["reports"][case.report_key]["sha256"]),
                    "answer": answer.model_dump(mode="json"),
                }
            )
    manifest = {
        "case_manifest_sha256": sha256(case_file.read_bytes()).hexdigest(),
        "runtime_sha256": runtime_sha,
        "case_count": len(cases),
        "report_count": len(corpora),
        "case_categories": dict(Counter(case.category for case in cases)),
        "definition": spec["definition"],
        "model_revisions": revisions,
        "planner": "deterministic-v1" if planner is None else planner.model,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "corpora": {
            key: {
                "fingerprint": value.fingerprint,
                "evidence": len(value.evidence),
                "facts": len(value.facts),
                "ingestion_ms": ingestion_timings[key],
                "ocr_pages": len(
                    {
                        e.location.pdf_page
                        for e in value.evidence
                        if e.extraction and e.extraction.method == "ocr"
                    }
                ),
                "verified_ocr_rows": sum(
                    e.kind == "table_row"
                    and e.extraction is not None
                    and e.extraction.validation == "dual_pass_agreement"
                    for e in value.evidence
                ),
                "warnings": value.warnings,
            }
            for key, value in corpora.items()
        },
    }
    summary = {"manifest": manifest, "metrics": {}}
    for method in methods:
        values = [row for row in rows if row["method"] == method]
        answerable = [row for row in values if row["answerable"]]
        answered = [row for row in answerable if row["answered"]]
        total_citations = sum(row["total_citations"] for row in values)
        summary["metrics"][method] = {
            "n": len(values),
            "answerable_n": len(answerable),
            "answered_answerable_n": len(answered),
            "numerical_accuracy_answerable": float(
                np.mean([row["numerically_correct"] for row in answerable])
            )
            if answerable
            else None,
            "numerical_accuracy_when_answered": float(
                np.mean([row["numerically_correct"] for row in answered])
            )
            if answered
            else None,
            "grounded_accuracy_answerable": float(
                np.mean([row["grounded_correct"] for row in answerable])
            )
            if answerable
            else None,
            "safe_outcome_rate": float(np.mean([row["safe_outcome"] for row in values])),
            "safe_outcome_ci95_by_report": group_bootstrap(values, "safe_outcome"),
            "citation_precision_micro": sum(row["supported_citations"] for row in values)
            / total_citations
            if total_citations
            else None,
            "citation_completeness_answerable": float(
                np.mean([row["citation_completeness"] or 0 for row in answerable])
            )
            if answerable
            else None,
            **abstention_metrics(
                [row["answerable"] for row in values], [row["answered"] for row in values]
            ),
            "p95_engine_ms": float(np.percentile([row["latency_ms"] for row in values], 95)),
            "latency_scope": "warm models, sequential in-process answering; PDF ingestion, indexing, startup and HTTP excluded",
            "statuses": dict(Counter(row["answer"]["status"] for row in values)),
        }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (output_dir / "predictions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
