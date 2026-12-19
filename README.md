# Financial Document Intelligence

Ask questions about company annual reports and get answers you can check. Every number comes from a cited page in the original PDF, and every calculation runs in Python, not inside a language model.

**Live demo:** <https://financial-document-intelligence-wgbj.onrender.com> (free hosting, so the first visit can take about a minute while the server wakes up)

![Demo interface showing Microsoft's 2023 operating margin, its formula and the supporting figures with links to the source page](results/demo/interface.jpg)

## Weblink
Visit at : https://financial-document-intelligence-wgbj.onrender.com 

## What it does

- **Reads annual-report PDFs** and keeps every passage and table row linked to its page. Pages whose text can't be extracted are recovered with local OCR.
- **Finds the evidence** using keyword (BM25), embedding, hybrid and reranked retrieval.
- **Calculates in Python** with exact decimal arithmetic: margins, revenue growth and year-over-year changes.
- **Shows its work**: each answer comes with the formula, the input figures and links to the source pages.
- **Refuses when it should**: a missing year, the wrong company or absent evidence gets an explanation instead of a made-up number.

It runs locally with no API key. The stack is a FastAPI backend with a browser interface, optional PostgreSQL + pgvector storage, Docker Compose and a GitHub Actions workflow.

## How it works

```text
PDF ──> ingestion (text, tables, OCR) ──> evidence records + numeric facts
                                                     │
question ──> retrieval ──> planner ──> validated Decimal calculation ──> answer + citations
```

The default planner is rule-based: it picks the metric, years and source figures, then the calculator checks units, scope and periods before computing. An optional LLM planner (OpenAI) can propose the calculation instead. The application validates every fact it references and never executes model-generated code.

## Quick start

Requires Python 3.11+. No API key, Docker or model downloads needed.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -c requirements-tested.txt '.[dev]'
python scripts/bootstrap_demo.py   # downloads Microsoft's 2023 annual report and builds the index
finintel serve
```

Open <http://127.0.0.1:8000>. The API documentation is at `/docs`. Try:

- What was Microsoft's operating margin in 2023, how did it change from 2022, and what financial statement figures support that calculation?
- What was Microsoft revenue growth from 2022 to 2023?
- What was Microsoft net margin in 2023?
- What was Microsoft operating margin in 2030? *(refused: no evidence for that year)*

From the command line:

```bash
finintel ask 'What was Microsoft operating margin in 2023 compared with 2022?' \
  --corpus data/index/microsoft-2023.json
```

The OCR demo with Walmart and Target, transformer retrieval, PostgreSQL, Docker and the optional LLM planner are covered in the [usage guide](docs/usage.md).

## Results

### Retrieval: 100 FinQA questions

| Retrieval | Recall@5 | Complete support@5 | MRR@5 | nDCG@5 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0.6808 | 0.5600 | 0.6198 | 0.5911 |
| Dense | 0.7475 | 0.6300 | 0.6887 | 0.6646 |
| Hybrid | 0.7533 | 0.6200 | 0.6720 | 0.6557 |
| Hybrid + reranker | 0.8292 | 0.6900 | 0.8005 | 0.7587 |

Reranking gave the largest improvement on this sample. These figures measure retrieval only, not answer accuracy. Source: `results/finqa-retrieval-100`.

### End-to-end: 100 questions on Apple, NVIDIA, Coca-Cola and Walmart reports

84 questions have an answer in the report and 16 should be refused.

| Run (BM25) | Correct answers with correct citations | Correct refusals |
| --- | ---: | ---: |
| First run | 13 / 84 | 16 / 16 |
| After parser fixes and OCR | 84 / 84 | 16 / 16 |

The fixes were developed on these same questions, so the second row shows repairs, not performance on unseen reports. A first test on a new report (Target) exposed a bug in reading table scale headers. After the fix, it passes 9/9 answerable and 3/3 refusal cases. Every run, including the first failures, is saved in [`results/`](results/README.md).

## Limitations

- The built-in planner covers a fixed set of questions: revenue, operating, net and gross income or margin, and two-year comparisons.
- The optional LLM planner has only been tested with mocked responses, not against the live API.
- A comparison between a direct-answer LLM and this validated-calculation approach is prepared but not yet run; it needs paid API calls.
- A fresh 100-question test set on five new companies is prepared. Its labels are AI-drafted and await independent human review, and the engine has not been run on it.
- OCR agreement between two resolutions is a consistency check, not proof. Check the linked page for important figures.

## Project structure

```text
src/finintel/         application code: ingestion, retrieval, planning, calculator, storage, API
src/finintel/static/  browser interface
tests/                93 pytest tests
scripts/              downloads, demo setup and validation
configs/              evaluation case sets, model and OCR locks
results/              saved experiment outputs
docs/                 usage guide, implementation report, evaluation protocol
examples/             dependency-free teaching example
```

## Documentation

- [Usage guide](docs/usage.md): all commands, API endpoints and a code map
- [Implementation report](docs/implementation-report.md): design decisions and full results
- [Evaluation protocol](docs/evaluation-protocol.md): how to read the scores
- [OCR validation](docs/ocr-validation.md), [Docker validation](docs/docker-validation.md)
- [Controlled LLM comparison](docs/rag-comparison.md), [fresh review packet](docs/independent-review.md)

## Running the tests

```bash
pytest -q
ruff check src tests scripts
ruff format --check src tests scripts
```

The normal test suite makes no paid API calls. Database and OCR tests skip unless configured; see the [usage guide](docs/usage.md#verification).

## License

The code is released under the [MIT License](LICENSE). Company annual reports and the FinQA dataset belong to their respective owners.
