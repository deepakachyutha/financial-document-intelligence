# Built-in demo data

The Docker image copies these files into `data/index/` so a hosted demo answers questions without any setup:

- `microsoft-2023.json`: the prebuilt index of Microsoft's 2023 annual report, made by `python scripts/bootstrap_demo.py`.
- `pdf-paths.json`: maps the report's document ID to the original PDF, which the image downloads and checksum-verifies at build time with `scripts/fetch_demo_pdf.py`. If that download fails, answers still work but the "Open PDF page" links return a not-configured message.

Rebuild the index with `python scripts/bootstrap_demo.py` and copy `data/index/microsoft-2023.json` here after changing the parser.
