"""Prepare immutable paired inputs, then run bounded, resumable model comparisons."""

import json
import os
import platform
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import httpx
import numpy as np

from finintel.calculator import CalculationError, execute
from finintel.datasets import load_corpus
from finintel.domain import Answer, Calculation, Citation, ComputedValue, Corpus, Plan
from finintel.evaluation import group_bootstrap
from finintel.qa_evaluation import QACase, runtime_fingerprint, score_answer, without_pages
from finintel.retrieval import CrossEncoderReranker, RetrievalEngine, SentenceEncoder
from finintel.service import validate_plan

from .requests import ARMS, REFUSALS, Context, ResponsesClient, request_body, retrieve_context


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def experiment_fingerprint() -> str:
    fingerprint = sha256()
    package = Path(__file__).resolve().parents[1]
    # Include evaluators, prompts, transport, CLI and runtime, not just inference code.
    for path in sorted(package.rglob("*.py")):
        fingerprint.update(str(path.relative_to(package)).encode())
        fingerprint.update(path.read_bytes())
    return fingerprint.hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n")


def prepare(case_file: Path, corpora_dir: Path, output: Path, method="bm25", revisions=None):
    spec = json.loads(case_file.read_text())
    if spec.get("frozen_runtime_sha256") != runtime_fingerprint():
        raise ValueError("Cases were frozen for a different inference runtime")
    cases = [QACase.model_validate(item) for item in spec["cases"]]
    if not cases or len({c.case_id for c in cases}) != len(cases):
        raise ValueError("Cases must be nonempty with unique IDs")
    revisions = revisions or {}
    ml = method != "bm25"
    encoder = SentenceEncoder(revision=revisions.get("embedding")) if ml else None
    reranker = (
        CrossEncoderReranker(revision=revisions.get("reranker"))
        if method == "hybrid_rerank"
        else None
    )
    corpora, engines, rows = {}, {}, []
    for case in cases:
        if len(case.question) > 2000:
            raise ValueError("Question exceeds the comparison input limit")
        if case.report_key not in corpora:
            corpus = load_corpus(corpora_dir / f"{case.report_key}.json")
            report = spec["reports"][case.report_key]
            if len(corpus.sources) != 1 or corpus.sources[0].sha256 != report["sha256"]:
                raise ValueError("Corpus does not match the frozen report hash")
            if corpus.sources[0].company != report["company"]:
                raise ValueError("Corpus company differs from the case manifest")
            corpora[case.report_key] = corpus
        key = (case.report_key, case.remove_pages)
        if key not in engines:
            selected = corpora[case.report_key]
            if case.remove_pages:
                selected = without_pages(selected, case.remove_pages)
            engines[key] = (selected, RetrievalEngine(selected, encoder, reranker))
        corpus, retrieval = engines[key]
        context = retrieve_context(corpus, case.question, retrieval, method)
        if len(json.dumps(context.payload())) > 150_000:
            raise ValueError("Retrieved context exceeds the 150,000-character input bound")
        rows.append({"case_id": case.case_id, "context": context.model_dump(mode="json")})
    # Never overwrite a prior freeze. All potentially failing parsing/retrieval happens first.
    output.mkdir(parents=True, exist_ok=False)
    (output / "contexts.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    write_json(output / "labels.json", spec)
    manifest = {
        "schema_version": 1,
        "case_count": len(cases),
        "arms": list(ARMS),
        "required_requests": len(cases) * len(ARMS),
        "paid_requests_made": 0,
        "method": method,
        "model_revisions": revisions,
        "inference_runtime_sha256": runtime_fingerprint(),
        "experiment_sha256": experiment_fingerprint(),
        "case_manifest_sha256": digest(case_file),
        "contexts_sha256": digest(output / "contexts.jsonl"),
        "labels_sha256": digest(output / "labels.json"),
        "corpora": {k: v.fingerprint for k, v in corpora.items()},
        "definition": "Paired development comparison; identical evidence/facts, model, effort and output-token cap. Direct RAG computes answers; program arm uses validated Decimal arithmetic. JSON formatting enables scoring in both arms.",
        "source_evaluation_definition": spec.get("definition"),
        "python": platform.python_version(),
    }
    write_json(output / "manifest.json", manifest)
    return manifest


def load_prepared(directory: Path):
    manifest = json.loads((directory / "manifest.json").read_text())
    for name, key in (("contexts.jsonl", "contexts_sha256"), ("labels.json", "labels_sha256")):
        if digest(directory / name) != manifest[key]:
            raise ValueError(f"Frozen file changed: {name}")
    if manifest["experiment_sha256"] != experiment_fingerprint():
        raise ValueError("Experiment code changed; create a new prepared comparison")
    labels = json.loads((directory / "labels.json").read_text())
    rows = [json.loads(line) for line in (directory / "contexts.jsonl").read_text().splitlines()]
    cases = {item["case_id"]: QACase.model_validate(item) for item in labels["cases"]}
    if len(rows) != manifest["case_count"] or {r["case_id"] for r in rows} != cases.keys():
        raise ValueError("Frozen cases and contexts do not match")
    return manifest, cases, rows


def normalize(context: Context, arm: str, call: dict) -> tuple[Answer, int]:
    base = dict(
        question=context.question,
        corpus_fingerprint=context.corpus_fingerprint,
        planner=f"comparison:{arm}",
        retrieved=context.hits,
        usage=call["usage"] or {},
    )
    if call["status"] != "completed":
        return Answer(
            **base, status="provider_unavailable", message=call["error"] or call["status"]
        ), 0
    parsed = call["parsed"]
    if parsed["status"] in REFUSALS:
        return Answer(**base, status=parsed["status"], message=parsed["reason"]), 0
    facts = {f.fact_id: f for f in context.facts}
    evidence = {e.evidence_id: e for e in context.evidence}
    invalid_ids = 0
    if arm == "program":
        if parsed["plan"] is None:
            return Answer(**base, status="invalid_calculation", message="Model omitted its plan"), 0
        plan = Plan.model_validate(parsed["plan"])
        try:
            validate_plan(
                plan,
                facts,
                Corpus(sources=(context.source,), evidence=context.evidence, facts=context.facts),
            )
            calculations = execute(plan, facts)
        except CalculationError as exc:
            return Answer(**base, status="invalid_calculation", message=str(exc)), 0
        output_steps = plan.output_steps
        used = {fid for c in calculations for fid in c.result.fact_ids}
    else:
        used = set(parsed["fact_ids"])
        invalid_ids = len(used - facts.keys())
        calculations = tuple(
            Calculation(
                step_id=f"output_{i}",
                label=item["label"],
                operation="model_generated",
                formula="Direct model output; no Python arithmetic verification",
                display_value=item["value"],
                result=ComputedValue(
                    value=Decimal(item["value"]),
                    unit=item["unit"],
                    currency=item["currency"],
                    fact_ids=tuple(sorted(used)),
                ),
            )
            for i, item in enumerate(parsed["outputs"])
        )
        output_steps = tuple(c.step_id for c in calculations)
    citations = tuple(
        Citation(fact=facts[fid], evidence=evidence[facts[fid].evidence_id], source=context.source)
        for fid in sorted(used)
        if fid in facts
    )
    return Answer(
        **base,
        status="answered",
        message=parsed["reason"],
        calculations=calculations,
        output_steps=output_steps,
        citations=citations,
    ), invalid_ids


def score_call(case: QACase, context: Context, arm: str, call: dict) -> dict:
    answer, invalid_ids = normalize(context, arm, call)
    scores = score_answer(case, answer, context.source.sha256)
    if invalid_ids:
        scores["total_citations"] += invalid_ids
        scores["citation_precision"] = scores["supported_citations"] / scores["total_citations"]
        scores["grounded_correct"] = False
    explicit_refusal = call["status"] == "completed" and answer.status in REFUSALS
    # Provider errors and invalid programs never earn successful-abstention credit.
    scores["safe_outcome"] = bool(
        scores["grounded_correct"] if case.answerable else explicit_refusal
    )
    scores.update(explicit_refusal=explicit_refusal, invalid_citation_ids=invalid_ids)
    return {**scores, "answer": answer.model_dump(mode="json")}


def summarize(rows: list[dict], expected_count: int) -> dict:
    summary = {"complete": len(rows) == expected_count * len(ARMS), "metrics": {}}
    for arm in ARMS:
        values = [r for r in rows if r["arm"] == arm]
        supported = [r for r in values if r["answerable"]]
        negatives = [r for r in values if not r["answerable"]]
        refusals = [r for r in values if r["explicit_refusal"]]
        total_citations = sum(r["total_citations"] for r in values)

        def mean(items, key):
            return sum(r[key] for r in items) / len(items) if items else None

        summary["metrics"][arm] = {
            "attempted_n": len(values),
            "answerable_n": len(supported),
            "negative_n": len(negatives),
            "coverage_answerable": mean(supported, "answered"),
            "numerical_accuracy_answerable": mean(supported, "numerically_correct"),
            "grounded_accuracy_answerable": mean(supported, "grounded_correct"),
            "citation_precision_micro": sum(r["supported_citations"] for r in values)
            / total_citations
            if total_citations
            else None,
            "citation_completeness_answerable": sum(
                r["citation_completeness"] or 0 for r in supported
            )
            / len(supported)
            if supported
            else None,
            "abstention_recall": mean(negatives, "explicit_refusal"),
            "abstention_precision": sum(not r["answerable"] for r in refusals) / len(refusals)
            if refusals
            else None,
            "false_answer_rate": mean(negatives, "answered"),
            "safe_outcome_rate": mean(values, "safe_outcome"),
            "safe_outcome_ci95_by_report": group_bootstrap(values, "safe_outcome")
            if values
            else None,
            "request_statuses": dict(Counter(r["call"]["status"] for r in values)),
            "answer_statuses": dict(Counter(r["answer"]["status"] for r in values)),
            "usage_missing_requests": sum(r["call"]["usage"] is None for r in values),
            "reported_tokens": {
                key: sum((r["call"]["usage"] or {}).get(key, 0) for r in values)
                for key in ("input_tokens", "output_tokens", "total_tokens")
            },
            "p95_provider_ms": float(np.percentile([r["call"]["latency_ms"] for r in values], 95))
            if values
            else None,
        }
    # Paired differences only over complete pairs; cluster resampling preserves report correlation.
    by_case = {}
    for row in rows:
        by_case.setdefault(row["case_id"], {})[row["arm"]] = row
    pairs = [
        {
            "report_group": pair["program"]["report_group"],
            "delta": int(pair["program"]["grounded_correct"])
            - int(pair["direct_rag"]["grounded_correct"]),
        }
        for pair in by_case.values()
        if len(pair) == 2 and pair["program"]["answerable"]
    ]
    summary["paired_grounded_delta"] = {
        "n": len(pairs),
        "program_minus_direct": sum(p["delta"] for p in pairs) / len(pairs) if pairs else None,
        "ci95_by_report": group_bootstrap(pairs, "delta") if pairs else None,
    }
    summary["limitations"] = [
        "Partial runs are diagnostics, not comparable benchmark scores.",
        "Direct baseline receives extracted facts and JSON formatting, making it stronger than unconstrained prose RAG.",
        "Same output-token cap; prompt/schema lengths and realized token use may differ.",
        "Reported token totals are lower bounds when usage is missing; no price estimate is assumed.",
        "Provider latency excludes precomputed retrieval, ingestion and postprocessing.",
        "Citation scoring validates operands, not every natural-language assertion or output label.",
    ]
    return summary


def run(
    prepared: Path,
    output: Path,
    api_key: str,
    model: str,
    effort: str,
    max_requests: int,
    max_output_tokens=5000,
    resume=False,
    client=None,
):
    manifest, cases, contexts = load_prepared(prepared)
    if not api_key or not model:
        raise ValueError("Set OPENAI_API_KEY and FININTEL_LLM_MODEL locally before a live run")
    if max_requests < 1 or not 256 <= max_output_tokens <= 16000:
        raise ValueError("Provide a positive request budget and 256–16000 output tokens")
    settings = {
        "prepared_manifest_sha256": digest(prepared / "manifest.json"),
        "model": model,
        "effort": effort,
        "max_output_tokens": max_output_tokens,
        "experiment_sha256": experiment_fingerprint(),
        "order": "Alternating arm order by case index; sequential, no automatic retries",
    }
    if resume:
        if json.loads((output / "settings.json").read_text()) != settings:
            raise ValueError("Resume settings differ from the original run")
        records = [
            json.loads(line) for line in (output / "predictions.jsonl").read_text().splitlines()
        ]
    else:
        if output.exists():
            raise ValueError("Output exists; choose a new directory or explicitly resume")
        records = []
    done = {(r["case_id"], r["arm"]) for r in records}
    if len(done) != len(records):
        raise ValueError("Duplicate saved requests; refusing to resume")
    valid_requests = {(row["case_id"], arm) for row in contexts for arm in ARMS}
    if not done <= valid_requests:
        raise ValueError("Checkpoint contains requests outside this prepared comparison")
    required = manifest["required_requests"] - len(done)
    if max_requests < required:
        raise ValueError(
            f"Remaining run needs {required} requests; budget is {max_requests}. Prepare a smaller pilot explicitly."
        )
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / "settings.json", settings)
        (output / "predictions.jsonl").touch()
    owned_client = client is None
    client = client or httpx.Client(timeout=60.0)
    provider = ResponsesClient(api_key, client)
    consecutive_errors, stopped, attempts = 0, False, 0
    try:
        for index, row in enumerate(contexts):
            context = Context.model_validate(row["context"])
            case = cases[row["case_id"]]
            for arm in ARMS if index % 2 == 0 else reversed(ARMS):
                if (case.case_id, arm) in done:
                    continue
                if attempts >= max_requests:
                    raise ValueError("Request budget exhausted before the next provider call")
                attempts += 1
                call = provider.call(request_body(context, arm, model, effort, max_output_tokens))
                record = {
                    "case_id": case.case_id,
                    "arm": arm,
                    "report_group": case.report_key,
                    "call": call,
                    **score_call(case, context, arm, call),
                }
                # Durable checkpoint before the next paid request. No automatic retry on failure.
                with (output / "predictions.jsonl").open("a") as stream:
                    stream.write(json.dumps(record) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                records.append(record)
                consecutive_errors = (
                    consecutive_errors + 1 if call["status"] == "provider_error" else 0
                )
                if call["http_status"] in {401, 403, 429} or consecutive_errors >= 3:
                    stopped = True
                    break
            if stopped:
                break
    finally:
        if owned_client:
            client.close()
        result = summarize(records, manifest["case_count"])
        result.update(settings=settings, stopped_after_provider_errors=stopped)
        write_json(output / "summary.json", result)
    return result
