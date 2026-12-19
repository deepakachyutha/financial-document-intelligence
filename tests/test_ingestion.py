from decimal import Decimal

import pymupdf
import pytest

from finintel.ingestion import UnsupportedDocument, _aligned_rows, _heading, ingest_pdf


def write_fixture(path, *, blank=False):
    document = pymupdf.open()
    cover = document.new_page(width=595, height=842)
    if not blank:
        cover.insert_text((50, 80), "Acme report cover. Financial statement follows.")
        page = document.new_page(width=595, height=842)
        page.insert_text((50, 70), "INCOME STATEMENTS")
        page.insert_text((50, 95), "(In millions, except per share amounts)")
        page.insert_text((50, 130), "Year Ended December 31")
        page.insert_text((360, 130), "2023")
        page.insert_text((460, 130), "2022")
        for y, label, a, b in [
            (160, "Total revenue", "200", "100"),
            (190, "Operating income", "30", "20"),
        ]:
            page.insert_text((50, y), label)
            page.insert_text((360, y), a)
            page.insert_text((460, y), b)
        page.insert_text((50, 220), "Earnings per share:")
        page.insert_text((50, 245), "Basic")
        page.insert_text((360, 245), "1.50")
        page.insert_text((460, 245), "1.00")
        page.insert_text((285, 820), "1")
    document.save(path)
    document.close()


def test_actual_pdf_provenance_units_and_per_share(tmp_path):
    pdf = tmp_path / "report.pdf"
    write_fixture(pdf)
    corpus = ingest_pdf(pdf, "Acme", 2023, "USD")
    revenue = [f for f in corpus.facts if f.metric == "Total revenue"]
    assert len(revenue) == 2
    assert revenue[0].scale == Decimal(1000000)
    assert revenue[0].value == 200
    row = next(e for e in corpus.evidence if e.evidence_id == revenue[0].evidence_id)
    assert row.location.pdf_page == 2
    assert row.location.printed_page == "1"
    assert row.location.bbox is not None
    eps = [f for f in corpus.facts if "per share" in f.metric.lower()]
    assert len(eps) == 2
    assert all(f.unit == "unknown" and f.scale == 1 for f in eps)


def test_blank_pdf_is_explicitly_unsupported(tmp_path):
    pdf = tmp_path / "blank.pdf"
    write_fixture(pdf, blank=True)
    with pytest.raises(UnsupportedDocument, match="OCR"):
        ingest_pdf(pdf, "Acme")


def test_document_identity_changes_with_interpretation(tmp_path):
    pdf = tmp_path / "report.pdf"
    write_fixture(pdf)
    usd = ingest_pdf(pdf, "Acme", 2023, "USD")
    eur = ingest_pdf(pdf, "Acme", 2023, "EUR")
    assert usd.sources[0].document_id != eur.sources[0].document_id


def test_printed_footer_is_not_overridden_by_pdf_navigation_label(tmp_path):
    pdf = tmp_path / "report.pdf"
    write_fixture(pdf)
    with pymupdf.open(pdf) as document:
        document.set_page_labels(
            [{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 100}]
        )
        document.saveIncr()
    corpus = ingest_pdf(pdf, "Acme", 2023, "USD")
    assert all(e.location.printed_page == "1" for e in corpus.evidence if e.location.pdf_page == 2)


def test_narrative_reference_is_not_a_statement_heading():
    assert (
        _heading("The following discussion concerns our CONSOLIDATED STATEMENTS OF INCOME.")[1]
        == "unspecified"
    )
    assert (
        _heading("Example Corp\nCONSOLIDATED STATEMENTS OF INCOME\nIn millions")[1]
        == "consolidated_income_statement"
    )


def test_currency_symbols_follow_their_values_across_column_boundaries():
    with pymupdf.open() as document:
        page = document.new_page(width=595, height=842)
        for x, text in [(365, "2023"), (465, "2022")]:
            page.insert_text((x, 130), text)
        for x, text in [(50, "Total revenue"), (310, "$"), (360, "200"), (410, "$"), (460, "100")]:
            page.insert_text((x, 160), text)
        rows = _aligned_rows(page)
        assert rows[0][1] == ("Total revenue", "$ 200", "$ 100")
