"""Download checksum-pinned public sources and prepare the local PDF demo.

Run from the repository root after installing the project. The source PDFs remain
third-party works; this script records their origin rather than packaging a copy.
"""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path

import httpx

from finintel.datasets import save_corpus
from finintel.domain import Corpus
from finintel.ingestion import ingest_pdf
from finintel.ocr import OcrOptions, OcrReader


def download(spec: dict, directory: Path) -> Path:
    target = directory / spec["filename"]
    if target.exists() and sha256(target.read_bytes()).hexdigest() == spec["sha256"]:
        return target
    directory.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".partial")
    try:
        with httpx.stream("GET", spec["url"], follow_redirects=True, timeout=120) as response:
            response.raise_for_status()
            with temporary.open("wb") as output:
                for chunk in response.iter_bytes():
                    output.write(chunk)
                    if output.tell() > 50 * 1024 * 1024:
                        raise ValueError("Download exceeds the expected size limit")
        if sha256(temporary.read_bytes()).hexdigest() != spec["sha256"]:
            raise ValueError(
                f"Checksum changed for {target.name}; verify the source before updating its manifest"
            )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--finqa", action="store_true", help="Also download the held-out retrieval dataset"
    )
    parser.add_argument(
        "--ocr-examples",
        action="store_true",
        help="Include Walmart and Target; requires English OCR data",
    )
    args = parser.parse_args()
    ocr_options = OcrOptions(cache=Path("data/cache/ocr"))
    if args.ocr_examples and OcrReader(ocr_options).tessdata is None:
        parser.error(
            "Run scripts/download_ocr.py and set TESSDATA_PREFIX before adding OCR examples"
        )
    specs = json.loads(Path("configs/sources.json").read_text())
    pdf = download(specs["microsoft_2023"], Path("data/raw"))
    corpus = ingest_pdf(
        pdf, "Microsoft", 2023, "USD", specs["microsoft_2023"]["url"], ocr=ocr_options
    )
    output = Path("data/index/microsoft-2023.json")
    pdf_paths = {
        corpus.sources[0].document_id: os.path.relpath(pdf.resolve(), output.parent.resolve())
    }
    if args.ocr_examples:
        corpora = [corpus]
        for manifest, key in [
            ("pdf-qa-100-ocr-retest.json", "walmart"),
            ("target-ocr-12-retest.json", "target"),
        ]:
            report = json.loads((Path("configs") / manifest).read_text())["reports"][key]
            report_pdf = download(
                {**report, "filename": Path(report["path"]).name}, Path("data/raw")
            )
            parsed = ingest_pdf(
                report_pdf, report["company"], 2023, "USD", report["url"], ocr=ocr_options
            )
            corpora.append(parsed)
            pdf_paths[parsed.sources[0].document_id] = os.path.relpath(
                report_pdf.resolve(), output.parent.resolve()
            )
        corpus = Corpus(
            sources=tuple(s for c in corpora for s in c.sources),
            evidence=tuple(e for c in corpora for e in c.evidence),
            facts=tuple(f for c in corpora for f in c.facts),
            warnings=tuple(f"{c.sources[0].company}: {w}" for c in corpora for w in c.warnings),
        )
        output = Path("data/index/demo-library.json")
    save_corpus(corpus, output)
    (output.parent / "pdf-paths.json").write_text(json.dumps(pdf_paths, indent=2))
    if args.finqa:
        download(specs["finqa_test"], Path("data/raw"))
    print(f"Prepared {len(corpus.evidence)} evidence items and {len(corpus.facts)} figures.")
    print(f"Run: FININTEL_CORPUS={output} finintel serve")


if __name__ == "__main__":
    main()
