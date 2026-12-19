"""Selective local OCR with content-addressed, non-executable page caches.

OCR is a noisy measurement. The ingestion layer separately compares table rows
from two resolutions before admitting their numbers as calculation operands.
"""

from __future__ import annotations

import json
import math
import os
import unicodedata
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

import pymupdf
from pydantic import ValidationError

from finintel.domain import Record, stable_id

CACHE_VERSION = "ocr-page-v1"
Word = tuple[float, float, float, float, str, int, int, int]
Block = tuple[float, float, float, float, str, int, int]


class OcrUnavailable(RuntimeError):
    pass


class PageReading(Record):
    text: str
    words: tuple[Word, ...]
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class OcrOptions:
    mode: Literal["auto", "off"] = "auto"
    tessdata: Path | None = None
    cache: Path | None = None
    dpi: int = 300
    verification_dpi: int = 400
    max_pages: int = 100
    max_pixels: int = 40_000_000

    def __post_init__(self):
        if self.mode not in {"auto", "off"}:
            raise ValueError("OCR mode must be auto or off")
        if not 150 <= self.dpi <= 600 or not 150 <= self.verification_dpi <= 600:
            raise ValueError("OCR resolutions must be between 150 and 600 DPI")
        if self.dpi == self.verification_dpi:
            raise ValueError("OCR verification requires a different resolution")
        if not 1 <= self.max_pages <= 500 or not 1 <= self.max_pixels <= 100_000_000:
            raise ValueError("Invalid OCR resource limits")


def text_quality_issue(text: str) -> str | None:
    if len(text.strip()) < 20:
        return "little or no embedded text"
    invalid = sum(
        c == "\ufffd" or (unicodedata.category(c) in {"Cc", "Co", "Cs"} and c not in "\n\r\t")
        for c in text
    )
    if invalid / len(text) > 0.01:
        return "unreliable character encoding"
    return None


def page_quality_issue(page: pymupdf.Page, text: str) -> str | None:
    issue = text_quality_issue(text)
    if issue:
        return issue
    # A readable scan watermark/header must not hide an image-only statement.
    if len(text.split()) < 80:
        area = page.cropbox.width * page.cropbox.height
        for image in page.get_image_info():
            bounds = pymupdf.Rect(image["bbox"]) & pymupdf.Rect(
                0, 0, page.cropbox.width, page.cropbox.height
            )
            if bounds.get_area() > area * 0.65:
                return "large page image with sparse embedded text"
    return None


class OcrReader:
    """Reuse extracted text, words and blocks rather than re-running OCR per query."""

    def __init__(self, options: OcrOptions):
        self.options = options
        self.tessdata: str | None = None
        self.model_sha256 = "unavailable"
        if options.mode != "off":
            try:
                self.tessdata = pymupdf.get_tessdata(
                    str(options.tessdata) if options.tessdata else None
                )
                self.model_sha256 = sha256(
                    (Path(self.tessdata) / "eng.traineddata").read_bytes()
                ).hexdigest()
            except (RuntimeError, OSError):
                self.tessdata = None
        self.profile = {
            "mode": options.mode,
            "engine": f"pymupdf-{pymupdf.VersionBind}/tesseract",
            "language": "eng",
            "model_sha256": self.model_sha256,
            "dpi": options.dpi,
            "verification_dpi": options.verification_dpi,
            "max_pages": options.max_pages,
            "max_pixels": options.max_pixels,
            "cache_version": CACHE_VERSION,
        }
        self.profile_json = json.dumps(self.profile, sort_keys=True)

    def read(self, page: pymupdf.Page, source_sha256: str, dpi: int) -> PageReading:
        if not self.tessdata:
            raise OcrUnavailable(
                "English OCR data unavailable; run scripts/download_ocr.py and set TESSDATA_PREFIX"
            )
        pixels = math.ceil(page.rect.width * dpi / 72) * math.ceil(page.rect.height * dpi / 72)
        if pixels > self.options.max_pixels:
            raise OcrUnavailable("Page exceeds the OCR pixel limit")
        key = stable_id(
            source_sha256, page.number, self.profile_json, dpi, tuple(page.rect), page.rotation
        )
        cache_path = self.options.cache / f"{key}.json" if self.options.cache else None
        if cache_path and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text())
                payload = cached["reading"]
                checksum = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
                if cached["key"] == key and cached["sha256"] == checksum:
                    return PageReading.model_validate(payload)
            except (OSError, ValueError, KeyError, TypeError, ValidationError):
                pass  # Corrupted or interrupted cache writes are safely recomputed.
        try:
            textpage = page.get_textpage_ocr(
                dpi=dpi, full=True, language="eng", tessdata=self.tessdata
            )
            reading = PageReading(
                text=page.get_text("text", textpage=textpage, sort=True),
                words=tuple(page.get_text("words", textpage=textpage)),
                blocks=tuple(page.get_text("blocks", textpage=textpage, sort=True)),
            )
        except (RuntimeError, ValueError) as exc:
            raise OcrUnavailable(f"OCR engine failed ({type(exc).__name__})") from exc
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = reading.model_dump(mode="json")
            record = {
                "key": key,
                "sha256": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                "reading": payload,
            }
            # Atomic replacement prevents readers observing half-written JSON.
            with NamedTemporaryFile(
                mode="w", dir=cache_path.parent, suffix=".tmp", delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(record, stream)
            try:
                os.replace(temporary, cache_path)
            finally:
                temporary.unlink(missing_ok=True)
        return reading
