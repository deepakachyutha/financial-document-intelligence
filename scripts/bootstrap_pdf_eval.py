"""Download the exact public PDFs referenced by the frozen evaluation manifest."""

import argparse
import json
from pathlib import Path

from bootstrap_demo import download


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path("configs/pdf-qa-100.json"))
    manifest = parser.parse_args().manifest
    spec = json.loads(manifest.read_text())
    for report in spec["reports"].values():
        target = (manifest.parent / report["path"]).resolve()
        download({**report, "filename": target.name}, target.parent)
        print(f"Verified {report['company']}: {target.name}")


if __name__ == "__main__":
    main()
