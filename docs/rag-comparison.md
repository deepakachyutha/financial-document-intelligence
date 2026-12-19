# Controlled direct-RAG versus Python-calculation comparison

The comparison workflow is implemented and tested with simulated provider responses. **No live model requests or measured model-comparison scores exist yet.** The prepared 8-question pilot needs 16 requests; the 100-question development run needs 200. Both use previously observed cases. The fresh five-company review packet is separate.

## What the two arms receive

Retrieval runs once per question through the same query preparation used by the application's LLM path. Both arms receive byte-identical input JSON: question, selected company, retrieved evidence, and normalized facts. They share the configured model, reasoning effort, output-token cap and request timeout. Arm order alternates by case to reduce simple order effects. There are no tool calls available to either model request.

| Arm | Model output | Application behavior |
| --- | --- | --- |
| `direct_rag` | Final decimal strings, units and cited fact IDs | Scores the model's arithmetic without correcting it |
| `program` | Operations referencing supplied facts or earlier steps | Validates references, units, scope and periods; executes Decimal arithmetic |

The direct baseline receives extracted facts and uses a JSON answer envelope so it can be scored without a second LLM judge. This is a deliberately strong direct-answer RAG baseline. It is not unrestricted prose RAG, and it does not isolate every difference between production RAG systems. The primary difference is direct model calculation versus program generation, validation and execution. Prompt and schema lengths differ, so equal output caps do not imply equal realized token costs.

`experiments/requests.py` defines both prompts, output contracts and the bounded Responses adapter. `experiments/comparison.py` freezes contexts, constructs canonical answers, scores both arms, records calls and produces paired summaries. `experiments/annotations.py` handles the separate label-review gate. The application inference modules remain byte-identical to the final OCR runtime, preserving the existing frozen evaluation manifests.

## Run the small pilot first

Install the project again after updating its source so the new command is available. Configure the API key privately in your local environment and never commit it to the repository. `.env.example` documents variables but is not loaded automatically.

```bash
pip install -c requirements-tested.txt .
export FININTEL_LLM_MODEL=gpt-6-luna
export FININTEL_LLM_EFFORT=xhigh
# Set OPENAI_API_KEY privately in this terminal's environment.
finintel-experiment run results/rag-pilot-8-prepared \
  --output results/rag-pilot-live --max-requests 16
```

The model value is explicit configuration, not a guarantee of account access. The adapter uses the Responses API with strict JSON schemas. Structured output controls the shape of the response; it does not establish financial correctness. [OpenAI structured-output documentation](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)

The command refuses to start if the key/model is missing, the prepared files or code changed, the destination already exists, or the request budget cannot cover all remaining pairs. It allows 256–16,000 output tokens per request, default 5,000. The input context is bounded at 150,000 characters; this is a character limit, not an exact input-token or monetary cap. At the default cap the pilot permits up to 80,000 output tokens across its requests; the full development comparison permits up to 1,000,000. These are ceilings, not usage forecasts. Inspect the pilot's actual usage before choosing a larger run.

```bash
finintel-experiment run results/rag-100-prepared \
  --output results/rag-100-live --max-requests 200
```

Each request is checkpointed before another is issued. Authentication errors, rate limiting, or three consecutive transport/incomplete-response failures stop the run. There are no automatic retries. Resume explicitly with the same output directory and settings:

```bash
finintel-experiment run results/rag-pilot-8-prepared \
  --output results/rag-pilot-live --max-requests 16 --resume
```

A recorded failed attempt is not retried during resume. This prevents silently charging for the same attempt twice. A process terminated after sending a request but before saving its response can still leave an uncertain in-flight request; the API and a local file cannot provide exactly-once billing. Review provider logs before restarting such a run. Corrupt or truncated checkpoints fail closed. Retest failures in a separately named run and retain the initial results.

## Read the results correctly

`settings.json` records model, effort, token cap and the prepared-manifest hash. `predictions.jsonl` retains each response's parsed output, request hash, provider-reported model/response identifier, request status, usage, latency, normalized answer and scores. Credentials, HTTP error bodies and raw exception messages are not saved. Successful structured responses contain only the requested answer fields; malformed text is categorized rather than persisted verbatim.

`summary.json` reports numerical and grounded accuracy, coverage, citation precision/completeness, false answers, explicit abstention precision/recall, provider and answer-status counts, missing usage records, reported token totals, and p95 provider latency. A paired grounded-accuracy difference is accompanied by report-group bootstrap intervals. Partial runs are marked incomplete and are diagnostic only. With four report groups, uncertainty estimates remain coarse.

Provider errors, provider policy refusals and invalid programs receive no credit for correctly abstaining on a negative case. Unknown direct-answer citation IDs remain in the denominator and invalidate grounding. A wrong model number with correct citations remains a numerical failure. Missing token usage remains explicitly missing; reported totals are lower bounds in that situation. No dollar cost is fabricated from guessed pricing.

Citation scoring verifies the supplied operand records against the gold source hash, page, metric, year, scaled value, unit and currency. It does not validate every sentence in the model's reason or every output label. Output quantities are matched as a complete unordered set, as in the original evaluator. Broader semantic and narrative adjudication is still required.

Provider latency includes the network call and response parsing, but excludes precomputed retrieval, ingestion and arithmetic postprocessing. It must not be compared directly with the existing local-engine p95 as though they measured the same scope.

## Recreate or vary the prepared inputs

```bash
finintel-experiment prepare configs/pdf-qa-100-ocr-retest.json \
  --corpora results/pdf-qa-100-ocr-retest/corpora \
  --output results/my-prepared-comparison --method bm25
```

Preparation makes zero API calls. It separates `contexts.jsonl` from `labels.json`, hashes both, validates corpus/source identities, applies declared missing-page interventions, and freezes all Python runtime and experiment modules. The request builder has an explicit input allowlist; expected answers, categories and gold citation pages never enter a prompt. Source PDFs should still be retained for independent annotation auditing.

Dense, hybrid and reranked preparation require the optional transformer dependencies and pinned models. Prepare a new directory for each retrieval method, then keep the same model settings across paired runs. Retrieval ablations and the arithmetic comparison answer different research questions. Preserve the original prepared directories and the frozen experiment source archive when changing code.

The final pre-release audit added rejection of checkpoints from a different prepared case set and an explicit per-call attempt limit. Earlier prepared files and source are preserved in directories ending `-initial`. Their prompts and contexts are unchanged, but their code hash intentionally differs. Use the directories without that suffix for the current runner.
