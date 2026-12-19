import json
import os
from hashlib import sha256
from pathlib import Path

import pymupdf
import pytest
from test_ingestion import write_fixture

from finintel.domain import ExtractionTrace
from finintel.ingestion import UnsupportedDocument, ingest_pdf
from finintel.ocr import OcrOptions, OcrReader, OcrUnavailable, PageReading, text_quality_issue
from finintel.service import FinancialEngine


@pytest.mark.parametrize(
    "text", ["", "\x01bad encoding " * 10, "\ufffdUnreadable " * 10, "\ue001private " * 10]
)
def test_bad_text_is_detected(text):
    assert text_quality_issue(text)


def test_financial_punctuation_is_valid():
    assert text_quality_issue("Operating income (loss)\n$1,200 — 2023\t€2,000") is None


def scan_fixture(tmp_path, *, watermark=False):
    native = tmp_path / "native.pdf"
    scan = tmp_path / "scanned.pdf"
    write_fixture(native)
    with pymupdf.open(native) as source, pymupdf.open() as destination:
        for page in source:
            target = destination.new_page(width=page.rect.width, height=page.rect.height)
            target.insert_image(target.rect, pixmap=page.get_pixmap(dpi=180))
            if watermark:
                target.insert_text((20, 30), "Scanned copy of the original financial report")
        destination.save(scan)
    return native, scan


def simulated_readings(native):
    with pymupdf.open(native) as document:
        return [
            PageReading(
                text=p.get_text(sort=True),
                words=p.get_text("words"),
                blocks=p.get_text("blocks", sort=True),
            )
            for p in document
        ]


def test_native_pages_do_not_invoke_ocr(tmp_path, monkeypatch):
    native = tmp_path / "report.pdf"
    write_fixture(native)

    def unexpected(*args):
        pytest.fail("Readable embedded text must not invoke OCR")

    monkeypatch.setattr(OcrReader, "read", unexpected)
    assert ingest_pdf(native, "Acme", 2023, "USD").facts


def test_quality_gate_checks_raw_text_before_sorting_strips_controls(tmp_path, monkeypatch):
    native = tmp_path / "report.pdf"
    write_fixture(native)
    original = pymupdf.Page.get_text

    def broken_encoding(page, option="text", **kwargs):
        if option == "text" and kwargs.get("sort") is False:
            return "\x01broken font mapping " * 50
        return original(page, option, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_text", broken_encoding)
    with pytest.raises(UnsupportedDocument, match="OCR"):
        ingest_pdf(native, "Acme", ocr=OcrOptions(mode="off"))


def test_scanned_provenance_and_disagreement_blocks_operands(tmp_path, monkeypatch):
    native, scan = scan_fixture(tmp_path)
    readings = simulated_readings(native)

    def read(self, page, digest, dpi):
        result = readings[page.number]
        if dpi == 400:
            words = tuple((*w[:4], "80", *w[5:]) if w[4] == "30" else w for w in result.words)
            result = result.model_copy(update={"words": words})
        return result

    monkeypatch.setattr(OcrReader, "read", read)
    corpus = ingest_pdf(scan, "Acme", 2023, "USD")
    assert corpus.sources[0].sha256 == sha256(scan.read_bytes()).hexdigest()
    revenue = [f for f in corpus.facts if f.metric == "Total revenue"]
    assert len(revenue) == 2
    assert not any(f.metric == "Operating income" for f in corpus.facts)
    row = next(e for e in corpus.evidence if e.evidence_id == revenue[0].evidence_id)
    assert row.location.pdf_page == 2 and row.location.printed_page == "1"
    assert row.location.bbox and row.extraction.validation == "dual_pass_agreement"
    uncertain = next(e for e in corpus.evidence if e.cells and e.cells[0] == "Operating income")
    assert uncertain.extraction.validation == "unverified"
    answer = FinancialEngine(corpus).answer("What was Acme operating margin in 2023?")
    assert answer.status != "answered"


def test_ocr_missing_or_disabled_never_falls_back_to_bad_text(tmp_path, monkeypatch):
    _, scan = scan_fixture(tmp_path)

    def unavailable(*args):
        raise OcrUnavailable("English OCR data unavailable")

    monkeypatch.setattr(OcrReader, "read", unavailable)
    for options in (OcrOptions(), OcrOptions(mode="off")):
        with pytest.raises(UnsupportedDocument, match="OCR"):
            ingest_pdf(scan, "Acme", ocr=options)


def test_scale_disagreement_rejects_all_ocr_facts(tmp_path, monkeypatch):
    native, scan = scan_fixture(tmp_path)
    readings = simulated_readings(native)

    def read(self, page, digest, dpi):
        result = readings[page.number]
        if dpi == 400:
            result = result.model_copy(
                update={"text": result.text.replace("millions", "thousands")}
            )
        return result

    monkeypatch.setattr(OcrReader, "read", read)
    corpus = ingest_pdf(scan, "Acme", 2023, "USD")
    assert corpus.evidence and not corpus.facts


def test_ocr_page_budget_is_explicit(tmp_path, monkeypatch):
    native, scan = scan_fixture(tmp_path)
    readings = simulated_readings(native)
    monkeypatch.setattr(OcrReader, "read", lambda self, page, digest, dpi: readings[page.number])
    corpus = ingest_pdf(scan, "Acme", ocr=OcrOptions(max_pages=1))
    assert not corpus.facts
    assert any("page limit reached" in warning for warning in corpus.warnings)


def test_unverified_ocr_cannot_enter_calculator(corpus):
    evidence = tuple(
        e.model_copy(
            update={
                "extraction": ExtractionTrace(method="ocr", engine="test", validation="unverified")
            }
        )
        for e in corpus.evidence
    )
    invalid = corpus.model_copy(update={"evidence": evidence})
    answer = FinancialEngine(invalid).answer("What was Acme operating margin in 2023?")
    assert answer.status == "invalid_calculation"


def test_cache_reuse_corruption_and_model_invalidation(tmp_path, monkeypatch):
    data = tmp_path / "tessdata"
    data.mkdir()
    (data / "eng.traineddata").write_bytes(b"test model")
    native = tmp_path / "report.pdf"
    write_fixture(native)
    calls = []

    def fake_ocr(page, **kwargs):
        calls.append(kwargs["dpi"])
        return page.get_textpage()

    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", fake_ocr)
    options = OcrOptions(tessdata=data, cache=tmp_path / "cache")
    with pymupdf.open(native) as document:
        reader = OcrReader(options)
        first = reader.read(document[1], "source-digest", 300)
        assert reader.read(document[1], "source-digest", 300) == first
        assert calls == [300]
        cache = next(options.cache.glob("*.json"))
        record = json.loads(cache.read_text())
        record["reading"]["text"] = "tampered"
        cache.write_text(json.dumps(record))
        assert reader.read(document[1], "source-digest", 300) == first
        assert calls == [300, 300]
        (data / "eng.traineddata").write_bytes(b"different model")
        OcrReader(options).read(document[1], "source-digest", 300)
        assert calls == [300, 300, 300]
        with pytest.raises(OcrUnavailable, match="pixel limit"):
            OcrReader(OcrOptions(tessdata=data, max_pixels=10)).read(
                document[1], "source-digest", 300
            )


@pytest.mark.ocr
def test_real_ocr_on_image_only_pdf(tmp_path):
    data = os.environ.get("TESSDATA_PREFIX")
    if not data or not (Path(data) / "eng.traineddata").exists():
        pytest.skip("Set TESSDATA_PREFIX to run actual OCR integration")
    _, scan = scan_fixture(tmp_path, watermark=True)
    corpus = ingest_pdf(scan, "Acme", 2023, "USD", ocr=OcrOptions(cache=tmp_path / "cache"))
    answer = FinancialEngine(corpus).answer("What was Acme operating margin in 2023?")
    assert answer.status == "answered"
    assert answer.calculations[-1].result.value == 15
    assert all(c.evidence.location.pdf_page == 2 for c in answer.citations)
    assert all(c.evidence.extraction.validation == "dual_pass_agreement" for c in answer.citations)
    assert (
        ingest_pdf(scan, "Acme", 2023, "USD", ocr=OcrOptions(cache=tmp_path / "cache")).fingerprint
        == corpus.fingerprint
    )
