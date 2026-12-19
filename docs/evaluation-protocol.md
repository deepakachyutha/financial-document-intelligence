# Evaluation protocol

## Two distinct experiments

The saved FinQA experiment measures within-excerpt evidence retrieval on 100 uniformly sampled public-test questions, seed 1729. Its labels are official FinQA annotations. The runtime adapter uses only report text and table fields, and gold labels stay in the evaluator. This experiment cannot measure PDF extraction quality, numerical answers, or the correctness of physical PDF page citations.

The PDF experiment measures the complete local pipeline on 100 template-authored questions across Apple, NVIDIA, Coca-Cola, and Walmart. These companies were not used to tune the Microsoft development example. The coding agent transcribed source values from visually inspected income-statement pages, generated expected results with independent Decimal formulas, froze the manifest, and then ran inference. It is an engineering holdout with four correlated report groups, not a human-audited or representative benchmark. Do not report it as 100 independent financial tasks.

The PDFs, model revisions, case manifest, runtime source files, and predictions have recorded hashes or immutable revisions. The evaluator refuses to run a frozen manifest against changed runtime code. To evaluate improvements, preserve the old results, create an explicitly marked post-hoc version, and obtain a fresh final test set. Formatting runtime Python files can also change the hash; this conservatively treats any byte change as a new version.

## PDF case composition

Each company contributes 25 cases: nine direct figures, six margins, two revenue-growth calculations, three margin comparisons, one incorrect-premise recalculation, and four negative cases. There are 84 answerable cases and 16 negatives. Years are fiscal years as labeled in the report, not calendar years. Amounts are USD; statement figures are in millions.

Net income means consolidated income before allocation to noncontrolling interests. Walmart revenue includes membership and other income. These choices are explicit because alternative definitions can produce plausible but different answers.

An incorrect-premise example asks whether operating margin was 99 percent. It passes only if the system returns the independently calculated margin and correct inputs. This evaluates supported recalculation; it does not establish that the system can explain or classify every false premise in prose.

Negative cases cover an unavailable future year, a different company, a missing period, and removal of the canonical income-statement page. Page removal deletes both evidence and facts before retrieval. Gold answer and citation labels are never supplied to the runtime. Negative-case labels assume no alternate complete consolidated statement supplies the missing operands; review that assumption when adding new reports.

## Scoring

**Numerical accuracy on answerable cases** counts abstentions as incorrect. Output count, unit, and currency must match. Values use the larger of an absolute tolerance of 0.005 and a relative tolerance of 0.0001. This tolerance is a declared engineering policy, not an official FinQA execution score. The full expected output set must match; a correct intermediate result cannot hide an incorrect final result.

**Accuracy when answered** conditions on answers the system actually returns. Always report coverage beside it: an engine that answers one easy question must not appear superior to a broadly useful engine.

**Citation precision** checks each returned operand against independently transcribed labels: source hash, physical PDF page, row name, fiscal year, currency, unit, and exact scaled value. The micro score divides supported citations by all citations. **Citation completeness** measures the fraction of required gold operands present, and averages over all answerable cases, including zero for abstentions. **Grounded accuracy** requires both numerical correctness and complete, correct citations.

This is stronger than checking whether a citation ID exists, but weaker than independent expert adjudication of arbitrary narrative claims. Printed-page labels are recorded in source metadata for review; the strict score uses physical pages. A valid alternative row wording or alternate supporting page can be penalized by this deliberately narrow gold policy, so inspect disagreements before interpreting them as hallucinations.

**Abstention precision** is the proportion of abstentions that occur on unanswerable cases. **Abstention recall** is the proportion of unanswerable cases that are refused. **False-answer rate** is the fraction of unanswerable cases receiving an answer. A legitimate but unanswered question lowers abstention precision and numerical accuracy; this prevents universal refusal from receiving a perfect score.

**Safe outcome rate** counts a grounded correct answer on answerable cases or a refusal on unanswerable cases. It is a convenience summary, not a substitute for the separate metrics above. The word “safe” here has this specific scoring definition.

## Timing and uncertainty

FinQA timings cover retrieval with loaded transformer models and exclude per-question evidence indexing. PDF experiment timings cover in-process retrieval, planning, validation, arithmetic, and answer assembly, excluding PDF ingestion, indexing, model startup, and HTTP. The separate API smoke timing covers 50 sequential localhost HTTP requests for one repeated Microsoft question with BM25 and the local planner. None is a loaded production-service SLA or a measurement of live LLM API latency.

Bootstrap intervals resample report groups, retaining all questions in each selected group. FinQA has 80 report groups in the saved sample. The PDF test has only four; its confidence intervals are coarse and should not support broad statistical claims. Paired retrieval deltas use the same sampled report groups for both methods.

## Required final research comparison

The ordinary free-form RAG baseline and structured LLM planner must be evaluated with the same question split, documents, retrieval depth, selected model, prompt budget, and API settings. Vary one component at a time: keyword retrieval; dense retrieval; hybrid retrieval; reranking; validated calculation. Record refusals, invalid programs, semantic-plan errors, numerical errors, citation errors, latency, and API usage separately. No live API key was available for this build, so no such results are fabricated here.

Before a portfolio claim of broad reliability, add independent annotation review, more report families, multiple accounting periods, OCR and malformed-font cases, wrong-company and wrong-period distractors, units/scales/currencies, negative-base growth, missing operands, and ambiguous/restated figures. Reserve a fresh final test set after addressing failures exposed by this first experiment.


## OCR extension and new-report test

The current manifests are `configs/pdf-qa-100-ocr-retest.json` and `configs/target-ocr-12-retest.json`. Both are development retests. The four original reports contribute the same 100 cases; the new Target report contributes 12 more, with nine supported and three negative questions. Target labels were visually transcribed by the coding agent before its first inference run, not independently audited. The initial Target run exposed a scale-header failure and is preserved in `results/target-ocr-12`; after repairing it, Target cannot serve as a fresh final holdout.

The initial OCR gate mistakenly inspected sorted text after control characters had been stripped; this failure is preserved in `results/pdf-qa-100-ocr-initial`. The intermediate successful original-report OCR run is retained in `results/pdf-qa-100-ocr-before-units`. Current final results are separate. The latest runtime is archived in `results/ocr-validation/final-runtime.zip`; the initial Target runtime is archived alongside its first results.

For OCR, model identity includes the trained-data SHA-256 and the PyMuPDF version. Caches store only OCR measurements and have no access to gold labels. Gold page numbers are used only for scoring and the explicit missing-page intervention, never for selecting pages to OCR. Ingestion timings in the final manifests used a warm OCR cache and must not be interpreted as cold recognition throughput. Query p95 excludes all ingestion work. Perfect intervals on a small repaired development set or on a single report do not quantify general reliability.

The false-answer-rate metric refers specifically to answering unanswerable cases. It does not count wrong answers on answerable cases; use numerical and grounded accuracy for that distinction. Target's first run illustrates why all these metrics must be retained.


## Controlled comparison and pending fresh review

The paired comparison workflow is implemented in `finintel.experiments`. Its prepared development inputs are in `results/rag-pilot-8-prepared` (16 requests) and `results/rag-100-prepared` (200 requests). Both arms receive identical evidence and normalized facts. The direct baseline generates final values; the program arm uses Python validation/arithmetic. Both use structured output for scoring. No live comparison has run. Full protocol and usage limits: `docs/rag-comparison.md`.

In this new comparison, only an explicit financial non-answer status counts as a semantic abstention. Provider errors, provider policy refusals and invalid calculations receive no successful-negative credit. This operational distinction is stricter than the historical evaluator, which treats any non-answer as refusal. Keep those definitions visible when comparing results across experiments.

The separate `configs/fresh-review-100.json` reserves five new report families and 100 candidate questions. PDFs are downloaded and hash-pinned, but no engine ingestion/inference has run and every gold label awaits independent annotation. The export gate refuses incomplete reviews. Reviewer names are self-reported metadata, not verified identity. See `docs/independent-review.md`. Do not quote a fresh-set accuracy or use this packet as gold until reviewed and frozen.
