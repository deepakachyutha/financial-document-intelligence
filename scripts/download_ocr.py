"""Fetch the pinned English Tesseract data; no system-wide installation required."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("data/tessdata"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    lock = json.loads((root / "configs/ocr-lock.json").read_text())
    destination = args.output / "eng.traineddata"
    if destination.exists() and sha256(destination.read_bytes()).hexdigest() == lock["sha256"]:
        print(f"Verified existing OCR model: {destination}")
        return
    url = (
        f"https://raw.githubusercontent.com/{lock['repository']}/{lock['revision']}/eng.traineddata"
    )
    response = httpx.get(url, follow_redirects=True, timeout=120)
    response.raise_for_status()
    if sha256(response.content).hexdigest() != lock["sha256"]:
        raise ValueError("OCR model checksum mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(response.content)
    print(f"Saved verified OCR model: {destination}")


if __name__ == "__main__":
    main()
