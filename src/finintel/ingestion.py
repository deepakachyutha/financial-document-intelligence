"""PDF ingestion with selective OCR with immutable page and row provenance.

Two table paths are explicit: PyMuPDF grid detection, and conservative alignment
under a row of year headers. The latter helps borderless financial statements.
Ambiguous cells are retained as evidence but never coerced into numeric facts.
"""

from __future__ import annotations

import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pymupdf

from finintel.domain import Corpus, Evidence, ExtractionTrace, Fact, Location, Source, stable_id
from finintel.numbers import parse_number, scale_from_context
from finintel.ocr import (
    OcrOptions,
    OcrReader,
    OcrUnavailable,
    page_quality_issue,
    text_quality_issue,
)

PARSER_VERSION = "pdf-v1.4"
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")


class UnsupportedDocument(ValueError):
    pass


def _lines(page: pymupdf.Page, words=None) -> list[list[tuple]]:
    lines: list[list[tuple]] = []
    for word in sorted(
        page.get_text("words") if words is None else words, key=lambda w: (round(w[1], 1), w[0])
    ):
        if not lines or abs(lines[-1][0][1] - word[1]) > 3:
            lines.append([word])
        else:
            lines[-1].append(word)
    return [sorted(line, key=lambda w: w[0]) for line in lines]


def _heading(text: str) -> tuple[str, str]:
    # A prose reference to a statement is not itself a statement heading.
    top_lines = {" ".join(line.upper().split()) for line in text[:1000].splitlines()}
    for title, scope in (
        ("INCOME STATEMENTS", "consolidated_income_statement"),
        ("CONSOLIDATED STATEMENTS OF INCOME", "consolidated_income_statement"),
        ("CONSOLIDATED STATEMENTS OF OPERATIONS", "consolidated_income_statement"),
        ("BALANCE SHEETS", "consolidated_balance_sheet"),
        ("CASH FLOWS STATEMENTS", "consolidated_cash_flow"),
    ):
        if title in top_lines:
            return title, scope
    return "", "unspecified"


def _printed_page(page: pymupdf.Page, words=None) -> str | None:
    # PDF navigation labels can equal the physical index despite a different
    # number printed on the page. Only claim a number observed in the footer.
    words = page.get_text("words") if words is None else words
    candidates = {
        w[4]
        for w in words
        if w[1] >= page.cropbox.height * 0.93
        and re.fullmatch(r"\d{1,3}|[ivxlcdm]{1,8}", w[4], flags=re.I)
    }
    return next(iter(candidates)) if len(candidates) == 1 else None


def _facts_for_row(
    evidence: Evidence, scope: str, currency: str | None, scale: Decimal
) -> list[Fact]:
    facts = []
    if not evidence.cells:
        return facts
    metric = " ".join(evidence.cells[0].split())
    if not re.search(r"[a-zA-Z]", metric):
        return facts
    for column, cell in enumerate(evidence.cells[1:], 1):
        if column >= len(evidence.headers):
            continue
        years = YEAR.findall(evidence.headers[column])
        if len(years) != 1:
            continue
        number = parse_number(cell)
        if number is None:
            continue
        year = int(years[0])
        unit, fact_scale = "unknown", scale
        fact_currency = number.currency or currency
        if number.percent:
            unit, fact_scale, fact_currency = "percent", Decimal(1), None
        elif re.search(r"per\s+share", metric, re.I):
            # Per-share dimensions need a dedicated unit, not ordinary money.
            unit, fact_scale, fact_currency = "unknown", Decimal(1), None
        elif re.search(r"shares|employees|headcount", metric, re.I):
            unit, fact_currency = "count", None
        elif fact_currency:
            unit = "money"
        facts.append(
            Fact(
                fact_id=f"{evidence.evidence_id}:c{column}",
                evidence_id=evidence.evidence_id,
                metric=metric,
                raw=cell,
                value=number.value,
                year=year,
                unit=unit,
                currency=fact_currency,
                scale=fact_scale,
                scope=scope,
                column_index=column,
            )
        )
    return facts


def _aligned_rows(
    page: pymupdf.Page,
    words=None,
) -> list[tuple[tuple[str, ...], tuple[str, ...], tuple[float, ...]]]:
    """Find complete numeric rows below aligned year columns, retaining bounding boxes."""
    lines = _lines(page, words)
    result = []
    for index, line in enumerate(lines):
        year_words = [w for w in line if re.fullmatch(r"(?:19|20)\d{2}", w[4])]
        if not 2 <= len(year_words) <= 5 or len({w[4] for w in year_words}) != len(year_words):
            continue
        # Year columns must occupy the numeric side of a financial table.
        if year_words[0][0] < page.cropbox.width * 0.35:
            continue
        centers = [(w[0] + w[2]) / 2 for w in year_words]
        spacing = min(b - a for a, b in zip(centers, centers[1:], strict=False))
        if spacing < 20:
            continue
        boundaries = (
            [centers[0] - spacing * 0.55]
            + [(a + b) / 2 for a, b in zip(centers, centers[1:], strict=False)]
            + [page.cropbox.width]
        )
        headers = ("Metric",) + tuple(w[4] for w in year_words)
        empty_count = 0
        section = ""
        for row in lines[index + 1 :]:
            if sum(bool(re.fullmatch(r"(?:19|20)\d{2}", w[4])) for w in row) >= 2:
                break
            symbols = [w for w in row if w[4] in {"$", "€", "£"}]
            content = [w for w in row if w not in symbols]
            left = " ".join(w[4] for w in content if (w[0] + w[2]) / 2 < boundaries[0])
            values = []
            for lo, hi in zip(boundaries, boundaries[1:], strict=False):
                words = [w for w in content if lo <= (w[0] + w[2]) / 2 < hi]
                # A currency symbol can sit left of the numeric column boundary.
                # Attach it to the next numeric token on the same row, not to the label/previous year.
                currency_symbols = []
                for symbol in symbols:
                    next_number = next(
                        (
                            w
                            for w in content
                            if w[0] >= symbol[2] - 1 and parse_number(w[4]) is not None
                        ),
                        None,
                    )
                    if next_number is not None and next_number in words:
                        currency_symbols.append(symbol[4])
                values.append(" ".join([*currency_symbols, *(w[4] for w in words)]))
            if re.search(r"per share|shares outstanding", left, re.I) and not any(
                parse_number(v) for v in values
            ):
                section = left.rstrip(":")
            if (
                left
                and re.search(r"[a-zA-Z]", left)
                and sum(parse_number(v) is not None for v in values) >= 2
            ):
                result.append(
                    (
                        headers,
                        (f"{section}: {left}" if section else left, *values),
                        (
                            min(w[0] for w in row),
                            min(w[1] for w in row),
                            max(w[2] for w in row),
                            max(w[3] for w in row),
                        ),
                    )
                )
                empty_count = 0
            else:
                empty_count += 1
                if empty_count >= 7:
                    break
    return result


def _rows_agree(first, second) -> bool:
    """Match a row's year labels, numeric values, units and vertical position."""
    headers, cells, bbox = first
    other_headers, other_cells, other_bbox = second
    if headers != other_headers or len(cells) != len(other_cells):
        return False
    if " ".join(cells[0].casefold().split()) != " ".join(other_cells[0].casefold().split()):
        return False
    if abs((bbox[1] + bbox[3]) / 2 - (other_bbox[1] + other_bbox[3]) / 2) > 3:
        return False
    for cell, other in zip(cells[1:], other_cells[1:], strict=True):
        number, other_number = parse_number(cell), parse_number(other)
        if number != other_number or (number is None and cell.strip() != other.strip()):
            return False
    return True


def ingest_pdf(
    path: Path,
    company: str,
    report_year: int | None = None,
    currency: str | None = None,
    source_url: str = "",
    *,
    ocr: OcrOptions | None = None,
) -> Corpus:
    if path.stat().st_size > 50 * 1024 * 1024:
        raise UnsupportedDocument("PDF exceeds the 50 MB ingestion limit")
    digest = sha256(path.read_bytes()).hexdigest()
    reader = OcrReader(ocr or OcrOptions())
    document_id = stable_id(
        "pdf", digest, company, report_year, currency, PARSER_VERSION, reader.profile_json
    )
    ocr_pages = 0
    evidence: list[Evidence] = []
    facts: list[Fact] = []
    warnings = []
    with pymupdf.open(path) as document:
        if document.needs_pass:
            raise UnsupportedDocument("Encrypted PDFs require a decrypted input")
        if not document.is_pdf or len(document) > 500:
            raise UnsupportedDocument("Expected a PDF of at most 500 pages")
        source = Source(
            document_id=document_id,
            title=path.stem,
            company=company,
            report_year=report_year,
            currency=currency,
            sha256=digest,
            source_url=source_url,
            source_type="pdf",
            page_count=len(document),
            parser_version=PARSER_VERSION,
            extraction_profile=reader.profile_json,
        )
        for page_index, page in enumerate(document):
            page_number = page_index + 1
            text = page.get_text("text", sort=True)
            # Reading-order reconstruction strips control characters. Inspect the
            # original text before that cleanup, or broken fonts appear readable.
            issue = page_quality_issue(page, page.get_text("text", sort=False))
            reading = None
            words = None
            trace = ExtractionTrace(method="native_pdf", engine=f"pymupdf-{pymupdf.VersionBind}")
            if issue:
                if reader.options.mode == "off":
                    warnings.append(f"Page {page_number}: {issue}; skipped because OCR is off")
                    continue
                if ocr_pages >= reader.options.max_pages:
                    warnings.append(f"Page {page_number}: OCR page limit reached; skipped")
                    continue
                ocr_pages += 1
                try:
                    reading = reader.read(page, digest, reader.options.dpi)
                except OcrUnavailable as exc:
                    warnings.append(f"Page {page_number}: {issue}; skipped. {exc}")
                    continue
                text = reading.text
                if text_quality_issue(text):
                    warnings.append(f"Page {page_number}: OCR text remains unreadable; skipped")
                    continue
                words = reading.words
                trace = ExtractionTrace(
                    method="ocr",
                    engine=reader.profile["engine"],
                    language="eng",
                    model_sha256=reader.model_sha256,
                    dpi=reader.options.dpi,
                    validation="unverified",
                )
                warnings.append(f"Page {page_number}: {issue}; recovered with OCR")
            printed = _printed_page(page, words)
            heading, scope = _heading(text)
            scale = scale_from_context(text[:1200])
            blocks = reading.blocks if reading else page.get_text("blocks", sort=True)
            for block_index, block in enumerate(blocks):
                if len(block) > 6 and block[6] != 0:
                    continue
                block_text = " ".join(block[4].split())
                if len(block_text) < 12:
                    continue
                # Bound text evidence without joining content from different physical pages.
                block_words = block_text.split()
                for offset in range(0, len(block_words), 100):
                    part = " ".join(block_words[offset : offset + 120])
                    eid = stable_id(document_id, page_number, "text", block_index, offset)
                    evidence.append(
                        Evidence(
                            evidence_id=eid,
                            document_id=document_id,
                            kind="text",
                            text=part,
                            heading=heading,
                            extraction=trace,
                            location=Location(
                                pdf_page=page_number, printed_page=printed, bbox=tuple(block[:4])
                            ),
                        )
                    )
            rows = []
            try:
                # Grid strategy is fast on born-digital reports; use alignment for borderless rows.
                for table_index, table in enumerate(
                    page.find_tables(strategy="lines").tables if reading is None else []
                ):
                    extracted = [
                        [" ".join((v or "").split()) for v in row] for row in table.extract()
                    ]
                    header_index = next(
                        (
                            i
                            for i, row in enumerate(extracted[:5])
                            if sum(bool(YEAR.search(cell)) for cell in row) >= 2
                        ),
                        None,
                    )
                    if header_index is None:
                        continue
                    headers = tuple(extracted[header_index])
                    section = ""
                    for row_index, row in enumerate(
                        extracted[header_index + 1 :], header_index + 1
                    ):
                        if (
                            row
                            and re.search(r"per share|shares outstanding", row[0], re.I)
                            and not any(parse_number(v) for v in row[1:])
                        ):
                            section = row[0].rstrip(":")
                        elif section and row:
                            row = [f"{section}: {row[0]}", *row[1:]]
                        bbox = table.rows[row_index].bbox
                        rows.append(
                            (headers, tuple(row), tuple(bbox), f"grid-{table_index}", row_index)
                        )
            except (ValueError, RuntimeError) as exc:
                warnings.append(f"Page {page_number} grid extraction failed: {type(exc).__name__}")
            aligned = _aligned_rows(page, words)
            confirmed = []
            if reading and aligned:
                try:
                    check = reader.read(page, digest, reader.options.verification_dpi)
                    if (
                        not text_quality_issue(check.text)
                        and _heading(check.text) == (heading, scope)
                        and scale_from_context(check.text[:1200]) == scale
                    ):
                        confirmed = _aligned_rows(page, check.words)
                except OcrUnavailable as exc:
                    warnings.append(f"Page {page_number}: numeric verification unavailable. {exc}")
            for row_index, (headers, cells, bbox) in enumerate(aligned):
                rows.append((headers, cells, bbox, "aligned", row_index))
            seen_rows = set()
            for headers, cells, bbox, table_id, row_index in rows:
                key = (headers, tuple(re.sub(r"\s+", "", c) for c in cells))
                if key in seen_rows:
                    continue
                seen_rows.add(key)
                eid = stable_id(document_id, page_number, headers, cells)
                context = f"{heading}. {currency or 'Currency unspecified'}; scale {scale}."
                row_text = (
                    cells[0]
                    + ": "
                    + "; ".join(
                        f"{headers[i] if i < len(headers) else f'column {i}'} = {cell}"
                        for i, cell in enumerate(cells[1:], 1)
                    )
                )
                agrees = reading is None or any(
                    _rows_agree((headers, cells, bbox), other) for other in confirmed
                )
                row_trace = trace
                if reading:
                    row_trace = trace.model_copy(
                        update={
                            "verification_dpi": reader.options.verification_dpi,
                            "validation": "dual_pass_agreement" if agrees else "unverified",
                        }
                    )
                    if not agrees:
                        warnings.append(
                            f"Page {page_number}, row {row_index}: OCR readings disagree; no numeric facts admitted"
                        )
                item = Evidence(
                    evidence_id=eid,
                    document_id=document_id,
                    kind="table_row",
                    text=row_text,
                    heading=context,
                    cells=cells,
                    headers=headers,
                    extraction=row_trace,
                    location=Location(
                        pdf_page=page_number,
                        printed_page=printed,
                        bbox=bbox,
                        table_id=f"p{page_number}-{table_id}",
                        row_index=row_index,
                    ),
                )
                evidence.append(item)
                if agrees:
                    facts.extend(_facts_for_row(item, scope, currency, scale))
    if not evidence:
        raise UnsupportedDocument(
            "No readable text found; check OCR availability and document quality"
        )
    return Corpus(
        sources=(source,), evidence=tuple(evidence), facts=tuple(facts), warnings=tuple(warnings)
    )
