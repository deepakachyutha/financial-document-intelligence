# Final validation status - 16 October 2026

**Offline engineering verification passed. Full research sign-off remains pending a private API credential and genuine independent review of the fresh labels.** The inference runtime and prepared comparison code are unchanged from the reserved build. Documentation, a standalone teaching example and a verification script were added outside the inference modules.

| Check | Actual result | Evidence |
| --- | --- | --- |
| Tests with real OCR and PostgreSQL | 93 passed, no skips; one Starlette/httpx deprecation warning | `results/verification/final-validation-2026-10-16-retry.log` |
| Core/source/script lint and format | Passed, 40 Python files formatted | Same log |
| Arithmetic comparison to independent Fraction implementation | 600/600 comparisons passed over 200 seeded pairs | `results/verification/final-validation-2026-10-16.json` |
| Historical PDF answering replay | 100/100 original and 12/12 Target cases passed | Same JSON; every case retained |
| Prepared comparison integrity | 8-case and 100-case files/code verified | Same JSON |
| Fresh draft labels | 100 structurally valid; 80 answerable; all 100 await independent review | `results/verification/fresh-draft-validation.json` |
| Teaching example | Supported, missing-evidence and mismatched-period assertions passed | `results/verification/minimal-engine-output.json` |
| Live model comparison | Not run; model selected as gpt-6-luna, no API credential available | `configs/live-pilot-selection.json` |
| Fresh five-report inference | Not run; review gate deliberately remains closed | Draft review validation and reservation |

The replay reuses stored extraction corpora, checks the exact original PDF bytes and frozen runtime, then executes answering again. It is a regression check on development data, not a new 112-question held-out benchmark or a full re-extraction of all reports. The Fraction oracle covers ratio percent, percent change and subtraction; it does not exhaustively prove the entire interpreter. The test suite separately exercises actual OCR. Prior full JSON/PostgreSQL HTTP verification remains recorded in `docs/docker-validation.md`; it was not repeated as a new load test here.

The first container harness attempt installed tools into the unprivileged user's local path and failed to locate the `ruff` command. Invoking the installed tools through `python -m` resolved it. A separate new-file harness initially lacked an output directory; the retry created that directory and passed. Initial and successful logs are retained. Neither initial failure is counted as a passing validation run.

## Fresh labels ready for review

`configs/fresh-review-100-draft.json` and `docs/annotation-review-sheet.md` now supply draft figures and formulas for all five reports. Original PDF pages were visually inspected and amounts transcribed without using engine predictions. The original blank reservation remains unchanged. Source hashes and accounting decisions are recorded in `results/annotation-draft/source-observations.json`.

All labels still say pending. A different reviewer must verify the originals and calculations and record a real approval. The draft's missing-evidence cases explicitly remove every physical page; these test total evidence withdrawal, not difficult partial-evidence ambiguity. No inference runtime changes were made based on these source observations, and no engine predictions on these reports were generated.

## Finish the remaining two gates

Configure `OPENAI_API_KEY` privately in the actual shell/runtime, then use the selected model with the prepared pilot:

```bash
export FININTEL_LLM_MODEL=gpt-6-luna
export FININTEL_LLM_EFFORT=xhigh
finintel-experiment run results/rag-pilot-8-prepared \
  --output results/rag-pilot-luna-live --max-requests 16
```

Inspect the saved predictions, failures and usage before deciding on the 200-request development comparison. The CLI does not automatically read `.env` or `configs/live-pilot-selection.json`; the latter records the selected protocol without storing credentials.

Have an independent reviewer check and approve a versioned draft packet, then export it with `review-export`. Do not set approval fields merely to bypass the gate. Run the frozen engine once on the exported manifest, retain first failures, and identify any later fixes as development retests. Only then can the new held-out result be reported, with its five-report/template limitations.

## Reproduce offline checks

With project dependencies, original evaluation PDFs and saved corpora available:

```bash
python -m pytest -q
python -m ruff check src tests scripts
python -m ruff format --check src tests scripts
python examples/minimal_engine.py
python scripts/final_validation.py \
  --output results/verification/my-replay.json
```

Configure OCR trained data and `TEST_DATABASE_URL` for integration coverage; otherwise tests may skip those paths. Use a disposable database. The saved log is the authoritative record of the fully configured Docker run. The temporary validation containers and their database volume are cleaned up after artifact checks.
