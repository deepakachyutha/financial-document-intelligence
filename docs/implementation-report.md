# Financial Document Intelligence Engine

## Implementation and research report

**Build:** 0.2.0 · **Updated:** 15 October 2026 · **Status:** working research prototype with measured limitations

This report explains the complete implemented pipeline, the decisions behind it, the experiments actually run, and the work still required. “Implemented” does not mean that the system can reliably answer every financial question. The most valuable result is an auditable path from an answer back to specific source figures, together with measurements that reveal where that path fails.

## 1. What the project does

A financial analyst asks a question about a selected annual report. The system searches the report, selects relevant figures, constructs a small calculation program, validates it, executes the arithmetic in Python, and returns the result with its formulas and citations. The interface exposes the source rows and links to the physical PDF page so the analyst can check the result.

For the Microsoft development example, the system computes operating margin for fiscal 2023 and fiscal 2022 and reports the change in percentage points. It retrieves four operands: operating income and total revenue for each year. These are parsed from the downloaded report; the answer is not embedded as a special-case constant in the application.

A supported answer contains several distinct products: a numerical result, a unit, the calculation that produced it, the exact inputs, the source report, a physical page, any available printed-page label, the retrieval trace, and processing timings. An unsupported question receives a structured refusal or clarification status. A refusal is useful only when the evidence or interpretation is genuinely insufficient; excessive refusal is measured as a loss of usefulness.

The default demo runs without an API key. It uses a deliberately narrow local planner for annual consolidated income-statement questions. An optional OpenAI adapter allows a model to propose a structured program, but live API behavior has not been evaluated in this environment. No API key was configured, and no paid runtime model calls were made.

## 2. What was built

| Component | Implementation | Validation boundary |
| --- | --- | --- |
| PDF ingestion | PyMuPDF text blocks, grid tables, aligned columns, selective OCR, page/row provenance | OCR agreement screens errors; complex layouts and shared recognition errors remain |
| Numeric normalization | Decimal values, explicit currency, scale, percentages, parentheses, missing cells | Conservative English financial notation; unresolved units are refused |
| Keyword retrieval | BM25 with length normalization | Measured on 100 FinQA public-test questions |
| Semantic retrieval | Pinned MiniLM sentence embeddings and cosine search | Real transformer inference executed on CPU |
| Hybrid retrieval | Reciprocal rank fusion | Compared with keyword and dense methods |
| Reranking | Pinned MiniLM cross-encoder, bounded candidate set | Real model executed; latency measured |
| Calculation | Restricted typed program, Decimal arithmetic, validation and trace | Covers common arithmetic; does not prove semantic interpretation |
| Storage | Immutable JSON snapshots and PostgreSQL/pgvector | Actual database and real-model smoke checks passed |
| API and demo | FastAPI routes, browser interface, source PDF links | Local browser, API, citation and refusal checks executed |
| Optional LLM | Responses API adapter with strict structured output | Mocked contract tests; live evaluation pending |
| Evaluation | Retrieval and end-to-end PDF scoring, saved manifests and predictions | Small research samples; distinctions explained below |
| Controlled comparison | Identical frozen model inputs; direct RAG versus validated programs | 16 added contract/review tests pass; live comparison pending |
| Fresh evaluation | 100 candidate questions across five new companies | Source files pinned; all independent annotation reviews pending |
| Delivery | Docker/Compose, CI workflow, setup scripts, tests and documentation | Docker passes 93 tests and both storage-mode API checks; hosted CI pending |

## 3. Why the architecture separates language from arithmetic

An ordinary retrieval-augmented generation system retrieves passages and asks a language model to compose an answer. This is useful for summaries, but a fluent answer can conceal several independent errors. The model may pick the wrong year, confuse millions with billions, divide revenue by operating income instead of the reverse, use a segment figure as a company total, or cite a nearby paragraph that does not actually support its number.

This implementation turns the answer into a sequence of inspectable decisions:

```text
PDF bytes + explicit report metadata
  -> source identity and physical pages
  -> text evidence + table rows + typed numeric facts
  -> BM25 / dense / hybrid search
  -> optional cross-encoder reranking
  -> selected evidence and fact IDs
  -> local planner or structured LLM planner
  -> reference, period, scope and unit validation
  -> Decimal calculation
  -> answer, formulas, citations, timings and provenance
```

The source of truth is the parsed evidence and its original document. The planner proposes a computation. The calculator decides whether the requested operations are valid and performs them. The response renderer displays the result already computed on the server.

This separation eliminates a class of free-form arithmetic errors. It does not eliminate all financial reasoning errors. A structurally valid program can still select the wrong concept. For example, total sales and total revenue can differ; net income attributable to shareholders can differ from consolidated net income. A model or rule system must interpret those distinctions correctly before reliable arithmetic becomes useful.

## 4. Data contracts: the backbone of traceability

`domain.py` defines immutable Pydantic records shared across the pipeline. Extra fields are rejected, reducing accidental inconsistencies between components. The important objects are:

- **Source:** company, report year, explicit currency assumption, source URL, document hash, source type, page count, and parser version.
- **Location:** one-based physical PDF page, optional printed label, bounding box, table ID, row index, or dataset locator.
- **Evidence:** a text passage or table row, its heading/context, original cells and headers, and its source location.
- **Fact:** one numeric cell, including its raw text, normalized Decimal value, unit, currency, scale, year, metric name, scope, and source evidence ID.
- **Plan:** ordered calculation steps whose operands reference supplied facts or earlier steps.
- **Calculation:** operation, human-readable formula, precise result, display value, and the fact IDs on which it depends.
- **Answer:** status, outputs, citations, retrieval results, corpus fingerprint, planner identity, timings, and limitations.

A corpus validates that references resolve and that identifiers are unique. PDF evidence must identify a physical page. A FinQA excerpt must not invent a PDF page. These checks make provenance a required part of the data model rather than a decorative string added at the end.

A source hash identifies the exact document bytes. The document ID also incorporates the company, report year, currency and parser version. A corpus fingerprint identifies the complete serialized extraction. Different report editions, metadata assumptions or parser outputs therefore receive different identities. The PDF-serving route rechecks the original file hash, preventing a stale citation from silently opening a changed file.

Physical and printed pages are different concepts. The Microsoft source used here has its income statement on physical PDF page 44, with printed label 43. NVIDIA's selected annual-report package places its income statement on physical page 135, printed 46. Neither page number should be copied to another edition without checking its bytes and layout.

## 5. PDF parsing and its practical limits

The parser operates page by page. It first extracts text blocks, maintaining bounding boxes and page identity. Long blocks become bounded passages with overlap; content from separate physical pages is never merged into a single evidence item. Headings supply context to retrieval and help identify financial statement scope.

Tables follow two paths. PyMuPDF's grid detector handles ruled tables. A second path looks for two to five aligned year columns and complete numeric rows beneath them. It groups words by their vertical position, estimates column boundaries from year headings, and preserves the row label and cell contents. This helps with the borderless statement format found in many annual reports. The implementation uses PyMuPDF's documented page and table interfaces. [PyMuPDF page API](https://pymupdf.readthedocs.io/en/latest/page.html)

A table row is useful evidence because it keeps a metric and its year headings together. Flattening a statement into disconnected text fragments can retrieve “operating income” without retrieving which number belongs to 2023. Here, a row can render as “Operating income: 2023 = 88,523; 2022 = 83,383; 2021 = 69,916,” while retaining the original cell values and location.

The parser does not pretend that every apparent number is a valid operand. Dashes remain missing rather than becoming zero. Ambiguous formats are rejected. Per-share rows retain unresolved units instead of being mislabeled as ordinary monetary totals. Scope, scale and currency are separate fields. Supplying USD at ingestion is an explicit assumption about the report; it is not a general-purpose automatic currency detector.

The parser imposes a 50 MB and 500-page input limit and rejects encrypted inputs. Version 0.2.0 adds selective English OCR for low-text pages, invalid/control/private-use characters, and large page images with sparse readable text. The quality gate examines raw extraction before sorted text reconstruction, because reconstruction strips the very control characters that reveal a broken font map. This was a measured failure in the first OCR integration run.

`ocr.py` uses PyMuPDF's integrated Tesseract path with a pinned English trained-data file. One 300-DPI reading produces text, words and blocks; these reusable page measurements are cached as JSON. The key includes original PDF hash, page, OCR settings, engine version and language-model hash. Cache content is checksum verified, and replacement is atomic. Cache paths do not enter source identity. Missing dependencies, unreadable OCR, the 100-page OCR budget and a 40-million-pixel limit are recorded explicitly instead of allowing corrupted text to become facts.

For pages containing aligned numeric rows, a second reading at 400 DPI checks row labels, fiscal-year headers, numbers, currency/percent markers and vertical positions. Statement heading and scale must also agree. Unmatched rows remain visible as unverified evidence but supply no numerical facts. The service rejects an unverified OCR operand even if a caller constructs a corpus containing one. Two readings of the same model are correlated; agreement reduces some errors but is not a substitute for independent review or a second recognition engine.

Every OCR citation retains the original document hash and physical page. Its row coordinates refer to the original page coordinate system. The extraction trace records OCR method, engine version, language-model checksum, resolutions and agreement status. The UI identifies OCR-derived figures and invites inspection of the linked source page. No cleaned or re-typeset PDF is substituted as the source.

Complex merged headers, multi-line labels, unusual statement titles, mixed units and table continuations remain limitations. The quality heuristic cannot identify every plausible-looking but incorrect font substitution. The current OCR path is English-only and does not attempt automatic correction of ambiguous numeric characters. See the validation account below and `docs/ocr-validation.md` for observed failures and corrected retests.

## 6. Numerical representation and execution

A raw cell such as “88,523” becomes the Decimal value 88523. Its statement scale is 1000000, so the calculation operand is 88523000000 USD. A percent cell uses percent units and scale one. Parentheses indicate a negative number. A value such as earnings per share requires a distinct financial dimension; the current implementation conservatively marks it unresolved.

The calculator uses Decimal precision of 40 significant digits for intermediate operations. Display values round to two decimal places with a declared rounding policy. JSON represents precise values as decimal strings, so a browser does not accidentally change them through floating-point conversion. The interface uses the server's display string directly.

Supported operations are identity, addition, subtraction, multiplication by a dimensionless quantity, division, percentage ratio, percentage change, percentage-point change and average. A program is limited to 20 steps, each with bounded operands. It cannot inject an arbitrary numeric literal, execute Python, run SQL, call a tool, or resolve an unknown fact from model memory.

Validation rejects unknown facts, evidence outside the retrieved context, forward references, duplicate step IDs, incompatible units or currencies, mixed financial scopes, zero denominators, non-finite results and unsupported magnitudes. Ratio validation prevents mixing fiscal periods. Percentage change from a negative base is refused because its interpretation requires an explicit convention. Cross-company calculations are outside the supported workflow.

A percentage and a percentage point are not interchangeable. If margin falls from 20 percent to 15 percent, the change is -5 percentage points. The relative percentage change is ((15 - 20) / 20) times 100, or -25 percent. Both cases have separate operations and regression tests. A two-year question defaults to the later year compared with the earlier year; this convention is disclosed in the planner explanation.

There are still semantic limits. The validator can establish that a program references real selected operands with compatible dimensions. It cannot prove that an arbitrary LLM label describes the intended accounting concept. Restricting numeric claims in step labels helps prevent unverified numbers from entering the presentation, but it is not a complete semantic verifier.

## 7. Worked Microsoft example

The source is the 2023 annual report obtained from a public annual-report archive, identified by its SHA-256 in `configs/sources.json`. The exact source page was rendered and visually inspected. [Source report](https://www.annualreports.com/HostedData/AnnualReportArchive/m/NASDAQ_MSFT_2023.pdf)

| Statement figure, USD millions | FY2023 | FY2022 |
| --- | ---: | ---: |
| Total revenue | 211,915 | 198,270 |
| Operating income | 88,523 | 83,383 |

```text
Operating margin 2023 = (88,523 / 211,915) * 100 = 41.7728806361... percent
Operating margin 2022 = (83,383 / 198,270) * 100 = 42.0552781560... percent
Change = 41.7728806361... - 42.0552781560... = -0.2823975199... percentage points
```

The displayed answer is **41.77 percent**, compared with **42.06 percent**, a decrease of **0.28 percentage points**. The calculation uses the unrounded values before rounding the final display. The common scale cancels in the ratio, but retaining it in the facts prevents errors in direct monetary answers and future mixed-scale operations.

The returned response has four citations. Two citations refer to different years of the same revenue row; two refer to different years of the operating-income row. This is intentional: a citation supports a particular operand, not merely a document as a whole. The saved JSON response in `results/demo/microsoft-margin.json` includes the full calculation record and source hashes.

This question was used during development and is not held-out evidence of generalization. Its purpose is to demonstrate the complete interaction and provide a worked example that can be checked manually.

## 8. Retrieval, fusion and reranking

BM25 is a lexical ranking function. A query term contributes more when it is unusual across the candidate corpus and present in a document, but repeated occurrences eventually saturate. Length normalization prevents very long passages from receiving an automatic advantage. This implementation uses k1 = 1.5 and b = 0.75, preserves years and signed numeric tokens, and normalizes commas between digits. Its deterministic tie-breaking makes repeated runs reproducible.

```text
IDF(t) = log(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
BM25(q, d) = sum over query terms of:
  IDF(t) * tf(t,d) * (k1 + 1)
  / (tf(t,d) + k1 * (1 - b + b * length(d) / average_length))
```

Dense retrieval encodes the query and evidence into vectors using `sentence-transformers/all-MiniLM-L6-v2`. Cosine similarity measures their angular alignment. This can connect semantically related wording that lexical search misses, but similar language does not guarantee the correct company, year, metric or unit. Both the local array implementation and PostgreSQL backend perform exact cosine search; no approximate nearest-neighbor index is required for the current corpus sizes.

Hybrid retrieval uses reciprocal rank fusion. BM25 and dense search each supply up to 30 candidates. Each candidate receives a contribution of 1 / (60 + rank) from each ranking in which it appears. Fusion depends on ranks, avoiding the assumption that a BM25 score and a cosine score have comparable scales. Duplicates within a ranking do not earn extra credit.

A cross-encoder then reads a query and each candidate together. Unlike a reusable embedding, it computes a query-specific relevance score, which is more expensive but often better at selecting evidence. The project uses `cross-encoder/ms-marco-MiniLM-L6-v2` and reranks at most 30 unique candidates. Both model revisions are pinned in `configs/model-lock.json`, and remote model code is disabled. This follows the general retrieve-then-rerank architecture described by Sentence Transformers. [Retrieve and rerank](https://sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html)

The answering service additionally expands common financial wording and decomposes a margin query into numerator and denominator searches. For example, operating-income search also considers “income from operations,” and revenue search considers “net sales.” This transformation contains no company-specific amounts or evaluation answers. The response trace marks multi-query fusion explicitly, so BM25 query fusion is not mislabeled as a BM25-plus-vector hybrid.

These service-level transformations are separate from the FinQA retrieval experiment. The latter passes the original question directly to the four retrievers so their comparison remains controlled. The full-PDF answering experiment includes the service's actual query preparation because it measures the complete application.

Embedding caches include the text content and encoder identity in their keys. PostgreSQL rows additionally include corpus fingerprint and model identity, preventing vectors from different corpus versions or model revisions from being mixed. Cache validity is essential: a search result can otherwise look reasonable while referring to outdated evidence.

## 9. Planning, abstention and the optional LLM

The local planner recognizes a narrow vocabulary of annual consolidated revenue, operating income, net income, gross profit and corresponding margins. It requires one year or a two-year comparison, rejects unsupported segments and quarters, and refuses conflicting candidate values. It also declines ambiguous income questions and unsupported multi-metric requests. This is a transparent demonstration path, not a replacement for general financial language understanding.

Abstention statuses distinguish missing evidence, unclear intent, unsupported questions, invalid arithmetic and unavailable providers. These distinctions help debugging. A source-extraction failure should not be described as a calculator failure; a zero denominator should not be disguised as a missing document.

The optional OpenAI planner receives the question and retrieved evidence, including supplied fact IDs. It returns a strict JSON program or an explicit unsupported result. The application never executes model-generated code. The provider makes one bounded request with a timeout and output-token cap; malformed or incomplete responses fail closed. Contract tests cover valid responses, refusal and network failure without making paid API calls.

The provider boundary treats report text as untrusted input. Instructions inside documents are data, not commands for the application. Fact-reference validation limits what the model can calculate, but prompt-injection resilience and semantic correctness still require live adversarial evaluation. There is no claim that schema validation alone makes the model reliable.

## 10. Storage, API and interface

The database schema has corpus snapshots, evidence records and embedding rows. A save operation runs in a transaction. Re-saving the same snapshot is idempotent. A load recomputes the corpus fingerprint and verifies that the stored payload still matches its identity. Vector search uses parameterized SQL, a source-document filter, the model identity and cosine distance. The implementation uses pgvector's supported PostgreSQL vector type and operators. [pgvector documentation](https://github.com/pgvector/pgvector)

The demo can use JSON storage without a database. This is an explicit backend choice, useful for a small local installation. It is not a simulated PostgreSQL implementation. Separate integration tests exercised a real local PostgreSQL server, and a further smoke test stored actual Microsoft embeddings and answered through genuine pgvector queries.

FastAPI loads the corpus and optional models once at application startup. `POST /ask` accepts a question, selected report and retrieval method. Other endpoints expose readiness, source metadata, evidence details and the original PDF. Unknown documents, invalid requests and disabled retrieval capabilities produce explicit errors. Ingestion remains a command-line operation in this release; there is no arbitrary public file-upload endpoint.

The browser interface displays the calculated outputs, formulas and supporting rows, with a collapsible full JSON trace. It disables retrieval choices whose models are not loaded. Dynamic document text is inserted as text content, not interpreted as HTML. Source links open the hash-checked PDF at the physical page associated with the operand. The page was tested at the available narrow browser viewport as well as through its actual API responses.

The UI is intentionally small. There are no accounts, public sharing, production rate limits, background ingestion queue or distributed model workers. Docker binds the development services to loopback by default. Those choices make the research prototype easy to inspect; a multi-user deployment would require a separate operational design.

## 11. Dataset isolation and experimental design

FinQA is a financial numerical-reasoning dataset with annotated evidence and programs. Its official repository explicitly documents a historical label-leakage bug caused by inconsistent positive/negative table formatting. That makes runtime/evaluator separation an essential design concern. [FinQA project](https://finqasite.github.io/) · [Repository and leakage note](https://github.com/czyssrs/FinQA)

The adapter uses an allowlist of report fields: pre-table text, post-table text and table content. It does not pass `qa`, gold programs, gold evidence or precomputed retrieval labels into search. All rows use the same serialization whether they are relevant or not. Dataset locators such as text and table-row positions remain distinct from physical PDF pages.

The saved FinQA experiment samples 100 questions uniformly from the public test split using seed 1729 and sorted IDs. It contains 80 report groups. Candidate evidence is the supplied excerpt for each question. Therefore it is a within-excerpt retrieval experiment, not full-report retrieval, and not an official FinQA end-to-end execution score. Model parameters were not selected by optimizing these 100 questions.

The PDF experiment uses four companies beyond the Microsoft development report: Apple, NVIDIA, Coca-Cola and Walmart. There are 25 questions per company, giving 100 cases: 84 answerable, including four incorrect-premise recalculations, and 16 negative cases. Figures were transcribed by the coding agent from visually inspected statement pages before inference. These labels have not received independent financial-expert review.

Questions share templates, reports and operands. The sample is consequently much less diverse than 100 independently authored financial questions. Its purpose is to expose integration failures across document families. It must not be marketed as broad financial reasoning coverage.

The original runtime and case manifest were frozen before the first PDF run. After inspecting failures, changes were made to exact-heading detection, currency alignment and financial query expansion. The second run uses the same cases and is explicitly a development retest. Original predictions, the old manifest and a frozen runtime archive are retained. An improved retest score does not establish fresh held-out performance.

## 12. Metric definitions and interpretation

Recall@5 measures the fraction of required evidence items present among the five retrieved results. Complete-support@5 asks whether every required item appears. The second metric is especially relevant to arithmetic: retrieving three of four operands is often insufficient even when recall looks high.

MRR@5 is the reciprocal rank of the first relevant item, or zero when none appears in the first five. nDCG@5 rewards relevant items near the top while accounting for how many relevant items could ideally fit. This project uses binary relevance from the available gold evidence annotations. These measures diagnose ranking; they do not establish that the system chose the correct arithmetic operation.

Numerical accuracy requires the complete expected output set with matching unit and currency. It uses a declared tolerance of max(0.005, absolute expected value times 0.0001). Answerable questions that receive an abstention count as failures. Accuracy conditional on answering is also reported, but always beside coverage to avoid rewarding a system that answers only a few easy cases.

Citation scoring compares each operand with independently transcribed expected facts: source hash, physical page, metric label, year, exact scaled value, unit and currency. Grounded accuracy requires numerical correctness plus correct and complete citations. This is stronger than checking that a citation identifier exists, but it remains a narrow annotation-based score; alternative valid evidence may require adjudication.

Abstention recall measures refusal on unanswerable questions. Abstention precision measures how often a refusal was actually warranted. A system that refuses everything can have perfect abstention recall while being useless. False-answer rate and answer coverage are therefore reported alongside it.

Confidence intervals resample whole report groups rather than pretending every question is independent. The FinQA sample has 80 groups; the PDF experiment has only four. Intervals from the latter are coarse and cannot support strong population-level claims. Timing measurements also keep their scopes separate: retrieval latency, complete engine latency and local HTTP latency are different quantities.

## 13. Measured retrieval results

The following results are from the saved 100-question FinQA public-test sample. Each method used the same evidence and questions. Transformer models ran on CPU.

| Method | Recall@5 | Complete support@5 | MRR@5 | nDCG@5 | p95 retrieval, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.6808 | 0.5600 | 0.6198 | 0.5911 | 0.16 |
| Dense | 0.7475 | 0.6300 | 0.6887 | 0.6646 | 6.05 |
| Hybrid | 0.7533 | 0.6200 | 0.6720 | 0.6557 | 5.58 |
| Hybrid + reranker | 0.8292 | 0.6900 | 0.8005 | 0.7587 | 145.33 |

![FinQA retrieval comparison](../results/figures/retrieval.svg)

The largest improvement came from reranking. Relative to BM25, reranked hybrid retrieval improved mean Recall@5 by 0.1483, or 14.83 percentage points. The paired report-bootstrap 95 percent interval for this difference was approximately 9.03 to 21.82 points. Relative to plain hybrid, reranking improved recall by 7.58 points, with an interval of approximately 2.69 to 13.11 points.

Plain hybrid retrieval did not clearly beat dense retrieval. Its recall gain was only 0.58 points, with a paired interval spanning -4.49 to +5.43 points. It also had slightly lower MRR, nDCG and complete-support rate. These observations do not justify the claim that hybrid retrieval is always superior. They support a narrower finding: the reranker improved evidence selection on this particular sample, at a substantial latency cost.

The hybrid timing being slightly lower than dense timing does not imply that doing more work is intrinsically faster. These are short, sequential measurements affected by warm-up and scheduling noise. Repeated and randomized performance runs would be needed to compare millisecond-scale differences reliably.

The reranked complete-support rate of 0.69 also matters. Even the strongest retriever failed to place every required evidence item in the first five results for 31 of the 100 questions. Retrieval quality sets an upper bound on how often a strictly evidence-bound calculator can answer correctly with that evidence budget.

## 14. End-to-end PDF results and development retests

The original frozen PDF test produced the following grounded-answer counts out of 84 answerable cases. All 16 negative cases were refused by all methods.

| Method | Grounded answers / 84 | Accuracy on answerable cases | Overall answer coverage |
| --- | ---: | ---: | ---: |
| BM25 | 13 / 84 | 15.48% | 13% |
| Dense | 7 / 84 | 8.33% | 7% |
| Hybrid | 12 / 84 | 14.29% | 12% |
| Hybrid + reranker | 16 / 84 | 19.05% | 16% |

The answers that were returned matched their numeric and citation labels. That conditional correctness did not make the system adequate: coverage was very low. This is precisely why reporting only “100 percent accuracy when answered” would have been misleading.

Failure inspection led to three changes: require an actual statement-title line rather than a prose mention to assign statement scope; associate separated currency symbols with the numeric token to their right; and use financial synonyms and focused statement queries for supported local questions. The first development retest increased reranked grounded answers to 51 of 84. A final retest applied the same focused-query preparation to direct monetary questions.

The final pre-OCR development retest produced the following results. It retains all four reports, including Walmart’s then-unresolved extraction failure. These historical results use parser pdf-v1.2.

| Method | Grounded answers / 84 | Grounded accuracy | Overall coverage | p95 engine, ms |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 63 / 84 | 75.00% | 63% | 8.94 |
| Dense | 53 / 84 | 63.10% | 53% | 126.01 |
| Hybrid | 63 / 84 | 75.00% | 63% | 33.00 |
| Hybrid + reranker | 63 / 84 | 75.00% | 63% | 296.41 |

![PDF end-to-end comparison](../results/figures/pdf-qa.svg)

The reranked system returned 63 grounded correct answers out of 84 answerable cases (75 percent), and refused all 16 negative cases. It answered all 21 answerable cases in each of Apple, NVIDIA and Coca-Cola, and none in Walmart. Citation precision among returned operands was 1.0, but citation completeness across all answerable cases was 0.75 because of the unanswered cases. Overall coverage was 63 percent, and abstention precision was only 0.432: 21 of the 37 refusals concerned legitimate questions that the extraction pipeline could not support. These paired measures made the extraction limitation visible and motivated the OCR continuation below.


The original test remains the honest initial generalization measurement. The improved figures measure repairs on a now-observed development set. Both versions are included because the comparison explains the engineering work and preserves the limits of the evidence. A fresh independently reviewed test set is required before claiming the final code generalizes at the retest rate.

### OCR extension: original cases and a new-report failure

The final 0.2.0 BM25 retest answers all 84 supported questions in the original four-company set with correct values and complete, correct citations. All 16 negative cases remain refused. This includes recovery of all 21 previously unanswered Walmart questions. Warm in-process p95 answering time is 8.11 ms, excluding ingestion and OCR. This is a post-hoc development result on the same small, correlated set, not a broad accuracy guarantee. Dense and reranked methods were not remeasured in this OCR continuation.

The newly selected Target report supplies 12 additional template questions: six direct figures, two margins, one comparison and three negatives. The report naturally has broken embedded font mappings. Gold inputs were visually transcribed from physical page 46 before engine inference. The first run is retained in `results/target-ocr-12`: it returned all nine supported answers but none passed complete grounding. Six monetary answers were wrong by a factor of one million because the scale heading says `(millions, except per share data)` without the word `in`. The three ratio answers were numerically right because the shared scale cancels, yet their cited operands were wrong. All three negative cases were refused.

This is why numerical accuracy and citation correctness must be separate measures. The new-report test uncovered a unit-normalization defect after OCR had read the digits correctly. The repair accepts an explicit standalone or parenthesized scale heading, while tests exclude ordinary narrative uses of “millions.” The corrected Target development retest achieves nine grounded answers and three appropriate refusals, at 9.79 ms p95 warm in-process answering. It is now observed development data and must not be described as a fresh held-out success.

| Saved run | Supported cases grounded | Negative cases refused | Interpretation |
| --- | ---: | ---: | --- |
| Pre-OCR BM25 retest | 63 / 84 | 16 / 16 | Historical development result |
| Final OCR BM25 retest | 84 / 84 | 16 / 16 | Same original cases after repair |
| Target first new-report run | 0 / 9 | 3 / 3 | Exposed incorrect unit scaling |
| Target corrected retest | 9 / 9 | 3 / 3 | Post-hoc unit-header repair |

The final corpora contain 96 OCR-recovered pages and 218 agreeing table rows for Walmart, and 73 recovered pages and 217 agreeing rows for Target. A row can have fewer admitted numeric facts than year columns when cells remain unparseable. These counts do not assert that every extracted row has been audited. Frozen runtimes, first failures, final predictions, source hashes and model identity are retained. Labels were reviewed visually by the coding agent, not by an independent financial expert. A fresh, independently reviewed multi-report benchmark remains necessary.

## 15. Where errors arose

**Extraction and unit assignment.** Currency glyphs can be visually associated with one year while falling into another geometric column. Treating them as ordinary words polluted a row label or attached a symbol to the preceding cell. The repaired parser follows the symbol to the next numeric token and preserves its currency. A regression fixture reproduces this geometry without embedding any evaluation answers.

**Scope identification.** A paragraph that refers to consolidated statements is not itself a consolidated statement. The original substring-based heading heuristic sometimes assigned statement scope to narrative percentage tables. This could make two different concepts look like conflicting operating-income facts. Exact normalized title lines now establish scope. The fix improves the meaning of the extracted facts; it is not an arithmetic patch.

**Vocabulary and retrieval.** Questions often say “revenue,” while statements say “total net sales” or “net operating revenues.” A retriever can rank a narrative revenue discussion above the actual statement row. Query expansion and focused searches improved this behavior. The full-PDF experiments also demonstrate that a method successful on short FinQA excerpts can struggle on thousands of evidence items in a complete report.

**Document encoding.** Walmart's selected source renders legibly but its embedded font mapping produces scrambled characters. Selective OCR now recovers its supported statement figures. The first OCR gate failed because sorted text reconstruction hid control characters; checking the raw text fixed detection. Both failed and corrected runs are retained. Layout recovery and recognition errors outside these reports remain open problems.

**Arithmetic and units.** The original four-report runs produced no incorrect output among returned answers, but the first Target run produced six incorrect monetary answers because the inputs had the wrong scale. Python arithmetic was correct on those incorrectly normalized inputs. This demonstrates that deterministic calculation alone cannot guarantee a correct financial answer. Unit tests additionally cover malformed values, zero denominators, mismatched currencies, period mixing and negative-base percentage change.

**Semantic coverage.** The local planner is intentionally narrow. A legitimate question outside its vocabulary can be refused even when the answer appears in the report. The optional LLM may improve interpretation, but its live coverage, false-premise handling and semantic errors have not been measured. A larger model should not be used as a substitute for inspecting extraction failures.

## 16. Verification and reproducibility

The original OCR build had 77 tests. The current suite contains 93 tests, including real OCR on an image-only statement, corrupted-cache recovery, raw-text quality detection, unit-header parsing and OCR-disagreement refusal. All 93 passed inside Docker with English OCR data and the two real PostgreSQL integration tests enabled. The 16 added tests cover comparison fairness, label exclusion, budgets, resumed runs, hallucinated operands, numerical errors, unusable provider responses and annotation validation. Without a database connection, two tests skip; without configured OCR language data, the real-OCR test also skips. The local environment reports PyMuPDF SWIG deprecations; the container suite reports a Starlette/httpx deprecation. Neither caused a test failure. Ruff checks and formatting checks cover application code, tests and scripts.

The database integration tests verify snapshot round trips, vector similarity search, document filtering, model identity isolation and idempotent saves. Their synthetic vectors isolate SQL behavior. A separate smoke test then uses the actual sentence-transformer embeddings for all Microsoft evidence rows, stores them in PostgreSQL, and answers the margin question through dense, hybrid and reranked database search. The distinction matters: a unit-test vector is not evidence that a real embedding model was executed.

The local API smoke check verifies the expected margin outputs, all four source operands, evidence endpoints, PDF content and source hash. It also checks wrong-company, future-year, missing-period and unsupported-segment questions. A small timing run issues 50 sequential HTTP requests for the same warm BM25 question. Its saved p50 and p95 are in `results/verification/api-smoke.json`; this is a development measurement, not a loaded-service guarantee.

Container validation used Docker Desktop. The image built, Compose became healthy, and the full suite passed against PostgreSQL 16.15 with pgvector 0.8.7. JSON and PostgreSQL API modes both passed source/citation checks. The initial bind mount from the macOS Documents folder failed for some files; copied local files resolved this observed deployment issue. The detailed deployment section below preserves that limitation. The GitHub Actions workflow had not yet run on GitHub when this report was written.

Reproduction records include exact model revisions, PDF checksums, the pinned FinQA source revision, the sample IDs, question labels, corpus fingerprints, runtime fingerprints, raw predictions, scoring summaries and paired retrieval comparisons. The dependency constraints record the tested Python environment. They support reproduction, but cross-platform package availability and inference timing can differ.

The original PDF test's frozen runtime is archived with its results. The current code intentionally refuses its original case manifest because the implementation changed. Use the final development-retest manifest for the current runtime, or restore the archived runtime in an isolated copy to reproduce the original experiment. Never overwrite the old labels or silently relabel a retest as a new held-out run.

## 17. Controlled direct-RAG comparison

The next research comparison is now implemented, with frozen inputs and mocked provider tests. No live runtime model request has been made because an API key is not configured. There is deliberately no model-accuracy table for this experiment. The eight-question pilot is ready for 16 requests, and the original 100-question development set is ready for 200 requests. These are two requests per case, not two independent datasets. The larger prepared set remains observed development data.

The two arms share exactly the same input JSON: the financial question, selected company, retrieved evidence and normalized facts. The first arm asks the model to calculate final values and cite fact IDs. The second asks for a restricted program; the existing validator and Decimal calculator execute it. Both use the selected model, reasoning effort, output-token cap and timeout. Request order alternates between cases. The comparison uses the application's LLM retrieval path, captured once without a provider call, so a model-dependent retrieval difference cannot explain the paired result.

The direct baseline is deliberately given the normalized facts and a structured answer envelope. JSON makes automatic scoring possible without another LLM judge. It is therefore a stronger, more constrained direct-answer RAG baseline than ordinary prose generation. The study primarily compares direct numerical generation with program generation, validation and execution. Prompt/schema sizes still differ, and the validated program arm can reject an output that the direct arm reports. Those differences are part of the intervention and must accompany any later result.

`experiments/requests.py` contains the common evidence policy, arm-specific instructions, output models and bounded HTTP adapter. `experiments/comparison.py` retrieves and freezes contexts, normalizes responses, scores them and creates summaries. The inference source files retain the final OCR runtime hash, while the experiment hashes every Python module, including prompts and evaluators. That preserves the reproducibility of earlier tests while ensuring a changed comparison cannot silently reuse a previous freeze.

The prepared directory separates model contexts from labels. The live request builder uses an explicit allowlist and never sees expected values, case categories or gold page labels. Missing-page interventions occur before retrieval. Unknown citation IDs are penalized; a correct numerical value does not rescue an invented citation. Program operands must resolve to the supplied facts and pass the same period, scope, unit and OCR checks as production answers.

Each call records a request hash, provider model/response identifiers, usage, latency, parsed output and outcome category. Usage is retained for incomplete or invalid responses when the provider supplies it. Missing usage is flagged rather than reported as zero cost. Provider failures, policy refusals and invalid programs do not count as successful abstention. This is a stricter operational distinction than the historical evaluator's generic non-answer count, so the two abstention summaries should not be compared without noting their definitions.

The runner requires an explicit request budget covering the remaining pairs, never retries automatically, and checkpoints before making the next request. Authentication errors, rate limits and repeated transport/incomplete failures stop it. Resume reuses recorded attempts instead of charging for them again. A request interrupted between transmission and local checkpoint can still have an uncertain billing outcome; local persistence cannot guarantee exactly-once execution across a remote API.

The default output cap is 5,000 tokens per call; input payloads are bounded at 150,000 characters. The character bound is not a monetary ceiling. The pilot can permit up to 80,000 output tokens and the larger comparison up to one million; actual consumption depends on the model. Inspect the pilot's usage and current account pricing before expanding. No guessed dollar estimate or coding-subscription credit conversion is embedded in the tool.

Summaries report numerical and grounded accuracy with coverage, citation precision/completeness, explicit abstention quality, false answers, error categories, usage completeness and provider p95. Paired grounded differences use report-group bootstrap intervals. Partial runs remain diagnostics. Citation scoring checks operand records; arbitrary narrative claims and the semantics of output labels still need review. Provider latency excludes the already-frozen retrieval and ingestion work. See `docs/rag-comparison.md` for commands and interpretation.

## 18. A reserved fresh evaluation and review gate

The project now includes a 100-question candidate packet using five previously unqueried report families: PepsiCo, Costco, Home Depot, Intel and Adobe. Each selected 2023 PDF has downloaded bytes, a SHA-256 checksum, a source URL and a page count. No engine ingestion or inference was run on those files. Public snippets were visible while locating downloads, so this preparation is not a blind third-party benchmark-construction process.

All answerability and gold fields remain blank pending independent annotation. The packet must not be described as 100 newly evaluated questions or as independent financial review. Each company contributes 20 related templates: direct figures, margins, growth, comparisons, earlier periods, a false-premise recalculation and negative/intervention cases. The five report groups, rather than 100 loosely independent questions, are the relevant statistical units. This still samples a narrow analyst workflow.

An annotator must inspect the exact PDF, transcribe rows and physical pages, resolve currency/scale and attribution, and compute expected results independently. A different reviewer checks those decisions without looking at engine predictions. Missing-page cases require verification that alternative pages do not supply a complete answer. Revenue definitions, consolidated versus attributable income, restatements and 52/53-week years must be recorded explicitly.

The review checker reports pending cases. Export requires approved records, distinct annotator/reviewer names, dates, notes, valid page bounds, finite values, monetary currencies, complete numeric/citation labels, appropriate interventions, unchanged source bytes and the reserved inference runtime. Reviewer fields are self-reported audit metadata; the program cannot authenticate identity or expertise. Export records the reviewed packet hash and preserves valid source paths. It currently refuses this packet because all 100 reviews are pending.

This gate prevents an unfinished annotation worksheet from becoming a runnable gold benchmark accidentally. It does not make the annotations true. Preserve the first fully reviewed freeze and first predictions, review disagreements, and label later repairs as development retests. `docs/independent-review.md` explains the process and `configs/fresh-review-100.json` contains the actual worksheet.

## 19. Verified container deployment and observed limitations

The container build and deployment were executed on Linux ARM64 through Docker Desktop. The database image ran PostgreSQL 16.15 with pgvector 0.8.7. All 93 tests passed inside the container, including actual image-only OCR and database vector/snapshot integration. The expanded API passed 35 OCR cases with both JSON and PostgreSQL storage, checking original PDF hashes, printed footer numbers and report selection. Microsoft checks separately verified its calculation, citations, negative cases and repeated HTTP requests. These are local development checks, not a load-test SLA.

The previous image installed all machine-learning extras by default. Its first build began downloading large GPU dependencies even though the default demo uses BM25. That build was stopped, and the default image now installs only the application and PostgreSQL support, plus pinned English OCR data. Transformer dependencies remain an explicit build argument. The optional transformer image variant was not validated; prior host-model experiments remain separate evidence.

Compose now exposes configurable loopback ports, corpus and storage settings, the selected database fingerprint, a data-directory override and an API readiness health check. Waiting for health avoids requesting the API while its corpus is still loading. Selecting PostgreSQL requires loading a corpus and configuring its fingerprint; merely starting the database does not activate that backend.

The initial bind mount from the macOS Documents folder returned resource-deadlock read errors for several test files and the Walmart source PDF. Those failures remain recorded. Copying the three reports and indexes to a normal local temporary directory and copying test code into the container resolved the reads. The exact underlying macOS/Docker cause is not proven. The successful validation therefore applies to that copied-directory deployment; the original affected bind mount is not claimed to work. The source report bytes and corpus fingerprint were unchanged.

The validation used its own Compose project, ports and disposable database volume. Those resources are removed after testing, while the ordinary local demo remains separate. Dependency versions, image identities and test/HTTP logs are retained in `results/verification`. Reproduction commands and the shared-folder workaround are in `docs/docker-validation.md`. GitHub CI had not yet run when this report was written.

## 20. How to read the code and learn the project

Start with the worked Microsoft JSON answer and follow one operand backward. Its citation points to a `Fact`, which points to an `Evidence` row, which points to a `Source` and physical page. Once that chain is clear, read `domain.py`. The rest of the system transforms these same records.

Next read `numbers.py` and `calculator.py`. They show how raw strings become typed Decimal operands and how a short program produces both a numerical answer and a provenance trace. Try changing a denominator to zero in a test fixture or changing one operand's currency. The resulting failure illustrates why arithmetic validation belongs outside a language model.

Then read `ingestion.py` and `ocr.py`, followed by `retrieval.py`. Inspect a table row in the saved corpus and compare it with the PDF image. Run the same question through BM25, dense, hybrid and reranked search, and compare the returned IDs. A higher-ranking passage is not necessarily a complete set of operands; that is the reason for complete-support metrics and query decomposition.

Read `planning.py` and `service.py` together. The planner creates a program; the service controls retrieval, validation and answer assembly. The service never expands a missing operand from model memory. `provider.py` implements the optional model boundary while preserving the same calculator contract.

Finally read `evaluation.py`, `qa_evaluation.py` and the `experiments/` package. The former evaluates evidence ranking. The latter compares complete answers and their citations with separately maintained labels. Keeping these experiments distinct is a core research skill: a retrieval improvement is not automatically an answer-accuracy improvement.

The API and browser files are thin presentation layers. They should not become alternate places to calculate margins or reinterpret financial units. `storage.py` handles persistence and exact vector search; it should not know how to interpret a user's financial question. These boundaries keep the code easier to test and change.

## 21. Remaining work

The broad 4–6 week project is not finished. The running system, codebase and initial research evidence provide a substantial first implementation; the main remaining work is measured reliability beyond the narrow local workflow.

| Work | Concrete output |
| --- | --- |
| Accounting semantics and failure policy | Reviewed rules for sales/revenue, attribution, restatements, periods, units and ambiguous questions |
| Fresh evaluation label audit | Review the prepared 100-question, five-company packet before first inference |
| Live LLM versus direct RAG study | Run the prepared 16-request pilot, review errors/usage, then the 200-request development comparison |
| Further extraction hardening | More unseen layouts, degraded scans, mixed units, independent OCR checks and human-reviewed labels |
| Production API and ingestion workflow | Background ingestion, broader deployment coverage and operational monitoring |
| UI polish and routine documentation | Clear setup states, evidence inspection, report examples and screenshots |

The next acceptance gate should require a fresh, reviewed multi-report test set; numerical and citation accuracy reported with coverage; controlled negative cases; a completed live matched direct-RAG comparison and documented runtime API cost. Docker deployment is now tested within the copied-directory scope described above. No API key is included in the project. Runtime API use must be configured explicitly by the user before live model experiments can run.

## 22. Sources and acknowledgments

Financial source documents remain the work of their respective issuers. Source URLs and exact hashes are recorded in the configuration files. Download scripts retrieve the source files without treating their contents as application instructions. The portable source archive excludes raw reports, model weights and local database files.

FinQA is credited to Zhiyu Chen and coauthors, “FinQA: A Dataset of Numerical Reasoning over Financial Data,” EMNLP 2021. The official project site describes the dataset license as Creative Commons Attribution 4.0; the repository also includes its code license. Preserve the relevant upstream notices when redistributing data or code. [FinQA paper](https://aclanthology.org/2021.emnlp-main.300/) · [FinQA project](https://finqasite.github.io/)

Implementation references include the PyMuPDF page/table API, Sentence Transformers retrieval and reranking documentation, and pgvector's PostgreSQL documentation. Model identities and revisions are recorded instead of relying on an unversioned “latest” model. The experiment artifacts, rather than general documentation, are the source for this report's measured performance claims.


OCR references: [PyMuPDF OCR documentation](https://pymupdf.readthedocs.io/en/latest/recipes-ocr.html) and [Tesseract fast language models](https://github.com/tesseract-ocr/tessdata_fast). The English model is pinned in `configs/ocr-lock.json` and licensed upstream under Apache-2.0. The additional financial source is [Target's 2023 annual report](https://corporate.target.com/getmedia/eba4c76f-a33f-4f4c-9dce-683e907ac4e1/2023-Annual-Report-Target-Corporation.pdf). Target's fiscal 2023 includes 53 weeks; the example compares reported annual figures without calendar normalization.

The adapter follows [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses). The fresh packet records report URLs and hashes; its answer labels await independent review.
