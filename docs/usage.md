# Usage guide

Detailed commands for everything beyond the quick start in the [README](../README.md). Commands assume the repository root as the working directory. `.env.example` documents settings; the application reads the process environment and does not automatically load `.env` files.

## Ingest your own report

If a public download host is unavailable, obtain the same report yourself and run the ingestion command below. Other editions have different page offsets and hashes; re-ingest the actual file rather than borrowing a page number from the example.

```bash
finintel ingest data/raw/microsoft-2023.pdf \
  --company Microsoft --year 2023 --currency USD \
  --source-url 'https://www.annualreports.com/HostedData/AnnualReportArchive/m/NASDAQ_MSFT_2023.pdf' \
  --output data/index/microsoft-2023.json

finintel ask 'What was Microsoft operating margin in 2023 compared with 2022?' \
  --corpus data/index/microsoft-2023.json
```

Currency is an explicit ingestion assumption. The parser preserves scale and marks unsupported per-share dimensions as unknown. Review new report formats before relying on their extracted values. Scans and broken font mappings use OCR when configured. Encrypted documents are rejected; uncertain OCR cells remain evidence without becoming numeric operands.

## OCR recovery and the expanded demo

The 0.2.0 parser checks raw embedded text before reading-order cleanup. Unreadable text and large page images with little embedded text trigger local OCR. Native readable pages keep their normal extraction path.

```bash
python scripts/download_ocr.py
export TESSDATA_PREFIX="$PWD/data/tessdata"
python scripts/bootstrap_demo.py --ocr-examples
FININTEL_CORPUS=data/index/demo-library.json finintel serve
```

This adds Walmart and Target alongside Microsoft. The pinned English model is approximately 4 MB, downloaded from Tesseract's official repository and checksum verified. The tested PyMuPDF wheel includes the OCR engine and accepts the explicit language-data directory; no external OCR service or API key is used. Other PyMuPDF builds must provide OCR support.

For an individual document:

```bash
finintel ingest data/raw/nyse_wmt-2023.pdf --company Walmart --year 2023 \
  --currency USD --ocr auto --tessdata "$TESSDATA_PREFIX" \
  --ocr-cache data/cache/ocr --output data/index/walmart-2023.json
```

OCR runs at 300 DPI. Candidate numeric table rows require agreement with a 400 DPI reading on row label, year columns, value, percent/currency markers, position, statement scope and scale. Disagreement or missing OCR dependencies causes refusal of those operands. Agreement is a consistency check, **not independent verification**: both readings use the same model and can share mistakes. Inspect the linked original page.

Evidence records include the extraction method, resolutions, engine version, trained-data hash and agreement status. Original PDF hash, physical page and row coordinates are retained. JSON page caches are keyed by source and OCR settings, checksum checked and atomically written. Defaults cap OCR at 100 pages and 40 million rendered pixels per pass. `--ocr off` explicitly skips unreadable pages. The cache contains report text and should be treated as document data.

The latest development retest returns **84/84** grounded answers and refuses all **16** negative cases on the original 100-case set. A first test on Target exposed a scale-header bug; after repair, its **9/9** supported cases and **3/3** negative cases pass. These corrected results are post-hoc; first failures are preserved. Details: `docs/ocr-validation.md`.

## Transformer retrieval and the recorded experiment

```bash
pip install -c requirements-tested.txt '.[ml]'
export HF_HOME="$PWD/data/models"
export TOKENIZERS_PARALLELISM=false
python scripts/download_models.py
python scripts/bootstrap_demo.py --finqa

finintel evaluate-retrieval data/raw/finqa-test.json \
  --output results/my-retrieval-run --count 100 --seed 1729 --ml
```

`configs/model-lock.json` pins the embedding and reranking model revisions. The corpus is indexed once per question for the within-excerpt benchmark; model startup and evidence indexing are excluded from its reported retrieval latency. Corpus content, sample IDs, configurations, predictions, grouped confidence intervals, and timings are saved.

| Retrieval | Recall@5 | Complete support@5 | MRR@5 | nDCG@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0.6808 | 0.5600 | 0.6198 | 0.5911 |
| Dense | 0.7475 | 0.6300 | 0.6887 | 0.6646 |
| Hybrid | 0.7533 | 0.6200 | 0.6720 | 0.6557 |
| Hybrid + reranker | 0.8292 | 0.6900 | 0.8005 | 0.7587 |

These are measured results from `results/finqa-retrieval-100`, not a general performance guarantee. Simple fusion improved recall slightly over dense retrieval but worsened some ranking measures. Reranking helped more on this sample. This experiment does not establish numerical accuracy or citation correctness.

To enable all retrieval choices in the demo:

```bash
export FININTEL_RETRIEVAL=hybrid_rerank
finintel serve
```

## End-to-end PDF evaluation

The frozen cases cover Apple, NVIDIA, Coca-Cola and Walmart, with 84 answerable questions (including four incorrect-premise recalculations) and 16 negative cases. Gold figures were transcribed from visually inspected source pages; they have not had independent expert review. The first run exposed low coverage, and subsequent fixes were measured on the same cases as development retests.

```bash
python scripts/bootstrap_pdf_eval.py
python scripts/download_ocr.py
export TESSDATA_PREFIX="$PWD/data/tessdata"
finintel evaluate-qa configs/pdf-qa-100-ocr-retest.json \
  --output results/my-pdf-retest
```

The latest OCR retest uses BM25; add `--ml` to run the other retrieval methods with the pinned models. The evaluator checks the runtime source hash against the manifest. The original `configs/pdf-qa-100.json` belongs to the archived pre-fix runtime in `results/pdf-qa-100/frozen-runtime.zip`; it intentionally does not run against changed code. The initial and later results are retained separately. Earlier manifests, including `pdf-qa-100-retest-final.json`, intentionally reject the changed runtime. Reproduce the additional Target cases using `configs/target-ocr-12-retest.json` after downloading the expanded demo reports. Read `docs/evaluation-protocol.md` before interpreting accuracy, coverage, citation scores or latency.

## PostgreSQL and Docker

The database stores immutable corpus snapshots and 384-dimensional pgvector embeddings. The JSON backend is an explicit lightweight alternative for the local demo. Set `FININTEL_STORAGE=postgres` to use database-backed loading and vector search.

```bash
docker compose up -d db
pip install -c requirements-tested.txt '.[postgres,ml]'
export DATABASE_URL='postgresql://finintel:local-development-only@localhost:5432/finintel'
finintel load-postgres data/index/microsoft-2023.json --ml
# Copy the fingerprint printed above:
export FININTEL_CORPUS_FINGERPRINT='<printed fingerprint>'
export FININTEL_STORAGE=postgres
export FININTEL_RETRIEVAL=hybrid_rerank
finintel serve
```

`docker compose up -d --build --wait api` runs the API with the JSON demo corpus in the mounted `data/` directory. Prepare that corpus first. The Compose defaults are for local development, bind published ports to loopback, and do not expose the application publicly. All 93 tests pass inside Docker, including OCR and PostgreSQL integration, plus HTTP checks with JSON and PostgreSQL storage. On macOS, bind-mounting a project stored in the Documents folder caused read errors during testing; see [deployment validation](docker-validation.md) for the scope, optional ML dependencies and the workaround.

## Host the demo

The Docker image includes a prebuilt index of Microsoft's 2023 report (see `deploy/`) and downloads the original PDF at build time, so a hosted copy answers questions with no extra setup. The live demo runs on Render's free plan: create a Web Service from this repository, choose Docker and the Free instance type, and leave the defaults. The server listens on the `PORT` variable that the host provides. Do not add an `OPENAI_API_KEY` to a public deployment; the built-in planner needs no key.

## Optional LLM planner

The LLM planner is optional and uses OpenAI's paid API. The default demo needs no key.

```bash
export OPENAI_API_KEY='<your key>'
export FININTEL_PLANNER=openai
export FININTEL_LLM_MODEL=gpt-6-luna
export FININTEL_LLM_EFFORT=xhigh
finintel serve
```

The adapter uses the Responses API and strict structured output, with one bounded request per question. It sends the question and retrieved evidence to the provider. It requests a program containing only supplied fact IDs and supported operations. The application then validates references, units, scope, and periods before executing Decimal arithmetic. It never executes generated Python or SQL. Schema and arithmetic checks cannot alone prove that an LLM interpreted the financial question correctly; a live semantic evaluation is still required.

## Controlled model comparison and fresh review packet

The comparison runner gives the same retrieved evidence and facts to a direct-answer model and a model that proposes a validated Python calculation program. It freezes inputs, excludes gold labels from prompts, records token usage even for unusable responses, checkpoints each request, and separates provider errors from successful abstentions. The direct baseline uses a JSON answer envelope and receives normalized facts; it is stronger than unrestricted prose RAG.

The 8-case pilot and 100-case development comparison are prepared in `results/rag-pilot-8-prepared` and `results/rag-100-prepared`. They require 16 and 200 requests respectively. **The live comparison has not been run yet; it requires a paid API key.** Start with the pilot after configuring the key privately and selecting an API model. Instructions: [controlled comparison](rag-comparison.md).

The separate [fresh review packet](independent-review.md) has 100 candidate questions across five new companies, checksum-pinned PDFs, blank gold labels and a review/export gate. All labels await independent review. These reports have not been ingested or queried by the engine. This is preparation for a new evaluation, not a new accuracy result.

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Loaded-corpus and model capabilities |
| `GET /documents` | Source metadata, evidence counts, extraction warnings |
| `POST /ask` | Question, optional document ID, and retrieval choice |
| `GET /evidence/{id}` | Original evidence record and extracted facts |
| `GET /documents/{id}/pdf` | Original PDF, checked against the ingestion hash |

Example request:

```json
{"question":"What was Microsoft operating margin in 2023 compared with 2022?","retrieval":"bm25"}
```

An answered response contains calculated results as decimal strings, server-formatted values, formulas, cited facts, PDF locations, retrieval results, a corpus fingerprint, and stage timings. An unsupported response contains an explicit status and explanation. HTTP errors handle invalid requests; an unavailable corpus returns HTTP 503.

## Verification

```bash
pytest -q
ruff check src tests scripts
ruff format --check src tests scripts

# Optional real database tests, using a disposable database:
export TEST_DATABASE_URL='postgresql://finintel:local-development-only@localhost:5432/finintel'
pytest -q -m integration
```

Normal tests require no paid API calls. Database tests skip unless explicitly configured. The CI workflow runs separate ordinary and pgvector integration jobs on every push.

## Code map

- `domain.py`: immutable data contracts and reference validation.
- `ingestion.py`, `numbers.py`: PDF text/tables, page references, and conservative numeric parsing.
- `datasets.py`: FinQA adapter that excludes answer labels from runtime input.
- `retrieval.py`: BM25, embedding search, reciprocal rank fusion, and cross-encoder reranking.
- `planning.py`, `provider.py`: local planner and optional structured LLM adapter.
- `calculator.py`, `service.py`: validation, Decimal calculations, answer assembly, and citations.
- `storage.py`, `sql/`: transactional snapshots and genuine pgvector cosine queries.
- `api.py`, `static/`: API routes and a small interface that displays the validated response.
- `evaluation.py`: retrieval metrics, unit-aware numeric comparison, abstention metrics, and grouped bootstrap intervals.

The first demo question is a development example, not held-out evidence of general financial QA performance. OCR recovery and container verification are complete within the documented scope. The next milestone is independent annotation of the reserved five-company set and a live controlled RAG comparison. All 93 tests pass inside Docker with OCR and PostgreSQL enabled; the two database tests and one real-OCR test skip when those dependencies are unconfigured.
