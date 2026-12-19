"""Command-line ingestion, answering, evaluation, database loading and local serving."""

import argparse
import json
import os
from pathlib import Path

from finintel.datasets import load_corpus, save_corpus


def main() -> None:
    parser = argparse.ArgumentParser(prog="finintel")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="Parse a report PDF with selective OCR")
    ingest.add_argument("pdf", type=Path)
    ingest.add_argument("--company", required=True)
    ingest.add_argument("--year", type=int)
    ingest.add_argument("--currency", choices=["USD", "EUR", "GBP", "INR", "JPY"])
    ingest.add_argument("--source-url", default="")
    ingest.add_argument("--output", type=Path, required=True)
    ingest.add_argument("--ocr", choices=["auto", "off"], default="auto")
    ingest.add_argument("--tessdata", type=Path)
    ingest.add_argument("--ocr-cache", type=Path, default=Path("data/cache/ocr"))
    ask = sub.add_parser("ask", help="Answer with the deterministic local planner")
    ask.add_argument("question")
    ask.add_argument("--corpus", type=Path, required=True)
    ask.add_argument("--document-id")
    evaluate = sub.add_parser(
        "evaluate-retrieval", help="Evaluate held-out within-excerpt FinQA retrieval"
    )
    evaluate.add_argument("dataset", type=Path)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--count", type=int, default=100)
    evaluate.add_argument("--seed", type=int, default=1729)
    evaluate.add_argument("--ml", action="store_true")
    evaluate.add_argument("--model-lock", type=Path, default=Path("configs/model-lock.json"))
    evaluate.add_argument("--cache", type=Path, default=Path("data/cache"))
    qa = sub.add_parser("evaluate-qa", help="Score a frozen PDF question manifest end to end")
    qa.add_argument("cases", type=Path)
    qa.add_argument("--output", type=Path, required=True)
    qa.add_argument("--ml", action="store_true")
    qa.add_argument("--model-lock", type=Path, default=Path("configs/model-lock.json"))
    database = sub.add_parser(
        "load-postgres", help="Store an immutable corpus and optional vectors"
    )
    database.add_argument("corpus", type=Path)
    database.add_argument("--ml", action="store_true")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "ingest":
        from finintel.ingestion import ingest_pdf
        from finintel.ocr import OcrOptions

        corpus = ingest_pdf(
            args.pdf,
            args.company,
            args.year,
            args.currency,
            args.source_url,
            ocr=OcrOptions(mode=args.ocr, tessdata=args.tessdata, cache=args.ocr_cache),
        )
        save_corpus(corpus, args.output)
        manifest_path = args.output.parent / "pdf-paths.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        manifest[corpus.sources[0].document_id] = os.path.relpath(
            args.pdf.resolve(), manifest_path.parent.resolve()
        )
        manifest_path.write_text(json.dumps(manifest, indent=2))
        print(
            json.dumps(
                {
                    "document_id": corpus.sources[0].document_id,
                    "fingerprint": corpus.fingerprint,
                    "evidence": len(corpus.evidence),
                    "facts": len(corpus.facts),
                    "warnings": corpus.warnings,
                },
                indent=2,
            )
        )
    elif args.command == "ask":
        from finintel.service import FinancialEngine

        result = FinancialEngine(load_corpus(args.corpus)).answer(
            args.question, document_id=args.document_id
        )
        print(result.model_dump_json(indent=2))
    elif args.command == "evaluate-retrieval":
        from finintel.evaluation import run_retrieval_evaluation

        revisions = json.loads(args.model_lock.read_text()) if args.model_lock.exists() else {}
        result = run_retrieval_evaluation(
            args.dataset, args.output, args.count, args.seed, args.ml, revisions, args.cache
        )
        print(json.dumps(result["metrics"], indent=2))
    elif args.command == "evaluate-qa":
        from finintel.qa_evaluation import run_qa_evaluation

        revisions = json.loads(args.model_lock.read_text()) if args.model_lock.exists() else {}
        result = run_qa_evaluation(args.cases, args.output, args.ml, revisions)
        print(json.dumps(result["metrics"], indent=2))
    elif args.command == "load-postgres":
        from finintel.retrieval import SentenceEncoder
        from finintel.storage import PostgresStore

        if not os.environ.get("DATABASE_URL"):
            parser.error("Set DATABASE_URL before loading PostgreSQL")
        store = PostgresStore(os.environ["DATABASE_URL"])
        store.initialize()
        lock_path = Path("configs/model-lock.json")
        revisions = json.loads(lock_path.read_text()) if lock_path.exists() else {}
        print(
            store.save(
                load_corpus(args.corpus),
                SentenceEncoder(revision=revisions.get("embedding")) if args.ml else None,
            )
        )
    elif args.command == "serve":
        import uvicorn

        uvicorn.run("finintel.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
