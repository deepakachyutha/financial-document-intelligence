# Fresh five-company annotation packet

`configs/fresh-review-100.json` reserves **100 candidate questions across PepsiCo, Costco, Home Depot, Intel and Adobe**, 20 per company, using each selected 2023 annual report. All five PDFs have verified downloads, byte hashes and page counts. They were not ingested or queried by this engine during preparation. Some source contents were visible while locating the public download links; this is not a blind third-party data collection process.

**All 100 questions await annotation and independent review.** The packet is not a completed benchmark and has no measured accuracy. The answerability fields are null and the expected values/facts are empty deliberately. Do not populate them with the engine's predictions and then claim independent evaluation.

## Reviewer workflow

1. Download the exact files with `python scripts/bootstrap_pdf_eval.py --manifest configs/fresh-review-100.json`. Hash mismatches must be resolved by explicitly versioning the source selection, not by copying page numbers from another edition.
2. An annotator opens the original statement pages, records the exact row label, fiscal year, physical PDF page, scale, currency and amount, then calculates expected outputs independently. Record reported annual totals; do not silently normalize 52/53-week years.
3. Resolve accounting definitions before approving the case. Revenue includes membership/other income when the chosen total does. Net income uses consolidated income before attribution to noncontrolling interests. If a report cannot support the stated concept, flag that ambiguity and document any question revision before inference.
4. A different reviewer checks the PDF, all input labels and all calculations without looking at model predictions. Record both names, the review date, explanatory notes and `review.status = "approved"`. These fields are self-reported audit metadata; the tool cannot authenticate identities or professional expertise.
5. For a missing-evidence case, list the physical pages to remove and check that no alternative evidence supplies the complete operands. For wrong-company, missing-period and unavailable-year questions, verify the negative label rather than accepting the template category as proof.
6. Run the review checker, then export a new frozen manifest. The exporter requires complete labels, distinct annotator/reviewer names, valid page bounds, finite quantities, monetary currencies, correct missing-page interventions, matching source bytes and the reserved inference runtime.

```bash
finintel-experiment review-check configs/fresh-review-100.json
finintel-experiment review-export configs/fresh-review-100.json \
  --output configs/fresh-reviewed-100.json
```

The first command reports pending work without approving it. The second currently refuses to export because review is incomplete. Do not change those fields merely to bypass the gate. Keep the original pending packet and record meaningful annotation revisions under versioned copies. Export preserves a hash of the reviewed packet and rewrites source paths correctly for the destination.

## Case design and intended limits

Per company, the candidates include six direct figures for 2022/2023, four margins, one revenue-growth question, two margin comparisons, two earlier-year figures, one false-premise recalculation and four negative/intervention cases. These are 20 related questions, not 20 independent report families. Candidate answerability is intentionally unassigned until review. A company with a loss, unusual row title or mixed attribution can require special adjudication.

This set expands report families but retains a narrow template-based scope. It does not establish broad analyst-question understanding, robust OCR under arbitrary scanning damage, or statistical independence across all questions. Treat the five report groups as the sampling units for uncertainty, retain first-run failures, and move the set into development data if fixes are tuned against it.

The reserved inference fingerprint is recorded in the packet. The complete experiment code has a separate fingerprint because scoring and prompts also affect conclusions. When labels are approved, run the frozen system once, save every result, and audit errors before making new changes. Subsequent improvements need a separately identified retest and eventually another untouched final sample.

The raw issuer PDFs are excluded from the portable project archive. Their exact source links and checksums remain in the packet; the download command recreates them. `results/verification/fresh-review-status.json` records the actual pending status at this delivery.

## 16 October annotation draft

The original packet above remains unchanged. `configs/fresh-review-100-draft.json` now contains 100 assistant-drafted labels (80 answerable candidates, 20 negative/intervention candidates), derived from visually inspected statement pages without engine predictions. `docs/annotation-review-sheet.md` records figures, accounting decisions and review steps. All independent approvals remain pending. Missing-evidence interventions are explicitly revised to remove all pages; this tests complete evidence withdrawal. Use the draft for genuine independent review before export; no fresh engine inference has been run.
