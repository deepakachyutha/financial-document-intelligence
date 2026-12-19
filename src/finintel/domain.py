"""Serializable contracts shared by ingestion, retrieval, calculation and the API."""

from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def stable_id(*parts: object) -> str:
    return sha256("\x1f".join(map(str, parts)).encode()).hexdigest()[:24]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(Record):
    document_id: str
    title: str
    company: str
    report_year: int | None = None
    currency: str | None = None
    sha256: str
    source_url: str = ""
    source_type: Literal["pdf", "finqa", "synthetic"]
    page_count: int | None = None
    parser_version: str
    extraction_profile: str = ""


class Location(Record):
    pdf_page: int | None = Field(default=None, ge=1)
    printed_page: str | None = None
    bbox: tuple[float, float, float, float] | None = None
    table_id: str | None = None
    row_index: int | None = None
    dataset_locator: str | None = None


class ExtractionTrace(Record):
    method: Literal["native_pdf", "ocr"]
    engine: str
    language: str | None = None
    model_sha256: str | None = None
    dpi: int | None = None
    verification_dpi: int | None = None
    validation: Literal["not_applicable", "unverified", "dual_pass_agreement"] = "not_applicable"


class Evidence(Record):
    evidence_id: str
    document_id: str
    kind: Literal["text", "table_row"]
    text: str
    location: Location
    # Header/context is included in retrieval and citations, not discarded during chunking.
    heading: str = ""
    cells: tuple[str, ...] = ()
    headers: tuple[str, ...] = ()
    extraction: ExtractionTrace | None = None


class Fact(Record):
    fact_id: str
    evidence_id: str
    metric: str
    raw: str
    value: Decimal
    year: int | None
    unit: Literal["money", "percent", "count", "number", "unknown"]
    currency: str | None = None
    scale: Decimal = Decimal("1")
    scope: str = "unspecified"
    column_index: int | None = None

    @model_validator(mode="after")
    def finite_numbers(self) -> Fact:
        if not self.value.is_finite() or not self.scale.is_finite() or self.scale <= 0:
            raise ValueError("Facts require finite values and a positive finite scale")
        if self.unit == "money" and self.currency is None:
            raise ValueError("A money fact requires an explicit currency")
        return self


class Corpus(Record):
    schema_version: str = "1"
    sources: tuple[Source, ...]
    evidence: tuple[Evidence, ...]
    facts: tuple[Fact, ...] = ()
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def references_resolve(self) -> Corpus:
        documents = {s.document_id: s for s in self.sources}
        evidence = {e.evidence_id: e for e in self.evidence}
        if len(documents) != len(self.sources) or len(evidence) != len(self.evidence):
            raise ValueError("Document and evidence IDs must be unique")
        if len({f.fact_id for f in self.facts}) != len(self.facts):
            raise ValueError("Fact IDs must be unique")
        for item in self.evidence:
            if item.document_id not in documents:
                raise ValueError("Evidence references an unknown document")
            source = documents[item.document_id]
            page = item.location.pdf_page
            if source.source_type == "pdf" and page is None:
                raise ValueError("PDF evidence must identify a physical page")
            if page and source.page_count and page > source.page_count:
                raise ValueError("Evidence page exceeds document length")
            if source.source_type == "finqa" and page is not None:
                raise ValueError("FinQA excerpts must not invent PDF pages")
        if any(f.evidence_id not in evidence for f in self.facts):
            raise ValueError("Fact references unknown evidence")
        return self

    @property
    def fingerprint(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()


class SearchHit(Record):
    evidence_id: str
    score: float
    method: str


class Operand(Record):
    """An operand references a fact or a previous step; it cannot inject a literal."""

    kind: Literal["fact", "step"]
    ref: str


class Step(Record):
    step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    operation: Literal[
        "identity",
        "add",
        "subtract",
        "multiply",
        "divide",
        "ratio_percent",
        "percent_change",
        "percentage_point_change",
        "average",
    ]
    operands: tuple[Operand, ...] = Field(min_length=1, max_length=12)
    label: str = Field(min_length=1, max_length=200)


class Plan(Record):
    steps: tuple[Step, ...] = Field(min_length=1, max_length=20)
    output_steps: tuple[str, ...] = Field(min_length=1, max_length=10)
    explanation: str = Field(default="", max_length=1000)


class ComputedValue(Record):
    value: Decimal
    unit: str
    currency: str | None = None
    fact_ids: tuple[str, ...]


class Calculation(Record):
    step_id: str
    label: str
    operation: str
    formula: str
    display_value: str
    result: ComputedValue


class Citation(Record):
    fact: Fact
    evidence: Evidence
    source: Source


class Answer(Record):
    status: Literal[
        "answered",
        "insufficient_evidence",
        "needs_clarification",
        "unsupported_question",
        "invalid_calculation",
        "provider_unavailable",
        "processing_error",
    ]
    question: str
    message: str
    calculations: tuple[Calculation, ...] = ()
    output_steps: tuple[str, ...] = ()
    citations: tuple[Citation, ...] = ()
    retrieved: tuple[SearchHit, ...] = ()
    corpus_fingerprint: str
    planner: str
    timings_ms: dict[str, float] = Field(default_factory=dict)
    usage: dict[str, int] = Field(default_factory=dict)
    limitations: tuple[str, ...] = ()
