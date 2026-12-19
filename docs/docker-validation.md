# Docker deployment verification

Validation ran in Docker Desktop on the development Mac. The project image built and the Compose API and database started. Verification used a dedicated `finintel-validation` Compose project on loopback ports 8081 and 55433, separate from the running desktop demo at port 8000.

**93 tests passed inside the Linux container**, including actual Tesseract OCR and real PostgreSQL/pgvector integration. Ruff lint and formatting checks also passed. HTTP checks passed with both JSON and PostgreSQL storage: the Microsoft margin, four negative cases, original source hash and evidence endpoints, plus 35 Walmart/Target OCR cases, printed footer numbers and required report selection. The two backends loaded the same three-report corpus fingerprint.

The database was PostgreSQL 16.15 with pgvector 0.8.7 on Linux ARM64. Exact image identities, dependency versions, logs and HTTP results are saved under `results/verification`. These tests establish this local deployment path, not a production load test or a GitHub CI run.

## Start the default image

```bash
python scripts/bootstrap_demo.py
docker compose up -d --build --wait
```

The default image installs the application, PostgreSQL client support and the pinned English OCR language model. Transformer dependencies are optional because the default API uses BM25. The first build attempted the previous all-extras configuration and began downloading large GPU libraries; that build was stopped before completion and the default was reduced to the required dependencies.

To deliberately build the transformer variant, supply `--build-arg FININTEL_EXTRAS=ml,postgres` to `docker compose build api`, and provide the pinned model files. This optional image variant has **not** been validated, and upstream PyTorch dependencies can be large. Host transformer retrieval and the previous pgvector real-embedding experiment remain separately validated.

Compose now has an API readiness check and configurable host ports:

```bash
FININTEL_HTTP_PORT=8081 FININTEL_DB_PORT=55433 \
  docker compose up -d --wait
```

`FININTEL_CORPUS` is the corpus path *inside* the container, such as `/app/data/index/demo-library.json`. The three-report corpus can be built using `python scripts/bootstrap_demo.py --ocr-examples` after downloading OCR data. The host's `data` directory is mounted at `/app/data` by default.

## Enable PostgreSQL loading

Starting the database alone does not select the database storage backend. Load a corpus explicitly, then configure its printed fingerprint:

```bash
docker compose up -d --wait db
docker compose run --rm --no-deps api \
  finintel load-postgres /app/data/index/microsoft-2023.json
export FININTEL_STORAGE=postgres
export FININTEL_CORPUS_FINGERPRINT='<fingerprint printed above>'
docker compose up -d --wait api
```

BM25 works with PostgreSQL-loaded corpora without transformer dependencies. For dense database search, load the matching embeddings with the optional ML environment first. Model and corpus identities must match; a synthetic-vector SQL test is not a substitute for a real embedding experiment.

## macOS shared-folder limitation observed here

The initial bind mount of this Documents directory produced `OSError: [Errno 35] Resource deadlock avoided` for some files. Three container tests could not read their source files, and one original-PDF download returned HTTP 500. This was not treated as a successful deployment. The initial failure logs are retained.

Verification succeeded after copying the three demo reports and their indexes to a normal local temporary directory and setting `FININTEL_DATA_DIR` to that directory. Test code was copied into the test container rather than bind-mounted. This removes the shared-folder read failure without changing source report bytes or application calculations.

If the same error occurs, materialize/copy the `data` directory to a normal local directory outside the affected shared folder, preserving its `raw` and `index` structure, then set `FININTEL_DATA_DIR` to that absolute path. For example, if `/path/to/local-data` is the copy:

```bash
FININTEL_DATA_DIR=/path/to/local-data docker compose up -d --wait api
```

The error's underlying macOS/Docker cause has not been conclusively diagnosed; the validated result is the copied-directory deployment. Moving only the JSON index is insufficient because source-PDF links require the original report files as well. The disposable validation containers and database volume are removed after checks; the source files and saved results are retained.
