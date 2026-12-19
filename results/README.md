# Saved results

Outputs from the experiments described in the [implementation report](../docs/implementation-report.md). Runs are kept in order, including first attempts that failed, so each fix can be compared with what came before. Retests reuse the same questions, so they show repairs rather than performance on unseen reports.

| Folder | Contents |
| --- | --- |
| `finqa-retrieval-100` | Retrieval comparison on 100 FinQA questions: BM25, dense, hybrid and reranked |
| `pdf-qa-100` | First end-to-end run on 100 PDF questions (BM25: 13/84 correct), with its frozen code |
| `pdf-qa-100-retest` | Development retest after the first parser fixes (BM25: 46/84) |
| `pdf-qa-100-retest-final` | Further development retest (BM25: 63/84) |
| `pdf-qa-100-ocr-initial` | First run with OCR enabled (63/84) |
| `pdf-qa-100-ocr-before-units` | OCR run before a unit-handling fix |
| `pdf-qa-100-ocr-retest` | Latest retest: 84/84 correct with citations, 16/16 correct refusals |
| `target-ocr-12` | First test on a new report (Target), which exposed a scale-header bug |
| `target-ocr-12-retest` | Target after the fix: 9/9 answerable, 3/3 refusals |
| `ocr-validation` | OCR gold comparison and frozen runtime archives |
| `rag-pilot-8-prepared`, `rag-100-prepared` | Frozen inputs for the LLM comparison, not yet run |
| `*-initial` | Earlier versions of the prepared comparison inputs, kept for reference |
| `rag-comparison-freeze*` | Source archives frozen for the comparison |
| `annotation-draft` | Source observations from drafting the fresh-review labels |
| `demo` | Interface screenshots and sample answers |
| `figures` | Charts used in the implementation report |
| `verification` | Test, lint, Docker and API check logs |

The extracted report text (`corpora/`) is kept only for the two latest runs, `pdf-qa-100-ocr-retest` and `target-ocr-12-retest`, which `scripts/final_validation.py` and the comparison commands use. Older runs keep their predictions and summaries. Their extracted text was removed to save space and can be recreated from the original PDFs with `finintel evaluate-qa`.
