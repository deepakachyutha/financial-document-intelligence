# OCR recovery: implementation and validation

Build 0.2.0, 15 October 2026. This stage addresses the extraction failure observed on Walmart, adds a new-report check on Target, and preserves the first failures alongside the corrected development retests.

## What changed

The parser now checks **raw** embedded text before reading-order cleanup. Control characters, replacement characters, private-use characters and very little text trigger OCR. A dominant page image with a small readable header also triggers recovery. Checking the sorted text was insufficient: PyMuPDF's reconstruction removed the control characters, making a broken font mapping pass the first detector. That failed integration run is retained.

The native path still handles readable text and grid/aligned tables. Unreadable pages use a full-page English OCR reading at 300 DPI, with words and bounding boxes mapped to the original page. Candidate aligned rows receive a second reading at 400 DPI. Only matching row labels, year headers, values, currency/percent markers, positions, statement scopes and scales become calculation facts. Unmatched rows remain available as unverified evidence. The service also refuses unverified OCR operands, protecting against a malformed externally constructed corpus.

Both readings use the same Tesseract language model. They can make the same mistake. This is a consistency gate, not independent verification or calibrated confidence. No ambiguous digit, decimal separator or currency symbol is automatically corrected to make an expected answer fit.

The original PDF checksum, physical page and row bounding box stay attached to evidence. The new extraction record carries method, engine version, English trained-data checksum, DPI values and agreement status. Printed-page numbers come from observed footer text; PDF navigation labels can disagree with printed numbers. Walmart is physical page 56 and printed page 54. Target is physical page 46 and printed page 40.

## Reproducibility and resource limits

`configs/ocr-lock.json` pins the English model revision and SHA-256. `scripts/download_ocr.py` verifies its bytes. The tested PyMuPDF 1.28.2 wheel supplies integrated OCR when given this language-data directory. No document is sent to an OCR service. The model is an upstream Apache-2.0 work; raw PDFs and model weights are excluded from the portable project archive.

Raw OCR measurements are cached as JSON keyed by original source, page, resolution, model hash, engine version and settings. Content checksums detect accidental corruption; writes use atomic replacement. The cache is local document data, not an authenticated store against a malicious local writer. It contains no gold labels. OCR defaults to at most 100 pages per document and 40 million pixels per rendered pass, within the existing 50 MB / 500-page input limits. Missing language data, failed recognition and resource limits produce explicit warnings and withhold affected operands.

```bash
python scripts/download_ocr.py
export TESSDATA_PREFIX="$PWD/data/tessdata"
python scripts/bootstrap_demo.py --ocr-examples
FININTEL_CORPUS=data/index/demo-library.json finintel serve
```

To reproduce final BM25 development checks:

```bash
python scripts/bootstrap_pdf_eval.py
finintel evaluate-qa configs/pdf-qa-100-ocr-retest.json --output results/reproduced-ocr
finintel evaluate-qa configs/target-ocr-12-retest.json --output results/reproduced-target
```

The expanded demo download prepares Target. Runtime fingerprints deliberately reject an older manifest against changed inference code. `results/ocr-validation/final-runtime.zip` preserves the current runtime. The first Target run has its own archived runtime. Caches need not be distributed: they are optional and are regenerated from the pinned original PDFs.

## What the experiments found

| Run | Grounded supported answers | Negative cases refused | Meaning |
| --- | ---: | ---: | --- |
| Pre-OCR original-set retest | 63 / 84 | 16 / 16 | Walmart unavailable |
| First OCR integration | 63 / 84 | 16 / 16 | Sorted text hid the encoding failure |
| Corrected original-set OCR retest | 84 / 84 | 16 / 16 | All 21 Walmart cases recovered |
| First Target check | 0 / 9 | 3 / 3 | Unsupported scale-header wording |
| Corrected Target retest | 9 / 9 | 3 / 3 | Standalone scale-header parsing repaired |

Target's first run read the digits correctly but interpreted `(millions, except per share data)` as scale one. Six monetary answers were wrong by one million. Three ratios were numerically correct because the scale cancels, but their cited operands still failed validation. This is an example of why accurate arithmetic and plausible percentages do not establish a grounded financial answer.

The unit parser now accepts explicit standalone or parenthesized scale headings. Tests distinguish those headings from prose such as “millions of customers.” The new report was selected after the initial OCR design; a quality-gate correction derived from Walmart preceded Target inference. After observing and repairing Target's unit failure, it is development data. Its corrected score is **not an independent held-out success**.

Gold labels were visually transcribed by the coding agent before Target inference. They have not been independently reviewed by an accounting expert. The original set has four report groups and Target adds one; template variants are strongly correlated. Perfect corrected scores on these cases are not a general reliability estimate. Query latency excludes OCR, ingestion and indexing; the final ingestion timing records used warm OCR caches.

## Code and verification

- `src/finintel/ocr.py`: quality checks, bounded OCR, versioned model identity and cache handling.
- `src/finintel/ingestion.py`: routing, table geometry, row agreement, numeric admission and source provenance.
- `src/finintel/numbers.py`: explicit unit-scale normalization.
- `src/finintel/domain.py`: structured extraction trace.
- `src/finintel/service.py`: refusal of unverified OCR operands and explicit answer limitations.
- `tests/test_ocr.py`: actual image-only OCR, watermark handling, unavailable dependencies, disagreements, cache invalidation, corruption and resource bounds.
- `scripts/verify_ocr_demo.py`: actual HTTP answers, original-PDF hashes, printed footer numbers and report-selection behavior.

The final suite includes real OCR and PostgreSQL integration checks. GitHub CI is configured to download the pinned language data, but has not been run on GitHub. Docker now installs the same pinned data outside the mounted report directory; Docker build/runtime verification remains outstanding.

The next research gate remains a larger, independently reviewed fresh set, plus a controlled ordinary-RAG versus structured-LLM-and-calculator comparison. A locally configured API key is needed for live LLM experiments. Additional OCR work should test degraded scans, rotations, mixed currencies/scales, table continuations and independent recognition engines.

References: [PyMuPDF OCR](https://pymupdf.readthedocs.io/en/latest/recipes-ocr.html), [Tesseract language models](https://github.com/tesseract-ocr/tessdata_fast), [Target 2023 annual report](https://corporate.target.com/getmedia/eba4c76f-a33f-4f4c-9dce-683e907ac4e1/2023-Annual-Report-Target-Corporation.pdf).
