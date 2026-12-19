"""FastAPI application factory. State is loaded once, never rebuilt per request."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from finintel.datasets import load_corpus
from finintel.domain import Answer, Record
from finintel.provider import OpenAIPlanner
from finintel.retrieval import CrossEncoderReranker, RetrievalEngine, SentenceEncoder
from finintel.service import FinancialEngine


class QuestionRequest(Record):
    question: str = Field(min_length=5, max_length=2000)
    document_id: str | None = None
    retrieval: Literal["bm25", "dense", "hybrid", "hybrid_rerank"] = "bm25"


def create_app(
    engine: FinancialEngine | None = None, pdf_paths: dict[str, Path] | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.engine is None:
            corpus_path = Path(os.environ.get("FININTEL_CORPUS", "data/index/microsoft-2023.json"))
            store = None
            if os.environ.get("FININTEL_STORAGE", "json") == "postgres":
                from finintel.storage import PostgresStore

                store = PostgresStore(os.environ["DATABASE_URL"])
                corpus = store.load(os.environ["FININTEL_CORPUS_FINGERPRINT"])
            else:
                corpus = load_corpus(corpus_path) if corpus_path.exists() else None
            if corpus is not None:
                lock_path = Path(os.environ.get("FININTEL_MODEL_LOCK", "configs/model-lock.json"))
                revisions = json.loads(lock_path.read_text()) if lock_path.exists() else {}
                use_ml = os.environ.get("FININTEL_RETRIEVAL", "bm25") != "bm25"
                encoder = (
                    SentenceEncoder(
                        revision=os.environ.get(
                            "FININTEL_EMBEDDING_REVISION", revisions.get("embedding")
                        )
                    )
                    if use_ml
                    else None
                )
                reranker = (
                    CrossEncoderReranker(
                        revision=os.environ.get(
                            "FININTEL_RERANKER_REVISION", revisions.get("reranker")
                        )
                    )
                    if use_ml
                    else None
                )
                retrieval = RetrievalEngine(
                    corpus, encoder if store is None else None, reranker, Path("data/cache")
                )
                if store and encoder:
                    from finintel.storage import PgDenseRetriever

                    retrieval.dense = PgDenseRetriever(store, corpus, encoder)
                planner = None
                if os.environ.get("FININTEL_PLANNER", "deterministic") == "openai":
                    planner = OpenAIPlanner(
                        os.environ.get("OPENAI_API_KEY", ""),
                        os.environ.get("FININTEL_LLM_MODEL", ""),
                        os.environ.get("FININTEL_LLM_EFFORT", "medium"),
                    )
                app.state.engine = FinancialEngine(corpus, retrieval, planner)
                # A manifest maps IDs to trusted local files. Requests never supply filesystem paths.
                manifest_path = Path(
                    os.environ.get("FININTEL_PDF_MANIFEST", "data/index/pdf-paths.json")
                )
                if manifest_path.exists():
                    manifest = json.loads(manifest_path.read_text())
                    app.state.pdf_paths = {
                        key: (manifest_path.parent / value).resolve()
                        for key, value in manifest.items()
                    }
        yield
        if app.state.engine and app.state.engine.planner:
            app.state.engine.planner.close()

    app = FastAPI(title="Financial Document Intelligence", version="0.2.0", lifespan=lifespan)
    app.state.engine = engine
    app.state.pdf_paths = pdf_paths or {}
    app.mount(
        "/static", StaticFiles(directory=str(files("finintel").joinpath("static"))), name="static"
    )

    def current() -> FinancialEngine:
        if app.state.engine is None:
            raise HTTPException(
                503, "No corpus loaded. Run the documented PDF ingestion command first."
            )
        return app.state.engine

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def demo():
        return HTMLResponse(files("finintel").joinpath("static/index.html").read_text())

    @app.get("/health")
    def health():
        active = app.state.engine
        return {
            "status": "ready" if active else "no_corpus",
            "version": "0.2.0",
            "llm_enabled": bool(active and active.planner),
            "dense_enabled": bool(active and active.retrieval.dense),
            "reranker_enabled": bool(active and active.retrieval.reranker),
        }

    @app.get("/documents")
    def documents():
        active = current()
        return {
            "documents": [source.model_dump(mode="json") for source in active.corpus.sources],
            "corpus_fingerprint": active.fingerprint,
            "evidence_count": len(active.corpus.evidence),
            "fact_count": len(active.corpus.facts),
            "warnings": active.corpus.warnings,
        }

    @app.post("/ask", response_model=Answer)
    def ask(request: QuestionRequest):
        try:
            return current().answer(request.question, request.retrieval, request.document_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/evidence/{evidence_id}")
    def evidence(evidence_id: str):
        active = current()
        item = active.evidence.get(evidence_id)
        if item is None:
            raise HTTPException(404, "Unknown evidence ID")
        return {
            "evidence": item.model_dump(mode="json"),
            "source": active.sources[item.document_id].model_dump(mode="json"),
            "facts": [
                f.model_dump(mode="json")
                for f in active.corpus.facts
                if f.evidence_id == evidence_id
            ],
        }

    @app.get("/documents/{document_id}/pdf")
    def pdf(document_id: str):
        if document_id not in current().sources:
            raise HTTPException(404, "Unknown document")
        path = app.state.pdf_paths.get(document_id)
        if not path or not path.is_file():
            raise HTTPException(404, "The original PDF is not configured on this server")
        from hashlib import sha256

        if sha256(path.read_bytes()).hexdigest() != current().sources[document_id].sha256:
            raise HTTPException(
                409, "The PDF changed since ingestion; re-ingest it before citing it"
            )
        return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")

    return app


app = create_app()
