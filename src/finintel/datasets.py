"""Dataset adapters. Runtime evidence is explicitly allowlisted; gold stays separate."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from finintel.domain import Corpus, Evidence, Location, Source, stable_id


@dataclass(frozen=True)
class EvaluationQuestion:
    question_id: str
    question: str
    corpus: Corpus
    gold_evidence_ids: frozenset[str]
    expected_answer: str
    gold_program: str
    report_group: str


def finqa_evidence(example: dict) -> Corpus:
    """Never read qa, *_retrieved, model_input, or gold annotations here."""
    example_id = example["id"]
    doc_id = stable_id("finqa", example_id)
    safe_input = {key: example.get(key, []) for key in ("pre_text", "post_text", "table")}
    digest = sha256(json.dumps(safe_input, sort_keys=True).encode()).hexdigest()
    source = Source(
        document_id=doc_id,
        title=f"FinQA excerpt {example_id}",
        company=example_id.split("/")[0],
        sha256=digest,
        source_type="finqa",
        source_url="https://github.com/czyssrs/FinQA",
        parser_version="finqa-v1",
    )
    evidence = []
    # Official text indices address pre_text + post_text in that order.
    for index, text in enumerate(list(safe_input["pre_text"]) + list(safe_input["post_text"])):
        evidence.append(
            Evidence(
                evidence_id=f"{doc_id}:text_{index}",
                document_id=doc_id,
                kind="text",
                text=text,
                location=Location(dataset_locator=f"{example_id}:text_{index}"),
            )
        )
    table = safe_input["table"]
    headers = tuple(map(str, table[0])) if table else ()
    for index, row in enumerate(table):
        cells = tuple(map(str, row))
        if index == 0:
            text = " | ".join(cells)
        else:
            # Identical representation for positive and negative rows; no label leakage.
            text = f"{cells[0]}: " + "; ".join(
                f"{headers[col] if col < len(headers) else f'column {col}'} = {value}"
                for col, value in enumerate(cells[1:], 1)
            )
        evidence.append(
            Evidence(
                evidence_id=f"{doc_id}:table_{index}",
                document_id=doc_id,
                kind="table_row",
                text=text,
                cells=cells,
                headers=headers,
                location=Location(row_index=index, dataset_locator=f"{example_id}:table_{index}"),
            )
        )
    return Corpus(sources=(source,), evidence=tuple(evidence))


def load_finqa(path: Path) -> list[EvaluationQuestion]:
    examples = json.loads(path.read_text())
    result = []
    for item in examples:
        corpus = finqa_evidence(item)
        doc_id = corpus.sources[0].document_id
        qa = item["qa"]
        gold = frozenset(f"{doc_id}:{key}" for key in qa.get("gold_inds", {}))
        if not gold.issubset({e.evidence_id for e in corpus.evidence}):
            raise ValueError(f"Unresolved gold evidence in {item['id']}")
        result.append(
            EvaluationQuestion(
                question_id=item["id"],
                question=qa["question"],
                corpus=corpus,
                gold_evidence_ids=gold,
                expected_answer=str(qa.get("exe_ans", qa.get("answer", ""))),
                gold_program=qa.get("program", ""),
                report_group="/".join(item["id"].split("/")[:2]),
            )
        )
    return result


def save_corpus(corpus: Corpus, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(corpus.model_dump_json(indent=2))
    temporary.replace(path)


def load_corpus(path: Path) -> Corpus:
    return Corpus.model_validate_json(path.read_text())
