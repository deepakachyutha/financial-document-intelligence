# Verification environment

- Build 0.2.0, Python 3.11.5 in an isolated workspace virtual environment; no paid runtime LLM calls.
- Actual OCR: PyMuPDF 1.28.2 integrated Tesseract with pinned English tessdata_fast revision/checksum from `configs/ocr-lock.json`. No system-wide Tesseract installation was needed for this wheel.
- 77 tests passed with actual OCR and real PostgreSQL enabled. Unconfigured database/OCR integration tests intentionally skip elsewhere.
- Actual database: PostgreSQL 15.15 with pgvector 0.8.7. The isolated cluster lives under the workspace and was stopped after verification; existing user databases were not used.
- In the earlier build, pgvector's control file, extension SQL and shared library were added to the existing Homebrew PostgreSQL 15 software installation after confirming they were absent.
- The installed package matches the runtime fingerprint in `configs/pdf-qa-100-ocr-retest.json` and `configs/target-ocr-12-retest.json`.
- The current JSON/BM25/deterministic demo binds only to 127.0.0.1:8000 and includes Microsoft, Walmart and Target.
- HTTP smoke checks covered 35 OCR development cases, source PDF hashes, extraction traces, printed footers and required document selection. The separate Microsoft check includes 50 sequential localhost requests.
- The actual Walmart OCR corpus also passed a complete PostgreSQL JSONB round trip, including all 218 agreeing table rows.
- The 17-page report was rendered and visually inspected. No text blocks extended beyond page boundaries. The final OCR interface screenshot is in `results/demo/ocr-interface.png`.
- At the OCR delivery, Docker/Compose and GitHub CI were unexecuted. The section below supersedes the Docker status; hosted CI remains unexecuted.
- Earlier logs remain historical. Files with `ocr` in their names record the OCR stage. Query latency excludes OCR/ingestion; final ingestion retests reused the OCR cache.

## Controlled-comparison and Docker update

- Inference code still has SHA-256 `8dcc49b7a5f09f91efcbeb88a29a6c63606db3d4b94d216be9918af8c4080d72`; prior final OCR manifests remain usable.
- 93 tests passed in Docker on Linux ARM64, including actual OCR and two pgvector integration tests. Ruff lint and formatting passed for 39 source/test/script files. See `docker-tests-final.log` (the earlier 92-test log is retained).
- Docker Desktop 29.7.2; container Python 3.11.17; PostgreSQL 16.15 and extension pgvector 0.8.7. Image IDs and exact dependency versions are recorded separately.
- JSON and PostgreSQL modes passed the Microsoft HTTP checks and all 35 OCR HTTP cases each. Both used corpus fingerprint `da5e9feb397ac2b02e2e17dacf45fb3c2f9c5ae8ababf803ccc307cb3e690c1f`.
- Initial Documents-folder bind mounts failed on some file reads. A copied local data directory and copied test source resolved verification; the original failed mount is not claimed to work.
- Default Docker dependencies now exclude optional transformer/GPU packages. The optional ML image was not validated.
- 8-case and 100-case paired model inputs are prepared for 16 and 200 requests. No live model calls were made. Missing-key preflight stopped before creating a run directory.
- The separate five-company, 100-question packet has all labels pending independent review. No engine ingestion or inference ran on the fresh reports.
- The disposable Docker validation project and volume are removed after verification; local source files, results and normal port-8000 demo remain.

- Final report: 19 pages, all pages visually reviewed and character bounds checked. The updated wheel and new entrypoint were built/verified in Docker; host source installation stalled during filesystem reads and was interrupted.
