"""Evidence selection, planning, validation, deterministic execution and citations."""

import re
from time import perf_counter

from finintel.calculator import CalculationError, execute
from finintel.domain import Answer, Citation, Corpus, Fact, Plan
from finintel.numbers import display_decimal
from finintel.planning import PlanningFailure, deterministic_plan
from finintel.provider import OpenAIPlanner
from finintel.retrieval import RetrievalEngine, reciprocal_rank_fusion


def validate_plan(plan: Plan, selected: dict[str, Fact], corpus: Corpus) -> None:
    evidence = {e.evidence_id: e for e in corpus.evidence}
    documents = {s.document_id: s for s in corpus.sources}
    dependencies: dict[str, set[str]] = {}
    for step in plan.steps:
        label_without_years = re.sub(r"\b(?:FY)?(?:19|20)\d{2}\b", "", step.label, flags=re.I)
        if re.search(r"\d", label_without_years):
            raise CalculationError("Step labels must not assert unverified numeric results")
        used = set()
        for operand in step.operands:
            if operand.kind == "fact":
                if operand.ref not in selected:
                    raise CalculationError(
                        "The plan references evidence outside its retrieved context"
                    )
                trace = evidence[selected[operand.ref].evidence_id].extraction
                if trace and trace.method == "ocr" and trace.validation != "dual_pass_agreement":
                    raise CalculationError("OCR figures require agreement across two readings")
                used.add(operand.ref)
            else:
                if operand.ref not in dependencies:
                    raise CalculationError("Forward or unknown step reference")
                used.update(dependencies[operand.ref])
        dependencies[step.step_id] = used
        companies = {
            documents[evidence[selected[fid].evidence_id].document_id].company for fid in used
        }
        if len(companies) > 1:
            raise CalculationError(
                "Cross-company calculations require an explicitly supported workflow"
            )
        if step.operation in {"ratio_percent", "divide"}:
            years = {selected[fid].year for fid in used}
            if len(years) > 1:
                raise CalculationError("A ratio mixes different fiscal periods")


class FinancialEngine:
    def __init__(
        self,
        corpus: Corpus,
        retrieval: RetrievalEngine | None = None,
        planner: OpenAIPlanner | None = None,
    ):
        self.corpus = corpus
        self.retrieval = retrieval or RetrievalEngine(corpus)
        self.planner = planner
        self.evidence = {e.evidence_id: e for e in corpus.evidence}
        self.sources = {s.document_id: s for s in corpus.sources}
        self.fingerprint = corpus.fingerprint

    def answer(self, question: str, method: str = "bm25", document_id: str | None = None) -> Answer:
        start = perf_counter()
        planner_name = f"openai:{self.planner.model}" if self.planner else "deterministic-v1"
        timings: dict[str, float] = {}
        base = {
            "question": question,
            "corpus_fingerprint": self.fingerprint,
            "planner": planner_name,
        }
        if document_id and document_id not in self.sources:
            raise ValueError("Unknown document ID")
        if document_id is None:
            if len(self.sources) != 1:
                return Answer(
                    **base,
                    status="needs_clarification",
                    message="Select one report before asking a financial question.",
                )
            document_id = next(iter(self.sources))
        # Retrieval is independent of the planner. Query wording must retrieve all required operands.
        query = question
        if "margin" in question.lower():
            metric = (
                "operating income income from operations"
                if "operating" in question.lower()
                else "consolidated net income net earnings"
                if "net" in question.lower()
                else "gross margin"
            )
            years = " ".join(re.findall(r"\b(?:19|20)\d{2}\b", question))
            queries = [
                f"CONSOLIDATED STATEMENTS {label} {years}"
                for label in (metric, "revenue revenues total net sales")
            ]
            hits = tuple(
                hit.model_copy(update={"method": f"{method}:query_fusion"})
                for hit in reciprocal_rank_fusion(
                    [self.retrieval.search(q, method, 8, document_id) for q in queries], k=12
                )
            )
        else:
            # Expand financial synonyms without using report-specific values or gold labels.
            terms = None
            if "operating income" in question.lower():
                terms = "operating income income from operations"
            elif "net income" in question.lower():
                terms = "consolidated net income net earnings"
            elif re.search(r"\b(revenue|sales)\b", question, re.I):
                terms = "revenue revenues total net sales"
            if terms and self.planner is None:
                years = " ".join(re.findall(r"\b(?:19|20)\d{2}\b", question))
                query = f"CONSOLIDATED STATEMENTS {terms} {years}"
            hits = tuple(self.retrieval.search(query, method, 12, document_id))
        timings["retrieval"] = (perf_counter() - start) * 1000
        selected_ids = {hit.evidence_id for hit in hits}
        selected = {f.fact_id: f for f in self.corpus.facts if f.evidence_id in selected_ids}
        usage = {}
        try:
            planning_start = perf_counter()
            if self.planner:
                plan, usage = self.planner.plan(
                    question,
                    list(selected.values()),
                    [self.evidence[h.evidence_id] for h in hits],
                    self.sources[document_id].company,
                )
            else:
                plan = deterministic_plan(
                    question, list(selected.values()), self.sources[document_id].company
                )
            timings["planning"] = (perf_counter() - planning_start) * 1000
            calculate_start = perf_counter()
            validate_plan(plan, selected, self.corpus)
            calculations = execute(plan, selected)
            timings["validation_and_calculation"] = (perf_counter() - calculate_start) * 1000
            used_ids = {fid for calculation in calculations for fid in calculation.result.fact_ids}
            citations = tuple(
                Citation(
                    fact=selected[fid],
                    evidence=self.evidence[selected[fid].evidence_id],
                    source=self.sources[self.evidence[selected[fid].evidence_id].document_id],
                )
                for fid in sorted(used_ids)
            )
            outputs = [c for c in calculations if c.step_id in plan.output_steps]
            message = "; ".join(
                f"{c.label}: {display_decimal(c.result.value)} "
                f"{c.result.currency or c.result.unit.replace('_', ' ')}"
                for c in outputs
            )
            timings["total"] = (perf_counter() - start) * 1000
            return Answer(
                **base,
                status="answered",
                message=message,
                calculations=calculations,
                output_steps=plan.output_steps,
                citations=citations,
                retrieved=hits,
                timings_ms=timings,
                usage=usage,
                limitations=(
                    "Rounded display: 2 decimals; calculations retain Decimal precision.",
                    "The selected report defines the company and accounting version.",
                )
                + (
                    (
                        "OCR figures agreed at two resolutions; shared recognition errors remain possible. Review the cited page.",
                    )
                    if any(
                        c.evidence.extraction and c.evidence.extraction.method == "ocr"
                        for c in citations
                    )
                    else ()
                ),
            )
        except PlanningFailure as failure:
            status, message = failure.status, failure.reason
        except CalculationError as failure:
            status, message = "invalid_calculation", str(failure)
        timings["total"] = (perf_counter() - start) * 1000
        return Answer(
            **base, status=status, message=message, retrieved=hits, timings_ms=timings, usage=usage
        )
